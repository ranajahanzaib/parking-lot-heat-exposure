"""Landsat Collection 2 L2 scaling and QA decoding."""
from __future__ import annotations

import numpy as np

ST_SCALE = 0.00341802
ST_OFFSET_K = 149.0
QA_PIXEL_REJECT_BITS = (1 << 0) | (1 << 1) | (1 << 2) | (1 << 3) | (1 << 4) | (1 << 5)


def surface_temperature_celsius(digital_number: np.ndarray, *, scale: float = ST_SCALE, offset_k: float = ST_OFFSET_K) -> np.ndarray:
    """Convert unscaled Collection 2 ST_B10 values to Celsius, preserving nodata as NaN."""
    values = np.asarray(digital_number, dtype="float64")
    valid = np.isfinite(values) & (values > 0)
    result = np.full(values.shape, np.nan, dtype="float64")
    result[valid] = values[valid] * scale + offset_k - 273.15
    return result


def qa_pixel_clear(qa_pixel: np.ndarray) -> np.ndarray:
    """Return clear land pixels, excluding fill, dilated cloud, cirrus, cloud, shadow, snow."""
    values = np.asarray(qa_pixel, dtype="uint16")
    return (values & QA_PIXEL_REJECT_BITS) == 0


def valid_temperature_mask(st: np.ndarray, qa_pixel: np.ndarray, qa_radsat: np.ndarray | None = None) -> np.ndarray:
    valid = np.isfinite(surface_temperature_celsius(st)) & qa_pixel_clear(qa_pixel)
    if qa_radsat is not None:
        valid &= np.asarray(qa_radsat) == 0
    return valid
