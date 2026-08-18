import geopandas as gpd
from django.conf import settings


def intersect_roads_with_flood(road_gdf, flood_gdf):
    road_gdf = road_gdf.to_crs(epsg=3857)
    flood_gdf = flood_gdf.to_crs(epsg=3857)
    road_gdf["length_total_m"] = road_gdf.geometry.length
    flood_union = flood_gdf.unary_union
    fractions = []
    for geom, total_len in zip(road_gdf.geometry, road_gdf["length_total_m"]):
        if total_len == 0:
            fractions.append(0.0)
            continue
        inter = geom.intersection(flood_union)
        inter_len = inter.length if not inter.is_empty else 0.0
        fractions.append(min(inter_len / total_len, 1.0))
    road_gdf["flood_fraction"] = fractions
    return road_gdf.to_crs(4326)


def apply_dynamic_pruning(road_gdf, threshold=None, respect_bridges=True):
    threshold = settings.ROAD_CLOSE_FLOOD_FRACTION if threshold is None else threshold
    passable = []
    for _, row in road_gdf.iterrows():
        is_bridge = bool(row.get("is_bridge", False))
        is_tunnel = bool(row.get("is_tunnel", False))
        flood_fraction = row.get("flood_fraction", 0.0)
        if respect_bridges and is_bridge:
            passable.append(flood_fraction < threshold * 1.5)
        elif is_tunnel:
            passable.append(flood_fraction < threshold * 0.5)
        else:
            passable.append(flood_fraction < threshold)
    road_gdf = road_gdf.copy()
    road_gdf["passable"] = passable
    return road_gdf


def build_networkx_graph(road_gdf):
    import networkx as nx
    graph = nx.Graph()
    for _, row in road_gdf.iterrows():
        if not row.get("passable", True):
            continue
        coords = list(row.geometry.coords)
        start = coords[0]
        end = coords[-1]
        weight = row.get("travel_time_s", row.geometry.length)
        graph.add_edge(start, end, weight=weight, flood_fraction=row.get("flood_fraction", 0.0),
                        length_m=row.geometry.length)
    return graph


def shortest_safe_path(graph, source, target, weight="weight"):
    import networkx as nx
    return nx.shortest_path(graph, source=source, target=target, weight=weight)
