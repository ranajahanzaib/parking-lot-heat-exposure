import numpy as np

from packages.analytics.canopy import canopy_summary, canopy_valid_mask
from packages.analytics.temperature import (
    qa_pixel_clear,
    surface_temperature_celsius,
    valid_temperature_mask,
)


def test_collection_2_temperature_scaling_and_nodata():
    actual = surface_temperature_celsius(np.array([0, 1, 30000], dtype="uint16"))
    assert np.isnan(actual[0])
    assert np.isclose(actual[2], 30000 * 0.00341802 + 149.0 - 273.15)


def test_qa_rejects_cloud_shadow_and_fill_bits():
    flags = np.array([0, 1 << 0, 1 << 3, 1 << 4, 1 << 5], dtype="uint16")
    assert qa_pixel_clear(flags).tolist() == [True, False, False, False, False]


def test_invalid_temperature_and_saturation_are_removed():
    st = np.array([30000, 30000, 0, 30000])
    qa = np.array([0, 1 << 5, 0, 0], dtype="uint16")
    saturation = np.array([0, 0, 0, 1], dtype="uint16")
    assert valid_temperature_mask(st, qa, saturation).tolist() == [True, False, False, False]


def test_canopy_codes_exclude_nonprocessing_and_background_but_keep_zero():
    values = np.array([0, 30, 100, 254, 255], dtype=np.uint8)
    assert canopy_valid_mask(values, nodata=255).tolist() == [True, True, True, False, False]
    summary = canopy_summary(values, nodata=255)
    assert np.isclose(summary["mean_percent"], 130 / 3)
    assert summary["valid_pixel_fraction"] == 0.6


def test_canopy_summary_reports_empty_pixels_without_fabricating_zero_cover():
    assert canopy_summary(np.array([254, 255], dtype=np.uint8), nodata=255) == {
        "mean_percent": None, "valid_pixel_fraction": 0.0,
    }
