from fastapi.testclient import TestClient

from apps.api.thermal_atlas.main import app

client = TestClient(app)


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
    assert len(data["cities"]) == 15
    phoenix = next((c for c in data["cities"] if c["name"] == "Phoenix"), None)
    assert phoenix is not None
    assert phoenix["lot_count"] == 15381


def test_parking_features_query():
    res = client.get("/api/parking/Phoenix?limit=15")
    assert res.status_code == 200
    data = res.json()
    assert data["type"] == "FeatureCollection"
    assert len(data["features"]) == 15
    assert data["meta"]["city"] == "Phoenix"
    assert data["meta"]["matched"] == 15381
    assert data["meta"]["lot_metrics_available"] is True
    assert data["meta"]["canopy_metrics_available"] is True


def test_parking_bbox_filter():
    res = client.get("/api/parking/Phoenix?bbox=-112.1,33.4,-112.0,33.5&limit=50")
    assert res.status_code == 200
    data = res.json()
    assert data["type"] == "FeatureCollection"
    assert len(data["features"]) <= 50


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
    assert len(res_preview.content) > 1000


def test_canopy_endpoints():
    res = client.get("/api/canopy/Phoenix")
    assert res.status_code == 200
    data = res.json()
    assert data["available"] is True

    res_preview = client.get("/api/canopy/Phoenix/2025/preview.png")
    assert res_preview.status_code == 200
    assert res_preview.headers["content-type"] == "image/png"
    assert len(res_preview.content) > 1000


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
