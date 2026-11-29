import json

import geopandas as gpd
import numpy as np
import pandas as pd
import pytest
import rasterio
from fastapi.testclient import TestClient
from rasterio.transform import from_origin
from shapely.geometry import box

from apps.api.thermal_atlas import main as api

client = TestClient(api.app)


@pytest.fixture(autouse=True)
def local_api_data(tmp_path, monkeypatch):
    """Build a tiny isolated dataset so API tests never depend on downloaded data."""
    root = tmp_path
    processed = root / "data/processed"
    raster_dir = root / "data/raster"
    lot_metrics_dir = processed / "lot_metrics"
    canopy_metrics_dir = processed / "canopy_metrics"
    for directory in (processed, raster_dir, lot_metrics_dir, canopy_metrics_dir):
        directory.mkdir(parents=True, exist_ok=True)

    lots = gpd.GeoDataFrame(
        {
            "parking_id": ["lot-1", "lot-2"],
            "source_city": ["Phoenix", "Phoenix"],
            "area_m2": [100_000.0, 120_000.0],
            "perimeter_m": [1_300.0, 1_400.0],
            "compactness": [0.74, 0.77],
        },
        geometry=[
            box(-112.05, 33.45, -112.04, 33.46),
            box(-112.00, 33.45, -111.99, 33.46),
        ],
        crs="EPSG:4326",
    ).to_crs(5070)
    parquet = processed / "parking_lots.parquet"
    lots.to_parquet(parquet, index=False)

    scene_id = "test-landsat-scene"
    optical_scene_id = "test-sentinel-scene"
    (processed / "parking_manifest.json").write_text(
        json.dumps(
            {
                "cities": [
                    {
                        "name": "Phoenix",
                        "lot_count": len(lots),
                        "bbox_wgs84": [-112.06, 33.44, -111.98, 33.47],
                    }
                ]
            }
        )
    )

    def write_raster(name, count, dtype, values):
        path = raster_dir / name
        array = np.full((count, 32, 32), values, dtype=dtype)
        with rasterio.open(
            path,
            "w",
            driver="GTiff",
            width=32,
            height=32,
            count=count,
            dtype=dtype,
            crs="EPSG:4326",
            transform=from_origin(-112.1, 33.6, 0.01, 0.01),
        ) as dataset:
            dataset.write(array)
        return str(path.relative_to(root))

    thermal_raster = write_raster("thermal.tif", 1, "float32", 38.0)
    canopy_raster = write_raster("canopy.tif", 1, "uint8", 35)
    truecolor_raster = write_raster("truecolor.tif", 4, "uint8", 120)
    ndvi_raster = write_raster("ndvi.tif", 1, "float32", 0.4)
    (processed / "thermal_manifest.json").write_text(
        json.dumps(
            {
                "observations": [
                    {
                        "city": "Phoenix",
                        "scene_id": scene_id,
                        "acquired_at": "2026-01-01T00:00:00+00:00",
                        "raster": thermal_raster,
                    }
                ]
            }
        )
    )
    (processed / "canopy_manifest.json").write_text(
        json.dumps(
            {
                "observations": [
                    {
                        "city": "Phoenix",
                        "year": 2025,
                        "raster": canopy_raster,
                    }
                ]
            }
        )
    )
    (processed / "vegetation_manifest.json").write_text(
        json.dumps(
            {
                "observations": [
                    {
                        "city": "Phoenix",
                        "scene_id": optical_scene_id,
                        "truecolor_raster": truecolor_raster,
                        "ndvi_raster": ndvi_raster,
                    }
                ]
            }
        )
    )
    pd.DataFrame(
        {
            "parking_id": ["lot-1", "lot-2"],
            "temperature_eligible": [True, True],
            "lot_mean_c": [38.0, 39.0],
        }
    ).to_parquet(lot_metrics_dir / f"phoenix_{scene_id}.parquet", index=False)
    pd.DataFrame(
        {
            "parking_id": ["lot-1", "lot-2"],
            "canopy_mean_pct": [20.0, 30.0],
            "canopy_year": [2025, 2025],
        }
    ).to_parquet(canopy_metrics_dir / "phoenix_2025_parking.parquet", index=False)

    monkeypatch.setattr(api, "ROOT", root)
    monkeypatch.setattr(api, "PARQUET", parquet)
    monkeypatch.setattr(api, "MANIFEST", processed / "parking_manifest.json")
    api.dataset.cache_clear()
    api.lot_metrics.cache_clear()
    api.canopy_metrics.cache_clear()
    yield
    api.dataset.cache_clear()
    api.lot_metrics.cache_clear()
    api.canopy_metrics.cache_clear()


def test_health():
    res = client.get("/api/health")
    assert res.status_code == 200
    data = res.json()
    assert data["status"] == "ok"
    assert data["parking_ready"] is True
    assert data["thermal_observations"] >= 1


def test_cities_list():
    res = client.get("/api/cities")
    assert res.status_code == 200
    data = res.json()
    assert "cities" in data
    assert len(data["cities"]) == 1
    phoenix = next((c for c in data["cities"] if c["name"] == "Phoenix"), None)
    assert phoenix is not None
    assert phoenix["lot_count"] == 2


def test_parking_features_query():
    res = client.get("/api/parking/Phoenix?limit=15")
    assert res.status_code == 200
    data = res.json()
    assert data["type"] == "FeatureCollection"
    assert len(data["features"]) == 2
    assert data["meta"]["city"] == "Phoenix"
    assert data["meta"]["matched"] == 2
    assert data["meta"]["lot_metrics_available"] is True
    assert data["meta"]["canopy_metrics_available"] is True


def test_parking_bbox_filter():
    res = client.get("/api/parking/Phoenix?bbox=-112.06,33.44,-112.03,33.47&limit=50")
    assert res.status_code == 200
    data = res.json()
    assert data["type"] == "FeatureCollection"
    assert len(data["features"]) == 1


def test_parking_errors():
    res_404 = client.get("/api/parking/UnknownCity")
    assert res_404.status_code == 404

    res_400 = client.get("/api/parking/Phoenix?bbox=invalid")
    assert res_400.status_code == 400

    res_422 = client.get("/api/parking/Phoenix?limit=0")
    assert res_422.status_code == 422


def test_density_grid():
    res = client.get("/api/density/Phoenix?cell_m=1000")
    assert res.status_code == 200
    data = res.json()
    assert data["type"] == "FeatureCollection"
    assert len(data["features"]) > 0
    assert data["features"][0]["properties"]["lots_per_km2"] >= 0


def test_temperature_endpoints():
    res = client.get("/api/temperature/Phoenix")
    assert res.status_code == 200
    data = res.json()
    assert data["available"] is True
    assert len(data["observations"]) >= 1

    scene_id = data["observations"][0]["scene_id"]
    res_preview = client.get(f"/api/temperature/Phoenix/{scene_id}/preview.png")
    assert res_preview.status_code == 200
    assert res_preview.headers["content-type"] == "image/png"
    assert res_preview.content


def test_canopy_endpoints():
    res = client.get("/api/canopy/Phoenix")
    assert res.status_code == 200
    data = res.json()
    assert data["available"] is True

    res_preview = client.get("/api/canopy/Phoenix/2025/preview.png")
    assert res_preview.status_code == 200
    assert res_preview.headers["content-type"] == "image/png"
    assert res_preview.content


def test_vegetation_endpoints():
    res = client.get("/api/vegetation/Phoenix")
    assert res.status_code == 200
    data = res.json()
    assert data["available"] is True
    scene_id = data["observations"][0]["scene_id"]

    res_tc = client.get(f"/api/vegetation/Phoenix/{scene_id}/truecolor.png")
    assert res_tc.status_code == 200
    assert res_tc.headers["content-type"] == "image/png"

    res_ndvi = client.get(f"/api/vegetation/Phoenix/{scene_id}/ndvi.png")
    assert res_ndvi.status_code == 200
    assert res_ndvi.headers["content-type"] == "image/png"
