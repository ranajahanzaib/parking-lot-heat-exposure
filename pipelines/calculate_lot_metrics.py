"""Area-weighted, pixel-support-aware Landsat summaries for parking lots."""
from __future__ import annotations

import argparse
import json
from datetime import UTC, datetime
from pathlib import Path

import geopandas as gpd
import pandas as pd
import rasterio
from exactextract import exact_extract
from shapely.geometry import box

ROOT = Path(__file__).resolve().parents[1]


def calculate(city: str, scene_id: str, *, minimum_area_pixels: float = 9.0, minimum_valid_pixels: float = 5.0, minimum_valid_fraction: float = 0.7) -> Path:
    source = ROOT / "data/processed/parking_lots.parquet"
    thermal_catalog = ROOT / "data/processed/thermal_manifest.json"
    observations = json.loads(thermal_catalog.read_text())["observations"]
    observation = next((item for item in observations if item["city"].casefold() == city.casefold() and item["scene_id"] == scene_id), None)
    if observation is None:
        raise ValueError("No processed temperature raster matches the requested city and scene")
    raster_path = ROOT / observation["raster"]
    lots = gpd.read_parquet(source)
    lots = lots[lots.source_city.str.casefold() == city.casefold()].copy()
    with rasterio.open(raster_path) as raster:
        pixel_area_m2 = abs(raster.res[0] * raster.res[1])
        target_crs = raster.crs
        raster_bounds = box(*raster.bounds)
    lots = lots.to_crs(target_crs)
    lots = lots[lots.geometry.intersects(raster_bounds)].copy()
    if lots.empty:
        raise ValueError(f"No {city} parking polygons intersect this scene's processed extent")

    # Exactextract reprojects neither side; the projected GeoDataFrame matches
    # the COG CRS and keeps the lot IDs available for the output join.
    stats = exact_extract(
        str(raster_path), lots[["parking_id", "area_m2", "geometry"]],
        ["lot_mean_c=mean", "lot_median_c=median", "lot_stdev_c=stdev", "valid_pixel_equivalents=count"],
        include_cols=["parking_id", "area_m2"], output="pandas", progress=False,
    )

    result = pd.DataFrame(stats)
    result["scene_id"] = scene_id
    result["city"] = observation["city"]
    result["pixel_area_m2"] = pixel_area_m2
    result["expected_pixel_equivalents"] = result.area_m2 / pixel_area_m2
    result["valid_pixel_fraction"] = (result.valid_pixel_equivalents / result.expected_pixel_equivalents).clip(upper=1).fillna(0)
    result["minimum_area_m2"] = minimum_area_pixels * pixel_area_m2
    result["temperature_eligible"] = (
        (result.area_m2 >= result.minimum_area_m2)
        & (result.valid_pixel_equivalents >= minimum_valid_pixels)
        & (result.valid_pixel_fraction >= minimum_valid_fraction)
        & result.lot_mean_c.notna()
    )
    result["eligibility_reason"] = "eligible"
    result.loc[result.area_m2 < result.minimum_area_m2, "eligibility_reason"] = "lot smaller than minimum thermal support area"
    result.loc[(result.area_m2 >= result.minimum_area_m2) & (result.valid_pixel_equivalents < minimum_valid_pixels), "eligibility_reason"] = "fewer than five valid thermal pixel equivalents"
    result.loc[(result.area_m2 >= result.minimum_area_m2) & (result.valid_pixel_equivalents >= minimum_valid_pixels) & (result.valid_pixel_fraction < minimum_valid_fraction), "eligibility_reason"] = "less than 70 percent valid pixel coverage"
    result.loc[result.lot_mean_c.isna(), "eligibility_reason"] = "no valid thermal pixels"
    result["method"] = "exactextract coverage-fraction weighted zonal statistics"
    result["processed_at"] = datetime.now(UTC).isoformat()

    output_dir = ROOT / "data/processed/lot_metrics"
    output_dir.mkdir(parents=True, exist_ok=True)
    output_path = output_dir / f"{city.casefold().replace(' ', '_')}_{scene_id}.parquet"
    result.to_parquet(output_path, index=False, compression="zstd")
    summary = {
        "city": observation["city"], "scene_id": scene_id,
        "features_intersecting_raster": len(result),
        "eligible_features": int(result.temperature_eligible.sum()),
        "ineligible_features": int((~result.temperature_eligible).sum()),
        "eligibility": {"minimum_area_pixels": minimum_area_pixels, "minimum_valid_pixel_equivalents": minimum_valid_pixels, "minimum_valid_fraction": minimum_valid_fraction},
        "method": "Exact pixel-coverage weighted zonal statistics on 30 m ST_B10 COG",
        "output": str(output_path.relative_to(ROOT)),
        "note": "Eligibility prevents a lot-sized value from being shown when the coarse raster cannot provide the minimum support. Eligible summaries remain observational and are not causal effects.",
    }
    (output_dir / f"{city.casefold().replace(' ', '_')}_{scene_id}.json").write_text(json.dumps(summary, indent=2) + "\n")
    print(json.dumps(summary, indent=2))
    return output_path


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--city", required=True)
    parser.add_argument("--scene", required=True)
    parser.add_argument("--minimum-area-pixels", type=float, default=9.0)
    parser.add_argument("--minimum-valid-pixels", type=float, default=5.0)
    parser.add_argument("--minimum-valid-fraction", type=float, default=0.7)
    args = parser.parse_args()
    calculate(args.city, args.scene, minimum_area_pixels=args.minimum_area_pixels, minimum_valid_pixels=args.minimum_valid_pixels, minimum_valid_fraction=args.minimum_valid_fraction)


if __name__ == "__main__":
    main()
