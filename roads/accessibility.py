
import numpy as np
import geopandas as gpd


def compute_cluster_accessibility(cluster_geom, road_gdf, buffer_m=2000):
    """
    cluster_geom : shapely geometry, EPSG:4326 (same as road_gdf before
        we reproject internally).
    road_gdf : GeoDataFrame with columns `passable`, `flood_fraction`,
        and a LineString geometry per segment, as produced by
        roads/pruning.py's intersect + prune steps.
    buffer_m : reach distance in meters -- both the "nearby roads" window
        for road_inaccessibility and the normalization scale for
        isolation_score.

    Returns {"isolation_score": float 0-1, "road_inaccessibility": float 0-1}.
    """
    if road_gdf.empty:
  
        return {"isolation_score": 1.0, "road_inaccessibility": 1.0}

    road_gdf_m = road_gdf.to_crs(epsg=3857)
    cluster_gdf = gpd.GeoDataFrame(geometry=[cluster_geom], crs="EPSG:4326").to_crs(epsg=3857)
    cluster_geom_m = cluster_gdf.geometry.iloc[0]
    centroid_m = cluster_geom_m.centroid


    nearby = road_gdf_m[road_gdf_m.geometry.distance(cluster_geom_m) <= buffer_m]
    if nearby.empty:
        road_inaccessibility = 1.0
    else:
        total_len = nearby.geometry.length.sum()
        impassable_len = nearby.loc[~nearby["passable"].astype(bool), "geometry"].length.sum()
        road_inaccessibility = float(impassable_len / total_len) if total_len > 0 else 1.0


    passable_m = road_gdf_m[road_gdf_m["passable"].astype(bool)]
    if passable_m.empty:
        isolation_score = 1.0
    else:
        nearest_dist_m = float(passable_m.geometry.distance(centroid_m).min())
        isolation_score = float(np.clip(nearest_dist_m / buffer_m, 0.0, 1.0))

    return {
        "isolation_score": isolation_score,
        "road_inaccessibility": road_inaccessibility,
    }
