"""Acquire a real Sentinel-2 L2A scene and produce aligned true-color and NDVI COGs."""
from __future__ import annotations

import argparse
import json
import math
import xml.etree.ElementTree as ET
from datetime import UTC, datetime
from pathlib import Path

import geopandas as gpd
import httpx
import numpy as np
import planetary_computer
import rasterio
from pystac_client import Client
from rasterio.enums import Resampling
from rasterio.transform import from_origin
from rasterio.vrt import WarpedVRT
from rasterio.warp import transform_bounds
from rasterio.windows import Window
from shapely.geometry import box, shape
from shapely.prepared import prep

ROOT = Path(__file__).resolve().parents[1]
CATALOG = "https://planetarycomputer.microsoft.com/api/stac/v1"
COLLECTION = "sentinel-2-l2a"
CLEAR_SCL_CLASSES = (4, 5, 6)  # vegetation, non-vegetated, and water


def reflectance_metadata(xml_text: str) -> tuple[float, dict[str, float]]:
    """Read Sentinel-2 BOA quantification and baseline offsets from SAFE metadata."""
    root = ET.fromstring(xml_text)
    quant_node = next((node for node in root.iter() if node.tag.endswith("BOA_QUANTIFICATION_VALUE")), None)
    if quant_node is None or not quant_node.text:
        raise ValueError("Sentinel-2 SAFE metadata lacks BOA_QUANTIFICATION_VALUE")
    quantification = float(quant_node.text)
    physical_bands = {}
    for node in root.iter():
        if node.tag.endswith("Spectral_Information") and node.attrib.get("physicalBand") and node.attrib.get("bandId"):
            physical_band = node.attrib["physicalBand"]
            suffix = physical_band.removeprefix("B")
            if suffix.isdigit():
                physical_bands[node.attrib["bandId"]] = f"B{int(suffix):02d}"
    offsets = {}
    for node in root.iter():
        if node.tag.endswith("BOA_ADD_OFFSET") and node.text:
            band = physical_bands.get(node.attrib.get("band_id", ""))
            if band:
                offsets[band] = float(node.text)
    if not offsets:
        # Older processing baselines predate additive offsets; absence in the
        # product metadata means a zero offset, rather than guessing a value.
        if "BOA_ADD_OFFSET_VALUES_LIST" in {node.tag.split("}")[-1] for node in root.iter()}:
            raise ValueError("Sentinel-2 metadata has an offset list but no parseable band offsets")
        offsets = {band: 0.0 for band in ("B02", "B03", "B04", "B08")}
    missing = {"B02", "B03", "B04", "B08"} - offsets.keys()
    if missing:
        raise ValueError(f"Sentinel-2 metadata is missing BOA offsets for {sorted(missing)}")
    return quantification, offsets


def discover(city: str, start: str, end: str, max_cloud: float, limit: int) -> list:
    catalog = Client.open(CATALOG)
    search = catalog.search(collections=[COLLECTION], bbox=city_bounds(city), datetime=f"{start}/{end}",
                            query={"eo:cloud_cover": {"lt": max_cloud}}, max_items=limit)
    city_box = box(*city_bounds(city))
    items = [item for item in search.items() if item.geometry and shape(item.geometry).intersects(city_box)]
    # Rank by actual mapped-lot centroid coverage before cloud percentage. A
    # tiny clear sliver should not win over a mostly clear scene covering town.
    lots = gpd.read_parquet(ROOT / "data/processed/parking_lots.parquet")
    city_lots = lots[lots.source_city.str.casefold() == city.casefold()]
    points = city_lots.geometry.centroid.to_crs("EPSG:4326").tolist()
    for item in items:
        footprint = prep(shape(item.geometry))
        item.properties["_parking_coverage"] = sum(footprint.covers(point) for point in points) / max(1, len(points))
    return sorted(items, key=lambda item: (-item.properties["_parking_coverage"], float(item.properties.get("eo:cloud_cover", 100)), item.id))


def city_bounds(city: str) -> list[float]:
    manifest = json.loads((ROOT / "data/processed/parking_manifest.json").read_text())
    record = next((item for item in manifest["cities"] if item["name"].casefold() == city.casefold()), None)
    if not record:
        raise ValueError(f"Unknown parking source city: {city}")
    return record["bbox_wgs84"]


def process(city: str, scene_id: str | None = None, start: str = "2026-06-01", end: str = "2026-08-31", max_cloud: float = 25, limit: int = 100) -> Path:
    parking_path = ROOT / "data/processed/parking_lots.parquet"
    lots = gpd.read_parquet(parking_path)
    lots = lots[lots.source_city.str.casefold() == city.casefold()].to_crs("EPSG:5070")
    if lots.empty:
        raise ValueError(f"No parking polygons found for {city}")
    minx, miny, maxx, maxy = lots.total_bounds
    pad = 1000.0
    minx, miny, maxx, maxy = (math.floor((minx - pad) / 10) * 10, math.floor((miny - pad) / 10) * 10,
                              math.ceil((maxx + pad) / 10) * 10, math.ceil((maxy + pad) / 10) * 10)
    width, height = round((maxx - minx) / 10), round((maxy - miny) / 10)
    transform = from_origin(minx, maxy, 10, 10)
    items = discover(city, start, end, max_cloud, limit)
    if scene_id:
        item = next((candidate for candidate in items if candidate.id == scene_id), None)
        if item is None:
            # Explicit scenes outside the default time window remain selectable.
            catalog = Client.open(CATALOG)
            item = catalog.get_item(scene_id, collection_id=COLLECTION)
            if not item or not item.geometry or not shape(item.geometry).intersects(box(*city_bounds(city))):
                raise ValueError(f"Sentinel-2 scene {scene_id!r} does not intersect {city}")
    elif items:
        item = items[0]
    else:
        raise ValueError(f"No Sentinel-2 L2A scenes meet the search criteria for {city} {start}/{end}")

    for band in ("B02", "B03", "B04", "B08", "SCL", "product-metadata"):
        if band not in item.assets:
            raise ValueError(f"Selected Sentinel-2 scene lacks required asset {band}")
    signed_item = planetary_computer.sign(item)
    metadata_response = httpx.get(signed_item.assets["product-metadata"].href, timeout=60)
    metadata_response.raise_for_status()
    quantification, offsets = reflectance_metadata(metadata_response.text)
    city_slug = city.casefold().replace(" ", "_")
    scene = item.id
    raster_dir = ROOT / "data/raster/vegetation"
    raster_dir.mkdir(parents=True, exist_ok=True)
    truecolor_path = raster_dir / f"{city_slug}_{scene}_truecolor_cog.tif"
    ndvi_path = raster_dir / f"{city_slug}_{scene}_ndvi_cog.tif"
    temp_color = raster_dir / f".{city_slug}_{scene}_truecolor.tif"
    temp_ndvi = raster_dir / f".{city_slug}_{scene}_ndvi.tif"
    base_profile = {"driver": "GTiff", "width": width, "height": height, "crs": "EPSG:5070", "transform": transform,
                    "tiled": True, "blockxsize": 512, "blockysize": 512, "compress": "deflate"}
    color_profile = {**base_profile, "count": 4, "dtype": "uint8"}
    ndvi_profile = {**base_profile, "count": 1, "dtype": "float32", "nodata": -9999.0}
    valid_total = pixels_total = 0
    urls = {band: signed_item.assets[band].href for band in ("B02", "B03", "B04", "B08", "SCL")}
    with rasterio.open(urls["B02"]) as blue_src, rasterio.open(urls["B03"]) as green_src, rasterio.open(urls["B04"]) as red_src, rasterio.open(urls["B08"]) as nir_src, rasterio.open(urls["SCL"]) as scl_src:
        vrt_options = {"crs": "EPSG:5070", "transform": transform, "width": width, "height": height}
        with WarpedVRT(blue_src, **vrt_options, resampling=Resampling.bilinear, dtype="float32") as blue_vrt, \
             WarpedVRT(green_src, **vrt_options, resampling=Resampling.bilinear, dtype="float32") as green_vrt, \
             WarpedVRT(red_src, **vrt_options, resampling=Resampling.bilinear, dtype="float32") as red_vrt, \
             WarpedVRT(nir_src, **vrt_options, resampling=Resampling.bilinear, dtype="float32") as nir_vrt, \
             WarpedVRT(scl_src, **vrt_options, resampling=Resampling.nearest, dtype="uint8") as scl_vrt, \
             rasterio.open(temp_color, "w", **color_profile) as color_dst, rasterio.open(temp_ndvi, "w", **ndvi_profile) as ndvi_dst:
            color_dst.colorinterp = (rasterio.enums.ColorInterp.red, rasterio.enums.ColorInterp.green,
                                     rasterio.enums.ColorInterp.blue, rasterio.enums.ColorInterp.alpha)
            for y in range(0, height, 512):
                for x in range(0, width, 512):
                    window = Window(x, y, min(512, width - x), min(512, height - y))
                    blue_dn, green_dn = blue_vrt.read(1, window=window), green_vrt.read(1, window=window)
                    red_dn, nir_dn, scl = red_vrt.read(1, window=window), nir_vrt.read(1, window=window), scl_vrt.read(1, window=window)
                    clear = np.isin(scl, CLEAR_SCL_CLASSES) & (blue_dn > 0) & (green_dn > 0) & (red_dn > 0) & (nir_dn > 0)
                    blue = (blue_dn + offsets["B02"]) / quantification
                    green = (green_dn + offsets["B03"]) / quantification
                    red = (red_dn + offsets["B04"]) / quantification
                    nir = (nir_dn + offsets["B08"]) / quantification
                    denominator = nir + red
                    valid_ndvi = clear & (denominator > 0)
                    ndvi = np.full(denominator.shape, -9999.0, dtype="float32")
                    np.divide(nir - red, denominator, out=ndvi, where=valid_ndvi)
                    ndvi_dst.write(ndvi, 1, window=window)
                    rgb = np.stack([red, green, blue], axis=0)
                    display = np.clip((rgb - 0.02) / 0.28, 0, 1) ** (1 / 2.2)
                    rgba = np.zeros((4, *clear.shape), dtype="uint8")
                    rgba[:3] = np.round(display * 255).astype("uint8")
                    rgba[3] = clear.astype("uint8") * 255
                    color_dst.write(rgba, window=window)
                    valid_total += int(clear.sum())
                    pixels_total += int(clear.size)
    if not valid_total:
        temp_color.unlink(missing_ok=True)
        temp_ndvi.unlink(missing_ok=True)
        raise ValueError("The selected scene has no clear SCL pixels across the processed parking extent")
    for source_path, target_path in ((temp_color, truecolor_path), (temp_ndvi, ndvi_path)):
        with rasterio.open(source_path) as source:
            profile = source.profile.copy()
            profile.update(driver="COG", compress="DEFLATE", blocksize=512, overview_resampling="average")
            with rasterio.open(target_path, "w", **profile) as target:
                for _, window in source.block_windows(1):
                    target.write(source.read(window=window), window=window)
        source_path.unlink(missing_ok=True)

    summary = {"city": city, "scene_id": item.id, "acquired_at": item.datetime.isoformat() if item.datetime else None,
               "platform": item.properties.get("platform"), "collection": COLLECTION,
               "processing_baseline": item.properties.get("s2:processing_baseline"),
               "scene_cloud_cover_percent": item.properties.get("eo:cloud_cover"),
               "parking_lot_centroid_coverage_fraction": item.properties.get("_parking_coverage"),
               "valid_observation_fraction": valid_total / pixels_total if pixels_total else 0.0,
               "clear_scene_pixels": valid_total, "grid_pixels": pixels_total,
               "crs": "EPSG:5070", "output_resolution_m": 10, "bounds_wgs84": list(transform_bounds("EPSG:5070", "EPSG:4326", minx, miny, maxx, maxy, densify_pts=21)),
               "truecolor_raster": str(truecolor_path.relative_to(ROOT)), "ndvi_raster": str(ndvi_path.relative_to(ROOT)),
               "source_assets": {"blue": "B02", "green": "B03", "red": "B04", "nir": "B08", "scene_classification": "SCL"},
               "boa_quantification_value": quantification, "boa_add_offsets": offsets,
               "reflectance_formula": "(DN + per-band BOA_ADD_OFFSET) / BOA_QUANTIFICATION_VALUE from SAFE product metadata",
               "scl_clear_classes": list(CLEAR_SCL_CLASSES), "scl_excluded_classes": [0, 1, 2, 3, 7, 8, 9, 10, 11],
               "ndvi_formula": "(B08 reflectance - B04 reflectance) / (B08 reflectance + B04 reflectance)",
               "acquired_at_processed": datetime.now(UTC).isoformat(),
               "note": "NDVI is a spectral vegetation index, not tree canopy percentage or a direct measure of shade."}
    manifest_path = ROOT / "data/processed/vegetation_manifest.json"
    data = json.loads(manifest_path.read_text()) if manifest_path.exists() else {"observations": []}
    data["observations"] = [obs for obs in data["observations"] if not (obs["city"].casefold() == city.casefold() and obs["scene_id"] == item.id)]
    data["observations"].append(summary)
    manifest_path.write_text(json.dumps(data, indent=2) + "\n")
    print(json.dumps(summary, indent=2))
    return truecolor_path


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--city", required=True)
    parser.add_argument("--scene")
    parser.add_argument("--start", default="2026-06-01")
    parser.add_argument("--end", default="2026-08-31")
    parser.add_argument("--max-cloud", type=float, default=25)
    parser.add_argument("--limit", type=int, default=100)
    args = parser.parse_args()
    process(args.city, args.scene, args.start, args.end, args.max_cloud, args.limit)


if __name__ == "__main__":
    main()
