from django.conf import settings
from django.contrib.gis.geos import GEOSGeometry
from rest_framework import viewsets, status
from rest_framework.decorators import action
from rest_framework.response import Response

from core.models import (
    FloodEvent, FloodRaster, FloodCluster, PopulationSnapshot,
    RoadSegment, ReliefDemand, Vehicle, RoutePlan, MissionSheet,
)
from . import serializers as ser

from inference import services as inference_services
from geospatial import population as pop_module
from geospatial import terrain as terrain_module
from geospatial import clusters as cluster_module
from geospatial import temporal as temporal_module
from roads import graph as road_graph_module
from roads import pruning as pruning_module
from roads import accessibility as accessibility_module
from demand import policy as demand_policy_module
from priority import scoring as priority_module
from routing import optimizer as routing_optimizer
from geospatial import depth as depth_module


class FloodEventViewSet(viewsets.ModelViewSet):
    queryset = FloodEvent.objects.all().order_by("-created_at")
    serializer_class = ser.FloodEventSerializer

    @action(detail=False, methods=["post"])
    def run_detection(self, request):
        import os

        sentinel1_path = request.data.get("sentinel1_path")
        sentinel2_path = request.data.get("sentinel2_path")
        name = request.data.get("name", "flood_event")
        acquisition_time = request.data.get("acquisition_time")
        previous_event_id = request.data.get("previous_event_id")

        if not sentinel1_path or not sentinel2_path or not acquisition_time:
            return Response(
                {"error": "sentinel1_path, sentinel2_path and acquisition_time are required"},
                status=status.HTTP_400_BAD_REQUEST,
            )
        for label, p in (("sentinel1_path", sentinel1_path), ("sentinel2_path", sentinel2_path)):
            if not os.path.exists(p):
                return Response({"error": f"{label} does not exist on disk: {p}"}, status=400)

        previous_event = None
        if previous_event_id:
            try:
                previous_event = FloodEvent.objects.get(id=previous_event_id)
            except FloodEvent.DoesNotExist:
                return Response({"error": f"previous_event_id {previous_event_id} not found"}, status=400)

        try:
            out_mask_path = f"{settings.MEDIA_ROOT}/rasters/{name}_mask.tif"
            os.makedirs(os.path.dirname(out_mask_path), exist_ok=True)
            result = inference_services.run_full_flood_detection(
                sentinel1_path, sentinel2_path, out_mask_path
            )
        except (FileNotFoundError, ValueError, RuntimeError) as exc:
            return Response({"error": f"detection failed: {exc}"}, status=422)

        event = FloodEvent.objects.create(
            name=name,
            acquisition_time=acquisition_time,
            model_version_unet="unet_s1_v1",
            model_version_prithvi="prithvi_s2_v1",
            fusion_w1=settings.MODEL_FUSION_WEIGHTS["w1"],
            fusion_w2=settings.MODEL_FUSION_WEIGHTS["w2"],
            source="UNet_S1 + Prithvi_S2",
            confidence=float(result["fused_probability"].mean()),
            previous_event=previous_event,
        )
        FloodRaster.objects.create(
            event=event, source_model="fused", raster_path=out_mask_path, is_fused=True
        )

        gdf = cluster_module.polygonize_flood_mask(result["mask"], result["transform"], result["crs"])
        dissolved = cluster_module.dissolve_clusters(gdf)
        areas = cluster_module.cluster_area_km2(dissolved)

        clusters = []
        for geom, area_km2 in zip(dissolved.geometry, areas):
            multipoly = cluster_module.to_multipolygon(geom)
            cluster = FloodCluster.objects.create(
                event=event,
                geom=GEOSGeometry(multipoly.wkt),
                area_km2=area_km2,
            )
            clusters.append(cluster)

        return Response(
            {
                "event_id": event.id,
                "cluster_count": len(clusters),
                "mask_path": out_mask_path,
            },
            status=status.HTTP_201_CREATED,
        )


class FloodRasterViewSet(viewsets.ModelViewSet):
    queryset = FloodRaster.objects.all()
    serializer_class = ser.FloodRasterSerializer


class FloodClusterViewSet(viewsets.ModelViewSet):
    queryset = FloodCluster.objects.all()
    serializer_class = ser.FloodClusterSerializer

    @action(detail=True, methods=["post"])
    def calculate_impact(self, request, pk=None):
        import os
        import rasterio
        import numpy as np
        from shapely import wkt as shapely_wkt

        cluster = self.get_object()
        pop_path = request.data.get("population_raster_path", settings.GHSL_RASTER_PATH)
        raster = cluster.event.rasters.filter(is_fused=True).first()
        if raster is None:
            return Response({"error": "no fused raster for this event"}, status=400)
        if not os.path.exists(pop_path):
            return Response({"error": f"population raster not found: {pop_path}"}, status=400)

        with rasterio.open(raster.raster_path) as src:
            event_mask = src.read(1)
            transform = src.transform
            crs = src.crs

        # --- Fix: previously every metric below was computed over the
        # WHOLE event raster, so every cluster in the same event got
        # identical affected_population/severity numbers. Clip to this
        # cluster's own polygon first.
        cluster_geom = shapely_wkt.loads(cluster.geom.wkt)
        cluster_footprint = cluster_module.rasterize_cluster_mask(cluster_geom, transform, event_mask.shape)
        mask = np.where(cluster_footprint, event_mask, 0).astype(event_mask.dtype)

        if not (mask == 1).any():
            return Response(
                {"error": "no flooded pixels fall inside this cluster's own geometry -- "
                          "check that the cluster's stored polygon matches the fused raster's grid/CRS"},
                status=422,
            )

        pop_aligned = pop_module.align_population_to_flood_grid(pop_path, transform, crs, mask.shape)
        affected, _ = pop_module.calculate_affected_population(mask, pop_aligned)
        density = pop_module.calculate_population_density(pop_aligned, cluster.area_km2)

        # --- Real depth (meters) via DEM-based FwDET when a DEM is
        # configured; HAND-based relative proxy as a documented fallback.
        dem_aligned = None
        if os.path.exists(settings.COPERNICUS_DEM_PATH):
            dem_aligned = terrain_module.align_raster_to_grid(
                settings.COPERNICUS_DEM_PATH, transform, crs, mask.shape
            )
        hand_aligned = None
        if os.path.exists(settings.MERIT_HAND_PATH):
            hand_aligned = terrain_module.align_raster_to_grid(
                settings.MERIT_HAND_PATH, transform, crs, mask.shape
            )
        if dem_aligned is None and hand_aligned is None:
            return Response(
                {"error": "neither COPERNICUS_DEM_PATH nor MERIT_HAND_PATH exist on disk -- "
                          "depth cannot be estimated without at least one terrain raster"},
                status=400,
            )

        depth_grid, depth_method = depth_module.estimate_flood_depth(mask, dem_aligned, hand_aligned)
        d_stats = depth_module.depth_stats(depth_grid, mask)

        if depth_method == "dem_fwdet":
            severity = depth_module.severity_score_from_depth_m(
                d_stats["mean"], settings.SEVERITY_DEPTH_REFERENCE_M
            )
            depth_source = "COPERNICUS_DEM (FwDET)"
        else:
            # hand_proxy is already a 0-1 relative score
            severity = d_stats["mean"]
            depth_source = "MERIT_HAND (relative proxy, not metric)"

        cluster.affected_population = affected
        cluster.population_source = "GHSL_P2023A_2025"
        cluster.population_density = density
        cluster.flood_severity = severity
        cluster.depth_mean_m = d_stats["mean"] if depth_method == "dem_fwdet" else 0.0
        cluster.depth_max_m = d_stats["max"] if depth_method == "dem_fwdet" else 0.0
        cluster.depth_p90_m = d_stats["p90"] if depth_method == "dem_fwdet" else 0.0
        cluster.depth_method = depth_method
        cluster.depth_source = depth_source
        cluster.save()

        demand = demand_policy_module.calculate_relief_demand(affected)
        ReliefDemand.objects.create(cluster=cluster, **{
            k: v for k, v in demand.items() if k != "policy_version"
        }, policy_version=demand["policy_version"])

        return Response({
            "affected_population": affected,
            "population_density": density,
            "flood_severity": severity,
            "depth_method": depth_method,
            "depth_mean_m": cluster.depth_mean_m,
            "depth_max_m": cluster.depth_max_m,
            "depth_p90_m": cluster.depth_p90_m,
            "depth_severity_band": (
                depth_module.severity_band_from_depth_m(d_stats["mean"])
                if depth_method == "dem_fwdet" else None
            ),
            "relief_demand": demand,
        })

    @action(detail=True, methods=["post"])
    def calculate_expansion(self, request, pk=None):
        """
        Rate of rise: compares this cluster's flooded area now against
        the flooded area at the same location in `previous_event`
        (chained via FloodEvent.previous_event, or passed explicitly as
        `previous_event_id`). Nothing in the previous version of this
        pipeline ever called anything like this -- expansion_rate_km2_per_hr
        sat at its default of 0.0 for every cluster, always.
        """
        import os
        import rasterio
        import numpy as np
        from shapely import wkt as shapely_wkt

        cluster = self.get_object()
        previous_event_id = request.data.get("previous_event_id") or (
            cluster.event.previous_event_id
        )
        if not previous_event_id:
            return Response(
                {"error": "no previous_event_id given and this event has no previous_event linked -- "
                          "expansion rate needs two detection runs over the same flood"},
                status=400,
            )
        try:
            previous_event = FloodEvent.objects.get(id=previous_event_id)
        except FloodEvent.DoesNotExist:
            return Response({"error": f"previous_event_id {previous_event_id} not found"}, status=400)

        current_raster = cluster.event.rasters.filter(is_fused=True).first()
        previous_raster = previous_event.rasters.filter(is_fused=True).first()
        if current_raster is None or previous_raster is None:
            return Response({"error": "both events need a fused raster"}, status=400)

        gap_hours = (cluster.event.acquisition_time - previous_event.acquisition_time).total_seconds() / 3600.0
        if gap_hours <= 0:
            return Response(
                {"error": "previous_event's acquisition_time must be earlier than this event's"},
                status=400,
            )

        with rasterio.open(current_raster.raster_path) as src:
            current_mask_full = src.read(1)
            transform = src.transform
            crs = src.crs
            # approximate per-pixel area in km^2 from the transform's pixel size
            px_area_m2 = abs(transform.a * transform.e)
            cell_area_km2 = px_area_m2 / 1_000_000.0

        with rasterio.open(previous_raster.raster_path) as src:
            previous_mask_raw = src.read(1)
            previous_transform = src.transform
            previous_crs = src.crs

        previous_mask_aligned = temporal_module.align_mask_to_grid(
            previous_mask_raw, previous_transform, previous_crs, transform, crs, current_mask_full.shape
        )

        cluster_geom = shapely_wkt.loads(cluster.geom.wkt)
        cluster_footprint = cluster_module.rasterize_cluster_mask(cluster_geom, transform, current_mask_full.shape)

        current_mask = np.where(cluster_footprint, current_mask_full, 0)
        previous_mask = np.where(cluster_footprint, previous_mask_aligned, 0)

        rate, area_t1, area_t2 = temporal_module.calculate_expansion_rate(
            previous_mask, current_mask, cell_area_km2,
            t1_hours=0.0, t2_hours=gap_hours,
        )

        cluster.expansion_rate_km2_per_hr = rate
        cluster.save()

        return Response({
            "expansion_rate_km2_per_hr": rate,
            "area_previous_km2": area_t1,
            "area_current_km2": area_t2,
            "gap_hours": gap_hours,
        })

    @action(detail=True, methods=["post"])
    def calculate_priority(self, request, pk=None):
        cluster = self.get_object()
        features = {
            "affected_population": cluster.affected_population,
            "population_density": cluster.population_density,
            "flood_severity": cluster.flood_severity,
            "expansion_rate": cluster.expansion_rate_km2_per_hr,
            "isolation": cluster.isolation_score,
            "road_inaccessibility": cluster.road_inaccessibility,
        }
        feature_ranges = request.data.get("feature_ranges", {
            "affected_population": [0, 50000],
            "population_density": [0, 5000],
            "flood_severity": [0, 1],
            "expansion_rate": [0, 5],
            "isolation": [0, 1],
            "road_inaccessibility": [0, 1],
        })
        feature_ranges = {k: tuple(v) for k, v in feature_ranges.items()}
        score, normalized = priority_module.calculate_priority_score(features, feature_ranges)
        level = priority_module.priority_level_from_score(score)
        cluster.priority_score = score
        cluster.priority_level = level
        cluster.save()

        roads_synced_and_pruned = RoadSegment.objects.filter(event=cluster.event, passable=False).exists() \
            or RoadSegment.objects.filter(event=cluster.event).exists()
        warning = None
        if not roads_synced_and_pruned:
            warning = (
                "isolation_score and road_inaccessibility are still at their defaults because "
                "sync_from_osm / apply_pruning haven't run for this event yet. Call this endpoint "
                "again after apply_pruning for a priority score that reflects real road access."
            )

        response = {"priority_score": score, "priority_level": level, "normalized_features": normalized}
        if warning:
            response["warning"] = warning
        return Response(response)


class PopulationSnapshotViewSet(viewsets.ModelViewSet):
    queryset = PopulationSnapshot.objects.all()
    serializer_class = ser.PopulationSnapshotSerializer


class RoadSegmentViewSet(viewsets.ModelViewSet):
    queryset = RoadSegment.objects.all()
    serializer_class = ser.RoadSegmentSerializer

    @action(detail=False, methods=["post"])
    def sync_from_osm(self, request):
        event_id = request.data.get("event_id")
        wkt_polygon = request.data.get("polygon_wkt")
        if not event_id or not wkt_polygon:
            return Response({"error": "event_id and polygon_wkt are required"}, status=400)

        from shapely import wkt as shapely_wkt
        polygon = shapely_wkt.loads(wkt_polygon)
        event = FloodEvent.objects.get(id=event_id)

        graph = road_graph_module.download_road_graph(polygon)
        records = road_graph_module.graph_edges_to_records(graph)

        created = 0
        for rec in records:
            RoadSegment.objects.create(
                osm_id=rec["osm_id"] if isinstance(rec["osm_id"], int) else 0,
                geom=GEOSGeometry(rec["geometry"].wkt),
                speed_kph=rec["speed_kph"],
                length_m=rec["length_m"],
                travel_time_s=rec["travel_time_s"],
                is_bridge=rec["is_bridge"],
                is_tunnel=rec["is_tunnel"],
                event=event,
            )
            created += 1

        return Response({"segments_created": created})

    @action(detail=False, methods=["post"])
    def apply_pruning(self, request):
        event_id = request.data.get("event_id")
        threshold = request.data.get("threshold")
        event = FloodEvent.objects.get(id=event_id)

        import geopandas as gpd
        from django.contrib.gis.geos import GEOSGeometry as GG

        segments = list(RoadSegment.objects.filter(event=event))
        clusters = list(FloodCluster.objects.filter(event=event))

        if not segments or not clusters:
            return Response({"error": "roads and clusters must exist first"}, status=400)

        road_gdf = gpd.GeoDataFrame(
            {
                "id": [s.id for s in segments],
                "is_bridge": [s.is_bridge for s in segments],
                "is_tunnel": [s.is_tunnel for s in segments],
                "travel_time_s": [s.travel_time_s for s in segments],
            },
            geometry=[__import__("shapely.wkt", fromlist=["loads"]).loads(s.geom.wkt) for s in segments],
            crs="EPSG:4326",
        )
        flood_gdf = gpd.GeoDataFrame(
            geometry=[__import__("shapely.wkt", fromlist=["loads"]).loads(c.geom.wkt) for c in clusters],
            crs="EPSG:4326",
        )

        intersected = pruning_module.intersect_roads_with_flood(road_gdf, flood_gdf)
        pruned = pruning_module.apply_dynamic_pruning(intersected, threshold=threshold)

        updated = 0
        for seg_id, flood_fraction, passable in zip(pruned["id"], pruned["flood_fraction"], pruned["passable"]):
            RoadSegment.objects.filter(id=seg_id).update(
                flood_fraction=float(flood_fraction), passable=bool(passable)
            )
            updated += 1

        # --- isolation_score / road_inaccessibility can only be known
        # once road passability exists, i.e. right here -- they were
        # never computed anywhere in the previous version, so
        # calculate_priority always saw them as 0.0. Refresh every
        # cluster in this event now, and re-run calculate_priority
        # afterwards to fold the real values into the priority score.
        road_gdf_all = gpd.GeoDataFrame(
            {
                "passable": [s.passable for s in RoadSegment.objects.filter(event=event)],
                "flood_fraction": [s.flood_fraction for s in RoadSegment.objects.filter(event=event)],
                "travel_time_s": [s.travel_time_s for s in RoadSegment.objects.filter(event=event)],
            },
            geometry=[
                __import__("shapely.wkt", fromlist=["loads"]).loads(s.geom.wkt)
                for s in RoadSegment.objects.filter(event=event)
            ],
            crs="EPSG:4326",
        )
        from shapely import wkt as shapely_wkt
        accessibility_updated = 0
        for c in clusters:
            c_geom = shapely_wkt.loads(c.geom.wkt)
            acc = accessibility_module.compute_cluster_accessibility(
                c_geom, road_gdf_all, buffer_m=settings.ACCESSIBILITY_BUFFER_M
            )
            FloodCluster.objects.filter(id=c.id).update(**acc)
            accessibility_updated += 1

        return Response({"segments_updated": updated, "clusters_accessibility_updated": accessibility_updated})


class ReliefDemandViewSet(viewsets.ModelViewSet):
    queryset = ReliefDemand.objects.all()
    serializer_class = ser.ReliefDemandSerializer


class VehicleViewSet(viewsets.ModelViewSet):
    queryset = Vehicle.objects.all()
    serializer_class = ser.VehicleSerializer


class RoutePlanViewSet(viewsets.ModelViewSet):
    queryset = RoutePlan.objects.all()
    serializer_class = ser.RoutePlanSerializer

    @action(detail=False, methods=["post"])
    def optimize(self, request):
        event_id = request.data.get("event_id")
        event = FloodEvent.objects.get(id=event_id)

        vehicles = list(Vehicle.objects.filter(is_available=True))
        clusters = list(FloodCluster.objects.filter(event=event).order_by("-priority_score"))

        if not vehicles or not clusters:
            return Response({"error": "vehicles and prioritized clusters are required"}, status=400)

        depot = vehicles[0].base_location
        nodes = [(depot.x, depot.y)] + [(c.geom.centroid.x, c.geom.centroid.y) for c in clusters]
        demands = [0] + [int(c.affected_population) for c in clusters]
        capacities = [int(v.capacity_kg) for v in vehicles]
        priority_penalties = [0] + [int(c.priority_score * 1000) for c in clusters]

        def haversine_cost(a, b):
            import math
            lon1, lat1 = a
            lon2, lat2 = b
            r = 6371000
            phi1, phi2 = math.radians(lat1), math.radians(lat2)
            dphi = math.radians(lat2 - lat1)
            dlambda = math.radians(lon2 - lon1)
            h = math.sin(dphi / 2) ** 2 + math.cos(phi1) * math.cos(phi2) * math.sin(dlambda / 2) ** 2
            return 2 * r * math.asin(min(1, math.sqrt(h)))

        routes = routing_optimizer.solve_cvrp(
            nodes, demands, capacities, haversine_cost, priority_penalties=priority_penalties
        )
        if routes is None:
            return Response({"error": "no feasible solution found"}, status=422)

        created_plans = []
        for route in routes:
            if len(route["route"]) <= 2:
                continue
            plan = RoutePlan.objects.create(
                event=event,
                vehicle=vehicles[route["vehicle_id"]],
                ordered_stops=route["route"],
                total_distance_m=route["cost"],
            )
            created_plans.append(plan.id)

        return Response({"route_plans_created": created_plans})


class MissionSheetViewSet(viewsets.ModelViewSet):
    queryset = MissionSheet.objects.all()
    serializer_class = ser.MissionSheetSerializer

    @action(detail=False, methods=["post"])
    def generate(self, request):
        route_plan_id = request.data.get("route_plan_id")
        plan = RoutePlan.objects.get(id=route_plan_id)

        instructions_lines = [f"Mission for vehicle {plan.vehicle.vehicle_type} ({plan.vehicle_id})"]
        for i, stop in enumerate(plan.ordered_stops):
            instructions_lines.append(f"Stop {i}: node {stop}")

        resource_allocation = {
            "vehicle_capacity_kg": plan.vehicle.capacity_kg,
            "total_distance_m": plan.total_distance_m,
        }

        sheet = MissionSheet.objects.create(
            route_plan=plan,
            instructions="\n".join(instructions_lines),
            resource_allocation=resource_allocation,
        )
        return Response(ser.MissionSheetSerializer(sheet).data, status=status.HTTP_201_CREATED)
