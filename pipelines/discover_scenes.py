"""Discover real Landsat Collection 2 Level-2 scenes intersecting a source city."""
from __future__ import annotations

import argparse
import json
from pathlib import Path

from pystac_client import Client

ROOT = Path(__file__).resolve().parents[1]
CATALOG = "https://planetarycomputer.microsoft.com/api/stac/v1"


def discover(city: str, start: str, end: str, limit: int) -> dict:
    manifest = json.loads((ROOT / "data/processed/parking_manifest.json").read_text())
    record = next((item for item in manifest["cities"] if item["name"].casefold() == city.casefold()), None)
    if not record:
        raise ValueError(f"Unknown city {city!r}. Available: {', '.join(c['name'] for c in manifest['cities'])}")
    search = Client.open(CATALOG).search(collections=["landsat-c2-l2"], bbox=record["bbox_wgs84"], datetime=f"{start}/{end}", limit=min(limit, 100), max_items=limit)
    items = []
    for item in search.items():
        items.append({"id": item.id, "datetime": item.datetime.isoformat() if item.datetime else None, "platform": item.properties.get("platform"), "cloud_cover": item.properties.get("eo:cloud_cover"), "assets": {key: {"href": asset.href, "type": asset.media_type, "roles": asset.roles} for key, asset in item.assets.items()}})
    return {"city": city, "collection": "landsat-c2-l2", "search_bbox_wgs84": record["bbox_wgs84"], "date_range": [start, end], "count": len(items), "items": items}


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--city", default="Phoenix")
    parser.add_argument("--start", default="2020-01-01")
    parser.add_argument("--end", default="2026-12-31")
    parser.add_argument("--limit", type=int, default=100)
    parser.add_argument("--output", default="data/interim/landsat_scenes.json")
    args = parser.parse_args()
    result = discover(args.city, args.start, args.end, args.limit)
    target = ROOT / args.output
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(json.dumps(result, indent=2) + "\n")
    print(f"Discovered {result['count']} Landsat scenes for {args.city}; wrote {target}")


if __name__ == "__main__":
    main()
