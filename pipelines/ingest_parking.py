"""Download and normalize UTEL-UIUC's 15-city parking polygons."""
from __future__ import annotations

import hashlib
import json
import zipfile
from datetime import UTC, datetime
from pathlib import Path

import duckdb
import geopandas as gpd
import httpx
from shapely import make_valid

ROOT = Path(__file__).resolve().parents[1]
RAW = ROOT / "data/raw/parking"
OUT = ROOT / "data/processed"
URL = "https://huggingface.co/datasets/UTEL-UIUC/Parking-Lot-15cities/resolve/main/15cities_parking_data.zip"


def acquire() -> Path:
    RAW.mkdir(parents=True, exist_ok=True)
    archive = RAW / "15cities_parking_data.zip"
    if not archive.exists():
        with httpx.stream("GET", URL, follow_redirects=True, timeout=180) as response:
            response.raise_for_status()
            with archive.open("wb") as stream:
                for chunk in response.iter_bytes():
                    stream.write(chunk)
    with zipfile.ZipFile(archive) as zf:
        zf.extractall(RAW)
    candidates = list(RAW.rglob("*.shp"))
    if not candidates:
        raise FileNotFoundError(f"No Shapefile found in {archive}")
    return candidates[0]


def stable_id(city: str, wkb: bytes) -> str:
    return hashlib.sha256(city.encode() + b":" + wkb).hexdigest()[:20]


def main() -> None:
    source = acquire()
    lots = gpd.read_file(source)
    if "city_name" not in lots.columns or lots.crs is None:
        raise ValueError("Expected city_name attribute and declared source CRS")
    source_crs = lots.crs.to_string()
    if lots.crs.to_epsg() != 5070:
        lots = lots.to_crs(5070)
    source_feature_count = len(lots)
    lots = lots[lots.geometry.notna() & ~lots.geometry.is_empty].copy()
    removed_empty = source_feature_count - len(lots)
    repair_flags = ~lots.geometry.is_valid
    invalid_count = int(repair_flags.sum())
    if invalid_count:
        lots.geometry = lots.geometry.map(make_valid)
    polygonal = lots.geometry.geom_type.isin(["Polygon", "MultiPolygon"])
    removed_non_polygon = int((~polygonal).sum())
    lots = lots[polygonal].copy()
    lots["source_city"] = lots["city_name"].astype(str).str.strip()
    lots["parking_id"] = [stable_id(c, g.wkb) for c, g in zip(lots.source_city, lots.geometry)]
    before_dedup = len(lots)
    lots = lots.drop_duplicates(subset="parking_id").copy()
    removed_duplicates = before_dedup - len(lots)
    lots["area_m2"] = lots.geometry.area
    lots["perimeter_m"] = lots.geometry.length
    lots["compactness"] = (4 * 3.141592653589793 * lots.area_m2 / lots.perimeter_m.pow(2)).where(lots.perimeter_m > 0)
    lots["geometry_quality_repaired"] = repair_flags.reindex(lots.index).fillna(False).astype(bool)
    OUT.mkdir(parents=True, exist_ok=True)
    parquet = OUT / "parking_lots.parquet"
    lots.to_parquet(parquet, index=False, compression="zstd")
    duckdb_path = OUT / "thermal_atlas.duckdb"
    with duckdb.connect(str(duckdb_path)) as connection:
        connection.execute("CREATE OR REPLACE TABLE parking_lots AS SELECT * FROM read_parquet(?)", [str(parquet)])
        connection.execute("CREATE INDEX IF NOT EXISTS parking_city_idx ON parking_lots(source_city)")
    cities = []
    for city, part in lots.groupby("source_city", sort=True):
        bounds = part.to_crs(4326).total_bounds.tolist()
        cities.append({"name": city, "lot_count": len(part), "mapped_area_km2": round(float(part.area_m2.sum()) / 1e6, 3), "bbox_wgs84": bounds})
    manifest = {
        "dataset": "UTEL-UIUC/Parking-Lot-15cities",
        "source_url": URL,
        "license": "Apache-2.0",
        "retrieved_at": datetime.now(UTC).isoformat(),
        "source_file": source.name,
        "source_crs": source_crs,
        "analysis_crs": lots.crs.to_string(),
        "source_geometry_note": "The published archive contains the all_simp simplified geometry set; no unsimplified counterpart was included.",
        "feature_count": len(lots),
        "source_feature_count": source_feature_count,
        "features_removed_empty": removed_empty,
        "features_removed_non_polygon_after_repair": removed_non_polygon,
        "duplicate_features_removed": removed_duplicates,
        "invalid_geometries_repaired": invalid_count,
        "cities": cities,
        "output": str(parquet.relative_to(ROOT)),
        "duckdb_database": str(duckdb_path.relative_to(ROOT)),
        "sha256": hashlib.sha256(parquet.read_bytes()).hexdigest(),
    }
    (OUT / "parking_manifest.json").write_text(json.dumps(manifest, indent=2) + "\n")
    print(json.dumps({"output": str(parquet), "features": len(lots), "cities": len(cities)}, indent=2))


if __name__ == "__main__":
    main()
