import numpy as np
from rasterio.features import shapes, geometry_mask
from shapely.geometry import shape, MultiPolygon, Polygon
import geopandas as gpd


def polygonize_flood_mask(mask, transform, crs, min_area_m2=2000):
    polygons = []
    for geom, value in shapes(mask.astype(np.int16), mask=(mask == 1), transform=transform):
        poly = shape(geom)
        polygons.append(poly)
    if not polygons:
        return gpd.GeoDataFrame(geometry=[], crs=crs)
    gdf = gpd.GeoDataFrame(geometry=polygons, crs=crs)
    gdf_m = gdf.to_crs(epsg=3857)
    gdf_m["area_m2"] = gdf_m.geometry.area
    gdf = gdf[gdf_m["area_m2"].values >= min_area_m2].reset_index(drop=True)
    return gdf


def dissolve_clusters(gdf, buffer_m=50):
    if gdf.empty:
        return gdf
    gdf_m = gdf.to_crs(epsg=3857)
    buffered = gdf_m.buffer(buffer_m)
    unioned = buffered.unary_union
    if unioned.geom_type == "Polygon":
        polys = [unioned]
    else:
        polys = list(unioned.geoms)
    result = gpd.GeoDataFrame(geometry=polys, crs="EPSG:3857").to_crs(gdf.crs)
    return result


def cluster_area_km2(gdf):
    gdf_m = gdf.to_crs(epsg=3857)
    return (gdf_m.geometry.area / 1_000_000.0).tolist()


def to_multipolygon(geom):
    if isinstance(geom, Polygon):
        return MultiPolygon([geom])
    return geom


def rasterize_cluster_mask(cluster_geom, ref_transform, ref_shape):
    """
    Boolean array, True for pixels that fall inside `cluster_geom` (in the
    same CRS as the reference grid).

    Without this, per-cluster stats (affected population, depth,
    severity...) end up computed over the *entire* event raster instead
    of just this cluster's footprint -- which silently gives every
    cluster in the same flood event identical numbers. Always AND this
    against the flood mask before summing/averaging a per-cluster metric.
    """
    return geometry_mask(
        [cluster_geom],
        out_shape=ref_shape,
        transform=ref_transform,
        invert=True,  # True = inside the geometry (geometry_mask defaults to True=outside)
    )
