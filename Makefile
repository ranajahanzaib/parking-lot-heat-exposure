PYTHON ?= .venv/bin/python
UV_CACHE_DIR ?= /tmp/uv-cache
API_PORT ?= 8000
WEB_PORT ?= 3000
NEXT_PUBLIC_API_URL ?= http://localhost:$(API_PORT)
export UV_CACHE_DIR
export npm_config_manage_package_manager_versions=false

.PHONY: setup doctor ingest api web dev scenes process-temperature lot-metrics process-canopy process-vegetation test lint build
setup:
	uv sync
	cd apps/web && pnpm install

doctor:
	$(PYTHON) -c 'import geopandas, rasterio, duckdb, fastapi; print("Python geospatial stack ready")'
	cd apps/web && pnpm exec next --version

ingest:
	$(PYTHON) pipelines/ingest_parking.py

api:
	$(PYTHON) -m uvicorn apps.api.thermal_atlas.main:app --host 127.0.0.1 --port $(API_PORT) --reload

web:
	cd apps/web && NEXT_PUBLIC_API_URL=$(NEXT_PUBLIC_API_URL) ./node_modules/.bin/next dev --webpack --hostname 127.0.0.1 --port $(WEB_PORT)

dev:
	@trap 'kill 0' EXIT; $(PYTHON) -m uvicorn apps.api.thermal_atlas.main:app --host 127.0.0.1 --port $(API_PORT) & cd apps/web && NEXT_PUBLIC_API_URL=$(NEXT_PUBLIC_API_URL) ./node_modules/.bin/next dev --webpack --hostname 127.0.0.1 --port $(WEB_PORT)

scenes:
	$(PYTHON) pipelines/discover_scenes.py --city "$${CITY:-Phoenix}"

process-temperature:
	$(PYTHON) pipelines/process_temperature.py --city "$${CITY:-Phoenix}" --scene "$(SCENE)"

lot-metrics:
	$(PYTHON) pipelines/calculate_lot_metrics.py --city "$${CITY:-Phoenix}" --scene "$(SCENE)"

process-canopy:
	$(PYTHON) pipelines/process_canopy.py --city "$${CITY:-Phoenix}" --year "$${YEAR:-2025}"

process-vegetation:
	$(PYTHON) pipelines/process_vegetation.py --city "$${CITY:-Phoenix}" $(if $(SCENE),--scene "$(SCENE)",)

test:
	$(PYTHON) -m pytest

lint:
	$(PYTHON) -m ruff check pipelines apps/api packages tests
	cd apps/web && ./node_modules/.bin/eslint

build:
	cd apps/web && NEXT_PUBLIC_API_URL=$(NEXT_PUBLIC_API_URL) ./node_modules/.bin/next build --webpack
