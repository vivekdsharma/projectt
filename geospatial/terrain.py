import numpy as np
import rasterio
from rasterio.warp import reproject, Resampling


def align_raster_to_grid(raster_path, ref_transform, ref_crs, ref_shape):
    with rasterio.open(raster_path) as src:
        data = src.read(1).astype(np.float32)
        src_transform = src.transform
        src_crs = src.crs
    aligned = np.zeros(ref_shape, dtype=np.float32)
    reproject(
        source=data,
        destination=aligned,
        src_transform=src_transform,
        src_crs=src_crs,
        dst_transform=ref_transform,
        dst_crs=ref_crs,
        resampling=Resampling.bilinear,
    )
    return aligned


def normalize(array):
    vmin, vmax = np.nanmin(array), np.nanmax(array)
    if vmax - vmin < 1e-9:
        return np.zeros_like(array)
    return (array - vmin) / (vmax - vmin)


def compute_flood_depth_proxy(hand_aligned, flood_mask, rainfall_aligned=None, w_hand=0.6, w_rain=0.4):
    hand_inv = 1.0 - normalize(hand_aligned)
    if rainfall_aligned is not None:
        rain_norm = normalize(rainfall_aligned)
        proxy = w_hand * hand_inv + w_rain * rain_norm
    else:
        proxy = hand_inv
    proxy = proxy * (flood_mask == 1).astype(np.float32)
    return proxy


def compute_flood_severity(hand_aligned, flood_mask, rainfall_aligned=None, flood_persistence=None):
    proxy = compute_flood_depth_proxy(hand_aligned, flood_mask, rainfall_aligned)
    severity = normalize(proxy)
    if flood_persistence is not None:
        severity = 0.7 * severity + 0.3 * normalize(flood_persistence)
    return severity
