"""
Real-world flood water depth estimation.

The previous implementation only produced a unitless 0-1 "severity proxy"
from HAND (height above nearest drainage) -- not an actual depth in
meters, and the field meant to hold it (`depth_proxy_m`) was never
populated by any view.

This module implements a simplified version of the Floodwater Depth
Estimation Tool (FwDET) approach (Cohen et al., 2018 -- used by USGS/NASA
for rapid post-flood depth mapping from satellite-derived extent + a DEM):

  1. The flood mask "boundary" (flooded pixels touching a dry pixel) is
     treated as a set of point samples of the local water surface --
     right at the edge of the flood, land elevation ~= water elevation.
  2. For every flooded pixel, find its nearest boundary pixel and use
     that boundary pixel's DEM elevation as the estimated local water
     surface elevation (WSE) at that location.
  3. depth(pixel) = WSE(nearest boundary pixel) - DEM(pixel), floored at 0
     (protects against DEM noise / vertical datum mismatch producing
     small negative values).

This gives depth in real metric units, given a real DEM (e.g. Copernicus
GLO-30, already configured via `COPERNICUS_DEM_PATH` but previously
unused anywhere in the codebase).

If no DEM is available for a deployment, `estimate_flood_depth` degrades
gracefully to the old HAND-based relative proxy -- but callers get an
explicit `method` string back ("dem_fwdet" vs "hand_proxy") so a
frontend/report can be honest about which one it's showing, instead of
silently mixing real meters with a 0-1 proxy.
"""
import numpy as np
from scipy import ndimage


def _flood_boundary(flood_mask_bool):
    """Flooded pixels that touch at least one dry (non-flooded) pixel."""
    dry = ~flood_mask_bool
    dry_dilated = ndimage.binary_dilation(dry, structure=np.ones((3, 3), dtype=bool))
    return np.logical_and(flood_mask_bool, dry_dilated)


def estimate_flood_depth_dem(dem_aligned, flood_mask):
    """
    FwDET-style per-pixel depth in meters using a real DEM.

    dem_aligned : 2D float array, DEM reprojected onto the flood grid.
    flood_mask  : 2D array, 1 = flooded, 0 = dry (same grid/shape as DEM).

    Returns (depth_m: float32 array, method: str).
    """
    flood_bool = (flood_mask == 1)
    if not flood_bool.any():
        return np.zeros(flood_bool.shape, dtype=np.float32), "dem_fwdet"

    boundary = _flood_boundary(flood_bool)
    if not boundary.any():
        # No dry pixel in frame at all (flood fills the whole raster) --
        # fall back to using the whole flooded area as its own reference,
        # which will floor depth near 0 at the flattest/highest point.
        boundary = flood_bool

    # For every pixel, index of the nearest True pixel in `boundary`.
    _, (iy, ix) = ndimage.distance_transform_edt(~boundary, return_indices=True)
    wse = dem_aligned[iy, ix]

    depth = wse - dem_aligned
    depth = np.clip(depth, 0.0, None)
    depth = depth * flood_bool.astype(np.float32)
    return depth.astype(np.float32), "dem_fwdet"


def estimate_flood_depth_hand_proxy(hand_aligned, flood_mask):
    """
    Fallback when no DEM is configured for this deployment: a unitless
    0-1 relative-severity proxy from HAND. NOT metric depth -- only use
    when a real DEM genuinely isn't available.
    """
    vmin, vmax = np.nanmin(hand_aligned), np.nanmax(hand_aligned)
    if vmax - vmin < 1e-9:
        norm = np.zeros_like(hand_aligned)
    else:
        norm = (hand_aligned - vmin) / (vmax - vmin)
    proxy = (1.0 - norm) * (flood_mask == 1).astype(np.float32)
    return proxy.astype(np.float32), "hand_proxy"

def estimate_flood_depth(flood_mask, dem_aligned=None, hand_aligned=None):
    """
    Prefer real DEM-based depth (meters). Fall back to the HAND proxy
    only if no DEM was supplied. Raises if neither is available -- a
    pipeline with no terrain data at all can't estimate depth, and
    should surface that clearly rather than silently returning zeros.
    """
    if dem_aligned is not None:
        return estimate_flood_depth_dem(dem_aligned, flood_mask)
    if hand_aligned is not None:
        return estimate_flood_depth_hand_proxy(hand_aligned, flood_mask)
    raise ValueError("estimate_flood_depth requires a DEM and/or a HAND raster")

def depth_stats(depth_array, flood_mask):
    """Summary stats over flooded pixels only."""
    vals = depth_array[flood_mask == 1]
    if vals.size == 0:
        return {"mean": 0.0, "max": 0.0, "p90": 0.0}
    return {
        "mean": float(np.nanmean(vals)),
        "max": float(np.nanmax(vals)),
        "p90": float(np.nanpercentile(vals, 90)),
    }

# Depth-hazard bands in meters, broadly aligned with widely-used flood
# risk classifications (wading depth -> vehicle-impassable -> structural
# risk to single-storey buildings -> life-threatening/boat-only access).
# Tune these per-region if local building stock / vehicle clearance data
# is available -- they're intentionally simple defaults, not a substitute
# for a calibrated local depth-damage curve.
DEPTH_SEVERITY_BANDS_M = [
    (0.0, 0.3, "LOW"),
    (0.3, 1.0, "MODERATE"),
    (1.0, 2.0, "HIGH"),
    (2.0, float("inf"), "CRITICAL"),
]

def severity_band_from_depth_m(mean_depth_m):
    for lo, hi, label in DEPTH_SEVERITY_BANDS_M:
        if lo <= mean_depth_m < hi:
            return label
    return "CRITICAL"

def severity_score_from_depth_m(mean_depth_m, reference_depth_m=3.0):
    """
    0-1 severity score for the priority-weighting formula, from real mean
    depth against a configurable "critical" reference depth.
    """
    return float(np.clip(mean_depth_m / reference_depth_m, 0.0, 1.0))
