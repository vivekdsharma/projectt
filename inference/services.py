import numpy as np
import torch
import rasterio
from django.conf import settings
from .models_arch import UNet

_device = torch.device("cuda" if torch.cuda.is_available() else "cpu")
_unet_cache = None
_prithvi_cache = None


def load_unet():
    global _unet_cache
    if _unet_cache is not None:
        return _unet_cache
    model = UNet(in_channels=2, out_channels=1)
    checkpoint = torch.load(settings.MODEL_WEIGHTS["unet_s1"], map_location=_device)
    state_dict = checkpoint.get("state_dict", checkpoint) if isinstance(checkpoint, dict) else checkpoint
    model.load_state_dict(state_dict, strict=False)
    model.to(_device)
    model.eval()
    _unet_cache = model
    return model


def load_prithvi():
    global _prithvi_cache
    if _prithvi_cache is not None:
        return _prithvi_cache
    model = torch.load(settings.MODEL_WEIGHTS["prithvi_s2"], map_location=_device)
    if isinstance(model, dict):
        raise RuntimeError("prithvi_s2.pth must contain a full serialized model, not a raw state_dict")
    model.to(_device)
    model.eval()
    _prithvi_cache = model
    return model


def read_raster_as_tensor(path, expected_bands):
    with rasterio.open(path) as src:
        arr = src.read().astype(np.float32)
        transform = src.transform
        crs = src.crs
    if arr.shape[0] < expected_bands:
        raise ValueError(f"raster {path} has {arr.shape[0]} bands, expected {expected_bands}")
    arr = arr[:expected_bands]
    arr = (arr - arr.min()) / (arr.max() - arr.min() + 1e-6)
    tensor = torch.from_numpy(arr).unsqueeze(0).to(_device)
    return tensor, transform, crs


def run_unet_inference(sentinel1_path):
    model = load_unet()
    tensor, transform, crs = read_raster_as_tensor(sentinel1_path, expected_bands=2)
    with torch.no_grad():
        out = model(tensor)
    probs = out.squeeze().cpu().numpy()
    return probs, transform, crs


def run_prithvi_inference(sentinel2_path):
    model = load_prithvi()
    tensor, transform, crs = read_raster_as_tensor(sentinel2_path, expected_bands=6)
    with torch.no_grad():
        out = model(tensor)
    probs = out.squeeze().cpu().numpy()
    return probs, transform, crs


def fuse_probabilities(p_s1, p_s2, w1=None, w2=None):
    w1 = settings.MODEL_FUSION_WEIGHTS["w1"] if w1 is None else w1
    w2 = settings.MODEL_FUSION_WEIGHTS["w2"] if w2 is None else w2
    if p_s1.shape != p_s2.shape:
        raise ValueError("S1 and S2 probability rasters must share the same shape/grid before fusion")
    fused = w1 * p_s1 + w2 * p_s2
    return np.clip(fused, 0.0, 1.0)


def probability_to_mask(prob_array, threshold=None):
    threshold = settings.FLOOD_MASK_THRESHOLD if threshold is None else threshold
    return (prob_array >= threshold).astype(np.uint8)


def write_mask_raster(mask_array, transform, crs, out_path):
    with rasterio.open(
        out_path,
        "w",
        driver="GTiff",
        height=mask_array.shape[0],
        width=mask_array.shape[1],
        count=1,
        dtype=mask_array.dtype,
        crs=crs,
        transform=transform,
    ) as dst:
        dst.write(mask_array, 1)
    return out_path


def run_full_flood_detection(sentinel1_path, sentinel2_path, out_mask_path, fusion_w1=None, fusion_w2=None):
    p_s1, transform, crs = run_unet_inference(sentinel1_path)
    p_s2, _, _ = run_prithvi_inference(sentinel2_path)
    fused = fuse_probabilities(p_s1, p_s2, fusion_w1, fusion_w2)
    mask = probability_to_mask(fused)
    write_mask_raster(mask, transform, crs, out_mask_path)
    return {
        "probability_s1": p_s1,
        "probability_s2": p_s2,
        "fused_probability": fused,
        "mask": mask,
        "mask_path": out_mask_path,
        "transform": transform,
        "crs": crs,
    }
