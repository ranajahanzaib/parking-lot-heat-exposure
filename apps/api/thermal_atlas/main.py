"""Read-only API over the locally processed GeoParquet and public STAC catalog."""
from __future__ import annotations

import json
import math
import os
from functools import lru_cache
from pathlib import Path

import geopandas as gpd
import httpx
import numpy as np
import rasterio
from fastapi import FastAPI, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import Response
from PIL import Image
from pystac_client import Client
from shapely.geometry import box, mapping

ROOT = Path(__file__).resolve().parents[3]
PARQUET = Path(os.getenv("THERMAL_ATLAS_PARQUET", ROOT / "data/processed/parking_lots.parquet"))
MANIFEST = Path(os.getenv("THERMAL_ATLAS_MANIFEST", ROOT / "data/processed/parking_manifest.json"))
STAC_URL = "https://planetarycomputer.microsoft.com/api/stac/v1"
app = FastAPI(title="Thermal Atlas API", version="0.1.0", description="Parking geodata and Landsat scene discovery")
app.add_middleware(CORSMiddleware, allow_origin_regex=r"https?://(localhost|127\.0\.0\.1)(:\d+)?", allow_methods=["GET"], allow_headers=["*"])


@lru_cache(maxsize=1)
def dataset() -> gpd.GeoDataFrame:
    if not PARQUET.exists():
        raise HTTPException(503, "Parking data is not processed. Run: make ingest")
    return gpd.read_parquet(PARQUET)


def manifest() -> dict:
    return json.loads(MANIFEST.read_text()) if MANIFEST.exists() else {"cities": []}


def thermal_manifest() -> dict:
    path = ROOT / "data/processed/thermal_manifest.json"
    return json.loads(path.read_text()) if path.exists() else {"observations": []}


def canopy_manifest() -> dict:
    path = ROOT / "data/processed/canopy_manifest.json"
    return json.loads(path.read_text()) if path.exists() else {"observations": []}


def vegetation_manifest() -> dict:
    path = ROOT / "data/processed/vegetation_manifest.json"
    return json.loads(path.read_text()) if path.exists() else {"observations": []}


@lru_cache(maxsize=16)
def lot_metrics(city: str, scene_id: str) -> dict[str, dict]:
    path = ROOT / "data/processed/lot_metrics" / f"{city.casefold().replace(' ', '_')}_{scene_id}.parquet"
    if not path.exists():
        return {}
    import pandas as pd
    frame = pd.read_parquet(path)
    return {str(row["parking_id"]): row for row in frame.to_dict(orient="records")}


@lru_cache(maxsize=16)
def canopy_metrics(city: str, year: int) -> dict[str, dict]:
    path = ROOT / "data/processed/canopy_metrics" / f"{city.casefold().replace(' ', '_')}_{year}_parking.parquet"
    if not path.exists():
        return {}
    import pandas as pd
    frame = pd.read_parquet(path)
    return {str(row["parking_id"]): row for row in frame.to_dict(orient="records")}


def json_value(value):
    if hasattr(value, "item"):
        value = value.item()
    if isinstance(value, float) and not math.isfinite(value):
        return None
    return value


@app.get("/api/health")
def health():
    return {"status": "ok", "parking_ready": PARQUET.exists(), "thermal_observations": len(thermal_manifest()["observations"])}


@app.get("/api/cities")
def cities():
    return {"cities": manifest().get("cities", []), "source": "UTEL-UIUC/Parking-Lot-15cities"}


@app.get("/api/parking/{city}")
def parking(city: str, bbox: str | None = None, limit: int = Query(2500, ge=1, le=10000)):
    frame = dataset()
    selected = frame[frame.source_city.str.casefold() == city.casefold()]
    if selected.empty:
        raise HTTPException(404, f"No parking features for {city}")
    if bbox:
        try:
            west, south, east, north = map(float, bbox.split(","))
            if west >= east or south >= north or abs(south) > 90 or abs(north) > 90:
                raise ValueError
            region = gpd.GeoSeries([box(west, south, east, north)], crs=4326).to_crs(selected.crs).iloc[0]
            indexes = selected.sindex.query(region, predicate="intersects")
            selected = selected.iloc[indexes]
        except ValueError as exc:
            raise HTTPException(400, "bbox must be west,south,east,north") from exc
    total = len(selected)
    if total > limit:
        step = total / limit
        indices = (np.arange(limit) * step).astype(int)
        selected = selected.iloc[indices]
    observations = [o for o in thermal_manifest()["observations"] if o["city"].casefold() == city.casefold()]
    observation = max(observations, key=lambda o: o["acquired_at"]) if observations else None
    metrics = lot_metrics(city, observation["scene_id"]) if observation else {}
    canopy_observations = [o for o in canopy_manifest()["observations"] if o["city"].casefold() == city.casefold()]
    canopy_observation = max(canopy_observations, key=lambda o: o["year"]) if canopy_observations else None
    canopy = canopy_metrics(city, canopy_observation["year"]) if canopy_observation else {}
    selected = selected.to_crs(4326)
    features = []
    for r in selected.itertuples():
        stats = metrics.get(str(r.parking_id), {})
        properties = {"parking_id": r.parking_id, "city": r.source_city, "area_m2": round(float(r.area_m2), 1), "perimeter_m": round(float(r.perimeter_m), 1), "compactness": None if r.compactness != r.compactness else round(float(r.compactness), 4)}
        if stats:
            properties.update({key: json_value(value) for key, value in stats.items() if key in {"temperature_eligible", "lot_mean_c", "lot_median_c", "lot_stdev_c", "valid_pixel_equivalents", "valid_pixel_fraction", "eligibility_reason"}})
        canopy_stats = canopy.get(str(r.parking_id), {})
        if canopy_stats:
            properties.update({key: json_value(value) for key, value in canopy_stats.items() if key in {"canopy_mean_pct", "canopy_median_pct", "canopy_valid_fraction", "canopy_year"}})
        features.append({"type": "Feature", "id": r.parking_id, "geometry": mapping(r.geometry), "properties": properties})
    return {"type": "FeatureCollection", "features": features, "meta": {"city": city, "returned": len(selected), "matched": total, "truncated": total > limit, "crs": "EPSG:4326", "source_geometry": "published simplified polygons", "thermal_scene_id": observation["scene_id"] if observation else None, "lot_metrics_available": bool(metrics), "canopy_year": canopy_observation["year"] if canopy_observation else None, "canopy_metrics_available": bool(canopy)}}


@app.get("/api/density/{city}")
def density(city: str, cell_m: int = Query(1000, ge=250, le=5000)):
    frame = dataset()
    selected = frame[frame.source_city.str.casefold() == city.casefold()]
    if selected.empty:
        raise HTTPException(404, f"No parking features for {city}")
    points = selected.geometry.centroid
    cells_x = (points.x // cell_m).astype("int64")
    cells_y = (points.y // cell_m).astype("int64")
    grouped = {}
    for x, y in zip(cells_x, cells_y):
        grouped[(int(x), int(y))] = grouped.get((int(x), int(y)), 0) + 1
    keys = list(grouped)
    geometries = gpd.GeoSeries([box(x * cell_m, y * cell_m, (x + 1) * cell_m, (y + 1) * cell_m) for x, y in keys], crs=selected.crs).to_crs(4326)
    features = []
    for (x, y), geom in zip(keys, geometries):
        count = grouped[(x, y)]
        features.append({"type": "Feature", "id": f"{x}-{y}", "geometry": mapping(geom), "properties": {"lot_count": count, "lots_per_km2": count * (1_000_000 / cell_m**2)}})
    return {"type": "FeatureCollection", "features": features, "meta": {"city": city, "cell_size_m": cell_m, "measure": "centroid count per square kilometer", "source": "mapped parking polygons"}}


@app.get("/api/scenes/{city}")
def scenes(city: str, start: str = "2020-01-01", end: str = "2026-12-31", limit: int = Query(30, ge=1, le=100)):
    record = next((c for c in manifest().get("cities", []) if c["name"].casefold() == city.casefold()), None)
    if not record:
        raise HTTPException(404, f"Unknown city: {city}")
    try:
        catalog = Client.open(STAC_URL)
        search = catalog.search(collections=["landsat-c2-l2"], bbox=record["bbox_wgs84"], datetime=f"{start}/{end}", limit=min(limit, 100), max_items=limit)
        items = []
        for item in search.items():
            assets = {key: {"href": asset.href, "type": asset.media_type, "roles": asset.roles, "title": asset.title} for key, asset in item.assets.items()}
            items.append({"id": item.id, "datetime": item.datetime.isoformat() if item.datetime else None, "platform": item.properties.get("platform"), "cloud_cover": item.properties.get("eo:cloud_cover"), "geometry": item.geometry, "assets": assets})
        return {"city": record["name"], "collection": "landsat-c2-l2", "items": items, "count": len(items), "note": "Catalog discovery only; no temperature measurements are calculated until QA-masked ST_B10 processing runs."}
    except (httpx.HTTPError, Exception) as exc:
        raise HTTPException(502, f"Landsat STAC discovery failed: {exc}") from exc


@app.get("/api/temperature/{city}")
def temperature(city: str):
    observations = [o for o in thermal_manifest()["observations"] if o["city"].casefold() == city.casefold()]
    return {"city": city, "available": bool(observations), "observations": observations}


@app.get("/api/canopy/{city}")
def canopy_data(city: str):
    observations = [o for o in canopy_manifest()["observations"] if o["city"].casefold() == city.casefold()]
    return {"city": city, "available": bool(observations), "observations": observations}


@app.get("/api/canopy/{city}/{year}/preview.png")
def canopy_preview(city: str, year: int):
    observation = next((o for o in canopy_manifest()["observations"] if o["city"].casefold() == city.casefold() and o["year"] == year), None)
    if not observation:
        raise HTTPException(404, "No processed tree canopy raster for this city and year")
    raster_path = ROOT / observation["raster"]
    if not raster_path.exists():
        raise HTTPException(503, f"Processed raster is missing: {observation['raster']}")
    with rasterio.open(raster_path) as src:
        scale = min(1.0, 1200 / max(src.width, src.height))
        width, height = max(1, round(src.width * scale)), max(1, round(src.height * scale))
        values = src.read(1, out_shape=(height, width), resampling=rasterio.enums.Resampling.nearest)
        nodata = src.nodata
    valid = (values != nodata) & (values <= 100)
    stops = np.array([0, 1, 10, 30, 60, 100])
    colors = np.array([[27, 35, 31], [75, 105, 68], [107, 145, 80], [148, 178, 105], [194, 215, 142], [231, 241, 190]], dtype="float32")
    normalized = np.clip(values, 0, 100)
    rgb = np.stack([np.interp(normalized, stops, colors[:, channel]) for channel in range(3)], axis=-1).astype("uint8")
    rgba = np.concatenate([rgb, (valid * 220).astype("uint8")[..., None]], axis=-1)
    import io
    output = io.BytesIO()
    Image.fromarray(rgba, mode="RGBA").save(output, format="PNG", optimize=True)
    return Response(output.getvalue(), media_type="image/png", headers={"Cache-Control": "public, max-age=3600"})


@app.get("/api/vegetation/{city}")
def vegetation(city: str):
    observations = [o for o in vegetation_manifest()["observations"] if o["city"].casefold() == city.casefold()]
    return {"city": city, "available": bool(observations), "observations": observations}


@app.get("/api/vegetation/{city}/{scene_id}/truecolor.png")
def truecolor_preview(city: str, scene_id: str):
    observation = next((o for o in vegetation_manifest()["observations"] if o["city"].casefold() == city.casefold() and o["scene_id"] == scene_id), None)
    if not observation:
        raise HTTPException(404, "No processed Sentinel-2 true-color raster for this city and scene")
    raster_path = ROOT / observation["truecolor_raster"]
    if not raster_path.exists():
        raise HTTPException(503, f"Processed raster is missing: {observation['truecolor_raster']}")
    with rasterio.open(raster_path) as src:
        scale = min(1.0, 1200 / max(src.width, src.height))
        width, height = max(1, round(src.width * scale)), max(1, round(src.height * scale))
        rgba = src.read(out_shape=(src.count, height, width), resampling=rasterio.enums.Resampling.average).transpose(1, 2, 0)
    import io
    output = io.BytesIO()
    Image.fromarray(rgba.astype("uint8"), mode="RGBA").save(output, format="PNG", optimize=True)
    return Response(output.getvalue(), media_type="image/png", headers={"Cache-Control": "public, max-age=3600"})


@app.get("/api/vegetation/{city}/{scene_id}/ndvi.png")
def ndvi_preview(city: str, scene_id: str):
    observation = next((o for o in vegetation_manifest()["observations"] if o["city"].casefold() == city.casefold() and o["scene_id"] == scene_id), None)
    if not observation:
        raise HTTPException(404, "No processed Sentinel-2 NDVI raster for this city and scene")
    raster_path = ROOT / observation["ndvi_raster"]
    if not raster_path.exists():
        raise HTTPException(503, f"Processed raster is missing: {observation['ndvi_raster']}")
    with rasterio.open(raster_path) as src:
        scale = min(1.0, 1200 / max(src.width, src.height))
        width, height = max(1, round(src.width * scale)), max(1, round(src.height * scale))
        values = src.read(1, out_shape=(height, width), resampling=rasterio.enums.Resampling.average)
        nodata = src.nodata
    valid = np.isfinite(values) & (values != nodata)
    stops = np.array([-1.0, -0.2, 0.0, 0.2, 0.6, 1.0])
    colors = np.array([[78, 84, 110], [111, 125, 131], [171, 173, 143], [133, 168, 112], [72, 135, 81], [26, 83, 54]], dtype="float32")
    normalized = np.clip(values, -1, 1)
    rgb = np.stack([np.interp(normalized, stops, colors[:, channel]) for channel in range(3)], axis=-1).astype("uint8")
    rgba = np.concatenate([rgb, (valid * 225).astype("uint8")[..., None]], axis=-1)
    import io
    output = io.BytesIO()
    Image.fromarray(rgba, mode="RGBA").save(output, format="PNG", optimize=True)
    return Response(output.getvalue(), media_type="image/png", headers={"Cache-Control": "public, max-age=3600"})


@app.get("/api/temperature/{city}/{scene_id}/preview.png")
def temperature_preview(city: str, scene_id: str):
    obs = next((o for o in thermal_manifest()["observations"] if o["city"].casefold() == city.casefold() and o["scene_id"] == scene_id), None)
    if not obs:
        raise HTTPException(404, "No processed Landsat temperature raster for this city and scene")
    raster_path = ROOT / obs["raster"]
    if not raster_path.exists():
        raise HTTPException(503, f"Processed raster is missing: {obs['raster']}")
    with rasterio.open(raster_path) as src:
        scale = min(1.0, 1200 / max(src.width, src.height))
        width, height = max(1, round(src.width * scale)), max(1, round(src.height * scale))
        values = src.read(1, out_shape=(height, width), resampling=rasterio.enums.Resampling.average)
        nodata = src.nodata
    valid = np.isfinite(values) & (values != nodata)
    normalized = np.clip((values - 20.0) / 35.0, 0, 1)
    stops = np.array([0.0, 0.28, 0.58, 0.82, 1.0])
    colors = np.array([[47, 97, 116], [111, 154, 126], [222, 190, 107], [226, 119, 61], [162, 48, 43]], dtype="float32")
    rgb = np.stack([np.interp(normalized, stops, colors[:, channel]) for channel in range(3)], axis=-1).astype("uint8")
    rgba = np.concatenate([rgb, (valid * 220).astype("uint8")[..., None]], axis=-1)
    import io
    output = io.BytesIO()
    Image.fromarray(rgba, mode="RGBA").save(output, format="PNG", optimize=True)
    return Response(output.getvalue(), media_type="image/png", headers={"Cache-Control": "public, max-age=3600"})
