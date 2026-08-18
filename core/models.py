from django.contrib.gis.db import models


class FloodEvent(models.Model):
    name = models.CharField(max_length=255)
    acquisition_time = models.DateTimeField()
    model_version_unet = models.CharField(max_length=100, blank=True, default="")
    model_version_prithvi = models.CharField(max_length=100, blank=True, default="")
    fusion_w1 = models.FloatField(default=0.5)
    fusion_w2 = models.FloatField(default=0.5)
    source = models.CharField(max_length=255, blank=True, default="")
    confidence = models.FloatField(default=0.0)
    region = models.MultiPolygonField(srid=4326, null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    # Link consecutive detection runs over the same flood so expansion
    # rate ("rate of rise") can be computed between them. Set this when
    # calling run_detection again for the same event as it evolves.
    previous_event = models.ForeignKey(
        "self", null=True, blank=True, on_delete=models.SET_NULL, related_name="next_events"
    )

    def __str__(self):
        return self.name


class FloodRaster(models.Model):
    event = models.ForeignKey(FloodEvent, on_delete=models.CASCADE, related_name="rasters")
    source_model = models.CharField(max_length=50)
    raster_path = models.CharField(max_length=500)
    is_fused = models.BooleanField(default=False)
    crs = models.CharField(max_length=50, default="EPSG:4326")
    created_at = models.DateTimeField(auto_now_add=True)


class FloodCluster(models.Model):
    event = models.ForeignKey(FloodEvent, on_delete=models.CASCADE, related_name="clusters")
    geom = models.MultiPolygonField(srid=4326)
    area_km2 = models.FloatField(default=0.0)
    affected_population = models.FloatField(default=0.0)
    population_source = models.CharField(max_length=100, blank=True, default="")
    population_density = models.FloatField(default=0.0)
    flood_severity = models.FloatField(default=0.0)
    # Real depth in meters (FwDET-style, from a DEM) when available;
    # falls back to a HAND-based relative proxy otherwise -- check
    # depth_method to know which you're looking at. Replaces the old
    # depth_proxy_m field, which was never actually written by any view.
    depth_mean_m = models.FloatField(default=0.0)
    depth_max_m = models.FloatField(default=0.0)
    depth_p90_m = models.FloatField(default=0.0)
    depth_method = models.CharField(max_length=20, blank=True, default="")  # "dem_fwdet" | "hand_proxy"
    depth_source = models.CharField(max_length=100, blank=True, default="")
    expansion_rate_km2_per_hr = models.FloatField(default=0.0)
    isolation_score = models.FloatField(default=0.0)
    road_inaccessibility = models.FloatField(default=0.0)
    confidence = models.FloatField(default=0.0)
    priority_score = models.FloatField(default=0.0)
    priority_level = models.CharField(max_length=20, default="LOW")
    created_at = models.DateTimeField(auto_now_add=True)


class PopulationSnapshot(models.Model):
    dataset_name = models.CharField(max_length=100)
    year = models.IntegerField()
    raster_path = models.CharField(max_length=500)
    source = models.CharField(max_length=255)


class RoadSegment(models.Model):
    osm_id = models.BigIntegerField()
    geom = models.LineStringField(srid=4326)
    speed_kph = models.FloatField(default=30.0)
    length_m = models.FloatField(default=0.0)
    travel_time_s = models.FloatField(default=0.0)
    flood_fraction = models.FloatField(default=0.0)
    is_bridge = models.BooleanField(default=False)
    is_tunnel = models.BooleanField(default=False)
    passable = models.BooleanField(default=True)
    event = models.ForeignKey(FloodEvent, on_delete=models.CASCADE, related_name="road_segments", null=True)


class ReliefDemand(models.Model):
    cluster = models.ForeignKey(FloodCluster, on_delete=models.CASCADE, related_name="demands")
    food_kg = models.FloatField(default=0.0)
    water_litre = models.FloatField(default=0.0)
    medical_kits = models.IntegerField(default=0)
    life_jackets = models.IntegerField(default=0)
    boats = models.IntegerField(default=0)
    policy_version = models.CharField(max_length=50, default="v1.0")


class Vehicle(models.Model):
    VEHICLE_TYPES = [("BOAT", "Boat"), ("TRUCK", "Truck"), ("HELICOPTER", "Helicopter")]
    vehicle_type = models.CharField(max_length=20, choices=VEHICLE_TYPES)
    capacity_kg = models.FloatField(default=0.0)
    speed_kph = models.FloatField(default=20.0)
    is_available = models.BooleanField(default=True)
    base_location = models.PointField(srid=4326, null=True, blank=True)


class RoutePlan(models.Model):
    event = models.ForeignKey(FloodEvent, on_delete=models.CASCADE, related_name="route_plans")
    vehicle = models.ForeignKey(Vehicle, on_delete=models.CASCADE, related_name="route_plans")
    ordered_stops = models.JSONField(default=list)
    total_travel_time_s = models.FloatField(default=0.0)
    total_distance_m = models.FloatField(default=0.0)
    total_risk = models.FloatField(default=0.0)
    geometry = models.LineStringField(srid=4326, null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)


class MissionSheet(models.Model):
    route_plan = models.ForeignKey(RoutePlan, on_delete=models.CASCADE, related_name="mission_sheets")
    instructions = models.TextField()
    resource_allocation = models.JSONField(default=dict)
    generated_at = models.DateTimeField(auto_now_add=True)
