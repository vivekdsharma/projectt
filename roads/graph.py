import osmnx as ox
import networkx as nx
from shapely.geometry import LineString


def download_road_graph(polygon, network_type="drive"):
    graph = ox.graph_from_polygon(polygon, network_type=network_type, simplify=True)
    graph = ox.add_edge_speeds(graph)
    graph = ox.add_edge_travel_times(graph)
    return graph


def graph_edges_to_records(graph):
    records = []
    for u, v, k, data in graph.edges(keys=True, data=True):
        geom = data.get("geometry")
        if geom is None:
            u_point = (graph.nodes[u]["x"], graph.nodes[u]["y"])
            v_point = (graph.nodes[v]["x"], graph.nodes[v]["y"])
            geom = LineString([u_point, v_point])
        records.append({
            "osm_id": data.get("osmid", 0) if isinstance(data.get("osmid", 0), int) else data.get("osmid", [0])[0],
            "u": u,
            "v": v,
            "key": k,
            "geometry": geom,
            "length_m": data.get("length", 0.0),
            "speed_kph": data.get("speed_kph", 30.0),
            "travel_time_s": data.get("travel_time", 0.0),
            "is_bridge": bool(data.get("bridge", False)),
            "is_tunnel": bool(data.get("tunnel", False)),
        })
    return records


def load_graph_from_place(place_name, network_type="drive"):
    graph = ox.graph_from_place(place_name, network_type=network_type, simplify=True)
    graph = ox.add_edge_speeds(graph)
    graph = ox.add_edge_travel_times(graph)
    return graph
