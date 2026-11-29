"""Acquire official NLCD tree canopy and summarize canopy over mapped parking."""
from __future__ import annotations

import argparse
import json
import math
import sys
from datetime import UTC, datetime
from pathlib import Path

import geopandas as gpd
import httpx
import rasterio
from exactextract import exact_extract
from rasterio.transform import from_origin
from rasterio.warp import transform_bounds

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from packages.analytics.canopy import canopy_summary

SERVICE = "https://imagery.geoplatform.gov/iipp/rest/services/Vegetation/USFS_EDW_NLCD_TCC_CONUS/ImageServer"
SOURCE = "USDA Forest Service NLCD Tree Canopy Cover, CONUS"
VERSION = "2025.6"


def catalog_item(year: int) -> dict:
    name = f"nlcd_tcc_conus_wgs84_v2025_6_{year}0101_{year}1231"
    response = httpx.get(f"{SERVICE}/query", params={"f": "json", "where": f"name='{name}'", "outFields": "objectid,name", "returnGeometry": "false"}, timeout=30)
    response.raise_for_status()
    payload = response.json()
    if payload.get("error") or not payload.get("features"):
        raise RuntimeError(f"NLCD TCC {year} item is not available: {payload.get('error', name)}")
    return payload["features"][0]["attributes"]


def acquire(city: str, year: int = 2025) -> Path:
    parking_path = ROOT / "data/processed/parking_lots.parquet"
    manifest_path = ROOT / "data/processed/parking_manifest.json"
    if not parking_path.exists() or not manifest_path.exists():
        raise FileNotFoundError("Run `make ingest` before acquiring city canopy data")
    city_entry = next((c for c in json.loads(manifest_path.read_text())["cities"] if c["name"].casefold() == city.casefold()), None)
    if not city_entry:
        raise ValueError(f"Unknown source city: {city}")
    item = catalog_item(year)
    lots = gpd.read_parquet(parking_path)
    lots = lots[lots.source_city.str.casefold() == city.casefold()].copy()
    if lots.empty:
        raise ValueError(f"No parking polygons found for {city}")

    # EPSG:5070 is equal-area and the output grid is explicitly 30 metres.
    lots = lots.to_crs("EPSG:5070")
    minx, miny, maxx, maxy = lots.total_bounds
    pad = 1000.0
    minx, miny, maxx, maxy = (math.floor((minx - pad) / 30) * 30, math.floor((miny - pad) / 30) * 30,
                              math.ceil((maxx + pad) / 30) * 30, math.ceil((maxy + pad) / 30) * 30)
    width, height = round((maxx - minx) / 30), round((maxy - miny) / 30)
    mosaic_rule = {"mosaicMethod": "esriMosaicAttribute", "where": f"objectid={item['objectid']}",
                   "sortField": "objectid", "sortValue": str(item["objectid"]), "ascending": True}
    params = {"f": "image", "bbox": f"{minx},{miny},{maxx},{maxy}", "bboxSR": 5070, "imageSR": 5070,
              "size": f"{width},{height}", "format": "tiff", "pixelType": "U8", "noData": 255,
              "interpolation": "RSP_NearestNeighbor", "mosaicRule": json.dumps(mosaic_rule)}
    response = httpx.get(f"{SERVICE}/exportImage", params=params, timeout=180)
    response.raise_for_status()
    if "image/tiff" not in response.headers.get("content-type", "").lower() and not response.content[:4] in (b"II*\x00", b"MM\x00*"):
        raise RuntimeError(f"Forest Service raster export failed: {response.text[:500]}")

    output_dir = ROOT / "data/raster/canopy"
    output_dir.mkdir(parents=True, exist_ok=True)
    city_slug = city.casefold().replace(" ", "_")
    raw_path = output_dir / f".{city_slug}_{year}.tif"
    output_path = output_dir / f"{city_slug}_{year}_tcc_cog.tif"
    raw_path.write_bytes(response.content)
    try:
        with rasterio.open(raw_path) as source:
            values = source.read(1)
            profile = source.profile.copy()
            profile.update(driver="GTiff", count=1, dtype="uint8", nodata=255, compress="deflate", tiled=True,
                           blockxsize=256, blockysize=256, transform=from_origin(minx, maxy, 30, 30), crs="EPSG:5070")
            values[(values == 254) | (values == 255)] = 255
            temp_path = output_dir / f".{city_slug}_{year}_masked.tif"
            with rasterio.open(temp_path, "w", **profile) as destination:
                destination.write(values, 1)
        with rasterio.open(temp_path) as source:
            profile = source.profile.copy()
            profile.update(driver="COG", compress="DEFLATE", blocksize=512, overview_resampling="average")
            with rasterio.open(output_path, "w", **profile) as destination:
                destination.write(source.read(1), 1)
        temp_path.unlink(missing_ok=True)
    finally:
        raw_path.unlink(missing_ok=True)

    stats = exact_extract(str(output_path), lots[["parking_id", "area_m2", "geometry"]],
                          ["canopy_mean_pct=mean", "canopy_median_pct=median", "canopy_pixel_equivalents=count"],
                          include_cols=["parking_id", "area_m2"], output="pandas", progress=False)
    result = gpd.GeoDataFrame(stats)
    result["canopy_valid_fraction"] = (result.canopy_pixel_equivalents / (result.area_m2 / 900)).clip(upper=1).fillna(0)
    result["canopy_year"] = year
    result["canopy_source_version"] = VERSION
    result["canopy_source"] = SOURCE
    result_path = ROOT / "data/processed/canopy_metrics"
    result_path.mkdir(parents=True, exist_ok=True)
    metrics_path = result_path / f"{city_slug}_{year}_parking.parquet"
    result.to_parquet(metrics_path, index=False, compression="zstd")
    summary_stats = canopy_summary(values, nodata=255)
    summary = {"city": city_entry["name"], "year": year, "dataset": SOURCE, "version": VERSION,
               "source_url": SERVICE, "license": "Publicly accessible USDA Forest Service service; see source disclaimer (no explicit open license retrieved)",
               "spatial_resolution_m": 30, "crs": "EPSG:5070", "raster": str(output_path.relative_to(ROOT)),
               "bounds_wgs84": list(transform_bounds("EPSG:5070", "EPSG:4326", minx, miny, maxx, maxy, densify_pts=21)),
               "parking_metrics": str(metrics_path.relative_to(ROOT)), "parking_features": len(result),
               "valid_canopy_pixel_fraction": summary_stats["valid_pixel_fraction"],
               "canopy_mean_percent": round(summary_stats["mean_percent"], 2) if summary_stats["mean_percent"] is not None else None,
               "no_data_values_masked": [254, 255], "acquired_at": datetime.now(UTC).isoformat(),
               "note": "Canopy cover is a modeled 30 m percent-cover product, not a direct observation of shade or tree condition."}
    manifest = ROOT / "data/processed/canopy_manifest.json"
    data = json.loads(manifest.read_text()) if manifest.exists() else {"observations": []}
    data["observations"] = [o for o in data["observations"] if not (o["city"].casefold() == city.casefold() and o["year"] == year)]
    data["observations"].append(summary)
    manifest.write_text(json.dumps(data, indent=2) + "\n")
    print(json.dumps(summary, indent=2))
    return output_path


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--city", required=True)
    parser.add_argument("--year", type=int, default=2025)
    args = parser.parse_args()
    acquire(args.city, args.year)


if __name__ == "__main__":
    main()
