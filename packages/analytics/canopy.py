"""Helpers for interpreting Forest Service NLCD tree canopy cover rasters."""
from __future__ import annotations

import numpy as np


def canopy_valid_mask(values: np.ndarray, nodata: float | None = None) -> np.ndarray:
    """Return data cells only; NLCD TCC reserves 254 and 255 as non-data codes."""
    valid = np.isfinite(values) & (values >= 0) & (values <= 100) & (values != 254) & (values != 255)
    if nodata is not None:
        valid &= values != nodata
    return valid


def canopy_summary(values: np.ndarray, nodata: float | None = None) -> dict[str, float | None]:
    valid = canopy_valid_mask(values, nodata)
    data = values[valid]
    return {
        "mean_percent": float(np.mean(data)) if data.size else None,
        "valid_pixel_fraction": float(data.size / values.size) if values.size else 0.0,
    }
