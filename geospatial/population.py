import numpy as np
import rasterio
from rasterio.warp import reproject, Resampling
from django.conf import settings


def align_population_to_flood_grid(pop_path, flood_transform, flood_crs, flood_shape):
    with rasterio.open(pop_path) as src:
        pop_data = src.read(1).astype(np.float32)
        pop_transform = src.transform
        pop_crs = src.crs
    aligned = np.zeros(flood_shape, dtype=np.float32)
    reproject(
        source=pop_data,
        destination=aligned,
        src_transform=pop_transform,
        src_crs=pop_crs,
        dst_transform=flood_transform,
        dst_crs=flood_crs,
        resampling=Resampling.bilinear,
    )
    return aligned


def calculate_affected_population(flood_mask, pop_aligned, permanent_water_mask=None):
    if permanent_water_mask is not None:
        effective_mask = np.logical_and(flood_mask == 1, permanent_water_mask == 0).astype(np.float32)
    else:
        effective_mask = (flood_mask == 1).astype(np.float32)
    affected_grid = pop_aligned * effective_mask
    total_affected = float(np.nansum(affected_grid))
    return total_affected, affected_grid


def calculate_population_density(pop_aligned, cell_area_km2):
    return float(np.nanmean(pop_aligned) / cell_area_km2) if cell_area_km2 > 0 else 0.0


def population_snapshot_metadata():
    return {
        "dataset_name": "GHSL_P2023A",
        "year": 2025,
        "source": settings.GHSL_RASTER_PATH,
    }
