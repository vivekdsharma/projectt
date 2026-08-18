import numpy as np
from rasterio.warp import reproject, Resampling


def align_mask_to_grid(mask, src_transform, src_crs, dst_transform, dst_crs, dst_shape):
    """
    Reproject a *previous* detection's binary flood mask onto the
    *current* detection's grid, so the two can be compared pixel-for-pixel
    even if they came from different scenes/extents.

    Uses nearest-neighbour resampling since this is categorical (0/1)
    data -- bilinear would invent fractional "half-flooded" pixels.
    """
    aligned = np.zeros(dst_shape, dtype=np.uint8)
    reproject(
        source=mask.astype(np.uint8),
        destination=aligned,
        src_transform=src_transform,
        src_crs=src_crs,
        dst_transform=dst_transform,
        dst_crs=dst_crs,
        resampling=Resampling.nearest,
    )
    return aligned


def flooded_area_km2(mask, cell_area_km2):
    return float(np.sum(mask == 1) * cell_area_km2)


def calculate_expansion_rate(mask_t1, mask_t2, cell_area_km2, t1_hours, t2_hours, min_gap_hours=1.0):
    gap = t2_hours - t1_hours
    if gap < min_gap_hours:
        raise ValueError("temporal separation too small for a reliable expansion-rate estimate")
    area_t1 = flooded_area_km2(mask_t1, cell_area_km2)
    area_t2 = flooded_area_km2(mask_t2, cell_area_km2)
    expansion_rate = (area_t2 - area_t1) / gap
    return expansion_rate, area_t1, area_t2


def newly_flooded_area(mask_t1, mask_t2, cell_area_km2):
    newly = np.logical_and(mask_t2 == 1, mask_t1 == 0)
    return float(np.sum(newly) * cell_area_km2)


def per_cluster_expansion(mask_t1, mask_t2, cluster_label_array, cell_area_km2, t1_hours, t2_hours):
    results = {}
    labels = np.unique(cluster_label_array)
    for label in labels:
        if label == 0:
            continue
        region = cluster_label_array == label
        m1 = np.logical_and(mask_t1 == 1, region)
        m2 = np.logical_and(mask_t2 == 1, region)
        rate, a1, a2 = calculate_expansion_rate(m1, m2, cell_area_km2, t1_hours, t2_hours)
        results[int(label)] = {"expansion_rate_km2_per_hr": rate, "area_t1_km2": a1, "area_t2_km2": a2}
    return results
