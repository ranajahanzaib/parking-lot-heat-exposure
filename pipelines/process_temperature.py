"""Create a QA-masked Landsat ST_B10 COG clipped to one city extent."""
from __future__ import annotations

import argparse
import json
from datetime import UTC, datetime
from pathlib import Path

import numpy as np
import planetary_computer
import rasterio
from pystac_client import Client
from rasterio.shutil import copy as rio_copy
from rasterio.transform import array_bounds
from rasterio.warp import transform_bounds
from rasterio.windows import Window, from_bounds

ROOT = Path(__file__).resolve().parents[1]
CATALOG = "https://planetarycomputer.microsoft.com/api/stac/v1"
REJECT_BITS = sum(1 << bit for bit in range(6))


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--city", required=True)
    parser.add_argument("--scene", required=True)
    parser.add_argument("--output", default=None)
    parser.add_argument("--minimum-cloud-distance-km", type=float, default=1.0)
    args = parser.parse_args()

    manifest = json.loads((ROOT / "data/processed/parking_manifest.json").read_text())
    city_record = next((c for c in manifest["cities"] if c["name"].casefold() == args.city.casefold()), None)
    if not city_record:
        raise ValueError(f"Unknown city: {args.city}")
    catalog = Client.open(CATALOG)
    item = next(catalog.search(collections=["landsat-c2-l2"], ids=[args.scene]).items(), None)
    if item is None:
        raise ValueError(f"Scene {args.scene!r} was not found in landsat-c2-l2")
    planetary_computer.sign_inplace(item)
    assets = item.assets
    thermal_key = next((key for key, asset in assets.items() if "temperature" in (asset.roles or []) and any(b.get("unit", "").casefold() in {"kelvin", "k"} for b in asset.extra_fields.get("raster:bands", []))), None)
    qa_pixel_key = next((key for key, asset in assets.items() if any("fill" in b.get("name", "").casefold() for b in asset.extra_fields.get("classification:bitfields", [])) and any("cloud" in b.get("name", "").casefold() for b in asset.extra_fields.get("classification:bitfields", []))), None)
    qa_radsat_key = next((key for key, asset in assets.items() if "saturation" in (asset.roles or [])), None)
    if not thermal_key or not qa_pixel_key or not qa_radsat_key:
        raise ValueError(f"Scene {args.scene} lacks a discoverable temperature or required quality asset")

    with rasterio.open(assets[thermal_key].href) as thermal:
        west, south, east, north = city_record["bbox_wgs84"]
        projected = transform_bounds("EPSG:4326", thermal.crs, west, south, east, north, densify_pts=21)
        intersection = (
            max(projected[0], thermal.bounds.left), max(projected[1], thermal.bounds.bottom),
            min(projected[2], thermal.bounds.right), min(projected[3], thermal.bounds.top),
        )
        if intersection[0] >= intersection[2] or intersection[1] >= intersection[3]:
            raise ValueError(f"Scene {args.scene} does not cover the {args.city} parking extent")
        raw_window = from_bounds(*intersection, transform=thermal.transform)
        window = Window(int(raw_window.col_off), int(raw_window.row_off), int(raw_window.width + 1), int(raw_window.height + 1))
        window = window.intersection(Window(0, 0, thermal.width, thermal.height))
        st_dn = thermal.read(1, window=window)
        source_transform = thermal.window_transform(window)
        raster_crs = thermal.crs
        scale = thermal.scales[0]
        offset = thermal.offsets[0]
        nodata = thermal.nodata

    with rasterio.open(assets[qa_pixel_key].href) as src:
        qa = src.read(1, window=window)
    with rasterio.open(assets[qa_radsat_key].href) as src:
        radsat = src.read(1, window=window)
    cloud_distance_key = next((key for key, asset in assets.items() if any(b.get("unit", "").casefold() == "kilometer" for b in asset.extra_fields.get("raster:bands", []))), None)
    if cloud_distance_key:
        with rasterio.open(assets[cloud_distance_key].href) as src:
            cloud_distance = src.read(1, window=window)
        cdist_meta = assets[cloud_distance_key].extra_fields["raster:bands"][0]
        cloud_distance_km = cloud_distance.astype("float32") * cdist_meta.get("scale", 1.0)
    else:
        cloud_distance_km = None
    qa_clear = (qa.astype("uint16") & REJECT_BITS) == 0
    valid = qa_clear & (radsat == 0) & (st_dn > 0)
    if cloud_distance_km is not None:
        valid &= (cloud_distance_km >= args.minimum_cloud_distance_km) & (cloud_distance >= 0)
    if nodata is not None:
        valid &= st_dn != nodata

    # Metadata from the STAC item identifies the asset as temperature. The native
    # raster scale/offset are preferred; Collection 2 constants are a fallback.
    raster_bands = assets[thermal_key].extra_fields.get("raster:bands", [{}])
    stac_scale = raster_bands[0].get("scale", 0.00341802)
    stac_offset = raster_bands[0].get("offset", 149.0)
    if scale == 1 and offset == 0:
        scale, offset = stac_scale, stac_offset
    elif not np.isclose(scale, stac_scale) or not np.isclose(offset, stac_offset):
        raise ValueError("Raster embedded scale/offset conflicts with STAC metadata; refusing ambiguous scaling")
    celsius = st_dn.astype("float32") * scale + offset - 273.15
    celsius[~valid] = -9999.0
    output = Path(args.output) if args.output else ROOT / "data/raster" / args.city.lower().replace(" ", "_") / f"{args.scene}_lst_cog.tif"
    output.parent.mkdir(parents=True, exist_ok=True)
    temporary = output.with_suffix(".tmp.tif")
    profile = {
        "driver": "GTiff", "height": celsius.shape[0], "width": celsius.shape[1], "count": 1,
        "dtype": "float32", "crs": raster_crs,
    }
    profile.update(transform=source_transform)
    profile.update(compress="DEFLATE", tiled=True, nodata=-9999.0)
    with rasterio.open(temporary, "w", **profile) as dst:
        dst.write(celsius, 1)
        dst.set_band_description(1, "Landsat Collection 2 Level-2 surface temperature (Celsius)")
        dst.update_tags(1, units="degree_Celsius", source_asset=f"{thermal_key} / ST_B10", applied_scale=scale, applied_offset_kelvin=offset, qa_pixel_asset=qa_pixel_key, qa_pixel_rejected_bits="0,1,2,3,4,5", qa_radsat_asset=qa_radsat_key, qa_radsat="zero only", cloud_distance_asset=cloud_distance_key or "unavailable", minimum_cloud_distance_km=args.minimum_cloud_distance_km)
    rio_copy(temporary, output, driver="COG", compress="DEFLATE", overview_resampling="AVERAGE", nodata=-9999.0)
    temporary.unlink()
    left, bottom, right, top = array_bounds(celsius.shape[0], celsius.shape[1], source_transform)
    bounds_wgs84 = list(transform_bounds(profile["crs"], "EPSG:4326", left, bottom, right, top, densify_pts=21))
    clear_values = celsius[valid]
    result = {
        "city": city_record["name"], "scene_id": item.id,
        "acquired_at": item.datetime.isoformat() if item.datetime else None,
        "platform": item.properties.get("platform"), "scene_cloud_cover_percent": item.properties.get("eo:cloud_cover"),
        "asset_keys": list(assets), "thermal_asset": thermal_key, "quality_assets": [qa_pixel_key, qa_radsat_key, *([cloud_distance_key] if cloud_distance_key else [])],
        "st_qa_asset_available": "st_qa" in assets or "stqa" in assets,
    "crs": str(profile["crs"]),
        "bounds": [left, bottom, right, top], "valid_fraction": round(float(valid.mean()), 5),
        "bounds_wgs84": bounds_wgs84,
        "valid_pixel_count": int(valid.sum()), "temperature_celsius_p02": round(float(np.percentile(clear_values, 2)), 2) if clear_values.size else None,
        "temperature_celsius_median": round(float(np.median(clear_values)), 2) if clear_values.size else None,
        "temperature_celsius_p98": round(float(np.percentile(clear_values, 98)), 2) if clear_values.size else None,
        "minimum_cloud_distance_km": args.minimum_cloud_distance_km, "cloud_distance_applied": cloud_distance_key is not None,
        "qa_note": "QA_PIXEL bits 0-5 and any QA_RADSAT flag masked. ST_QA asset absent in this catalog item's asset list." if not any("uncertainty" in (asset.roles or []) for asset in assets.values()) else "QA_PIXEL, QA_RADSAT and ST_QA asset are recorded; ST_QA uncertainty threshold not yet applied.",
        "processing_note": "Scene-scale extent summary only; cloud percentage is scene metadata and thermal pixels are not parking-lot averages.",
        "processed_at": datetime.now(UTC).isoformat(), "raster": str(output.relative_to(ROOT)),
    }
    with rasterio.open(output) as processed:
        result["pixel_size_m"] = list(processed.res)
    catalog_path = ROOT / "data/processed/thermal_manifest.json"
    catalog_path.parent.mkdir(parents=True, exist_ok=True)
    existing = json.loads(catalog_path.read_text()) if catalog_path.exists() else {"observations": []}
    existing["observations"] = [o for o in existing["observations"] if not (o["city"] == result["city"] and o["scene_id"] == result["scene_id"])] + [result]
    catalog_path.write_text(json.dumps(existing, indent=2) + "\n")
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
