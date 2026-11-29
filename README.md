# Thermal Atlas

A reproducible geospatial research workspace analyzing the relationship between mapped off-street surface parking, urban tree canopy, and satellite-derived land surface temperature (LST).

![Thermal Atlas Research Workspace](docs/screenshots/overview.png)

Thermal Atlas combines model-derived polygon geometries for 143,687 surface parking lots across 15 major U.S. metropolitan areas with multi-sensor Earth observation rasters (USGS/NASA Landsat 9 Collection 2 Level-2 thermal infrared, ESA Sentinel-2 Level-2A multispectral, and USDA Forest Service NLCD Tree Canopy Cover). It provides an interactive spatial web atlas, an analytical FastAPI service, and reproducible scientific processing pipelines with physical pixel-support screening.

---

## Visual Tour & Key Capabilities

### 1. Spatial Research Workspace & Lot-Level Thermal Inspection

The workspace renders vector parking footprints, provides interactive city switching, displays live catalog discovery, and computes coverage-weighted lot-level zonal statistics. When a parking footprint meets physical sensor support criteria (minimum 9 pixels footprint area, at least 5 valid clear thermal pixels, and ≥70% clear-sky coverage), the inspector exposes calibrated surface temperatures alongside polygon area, compactness, and tree canopy metrics.

![Overview and Inspector](docs/screenshots/overview.png)

### 2. Landsat 9 Land Surface Temperature (ST_B10) & QA Screening

Integrates 30-meter Landsat 9 thermal infrared observations calibrated to degrees Celsius. Quality screening decodes `QA_PIXEL` flags to eliminate cloud cover, cloud shadow, cirrus, and dilated clouds, applies `QA_RADSAT` saturation filters, and enforces a 1 km cloud-distance buffer.

![Landsat Thermal Surface Temperature](docs/screenshots/thermal-exposure.png)

### 3. Urban Surface Parking Density Grid

Aggregates lot centroid counts into 1 km² projected grid cells to highlight heat-trapping pavement concentrations and identify commercial corridors where urban heat island mitigation is most urgent.

![Centroid Count Lot Density Grid](docs/screenshots/lot-density.png)

### 4. USDA Forest Service Tree Canopy Cover (TCC)

Visualizes high-resolution 30-meter tree canopy percentages from the USDA Forest Service National Land Cover Database (NLCD) to evaluate the spatial relationship between urban tree canopy deficits and large parking lots.

![Tree Canopy Cover](docs/screenshots/tree-canopy.png)

### 5. Sentinel-2 10-Meter True-Color Optical Imagery

Displays calibrated 10-meter Sentinel-2 Level-2A surface reflectance (RGB) with BOA offset correction and Scene Classification Layer (SCL) cloud filtering, providing Earth observation context across the metropolitan area.

![Sentinel-2 True Color Imagery](docs/screenshots/satellite-truecolor.png)

### 6. Sentinel-2 Multispectral & NDVI Vegetation Index

Derives Normalized Difference Vegetation Index (NDVI) from Sentinel-2 Band 8 (NIR) and Band 4 (Red) to contrast irrigated urban landscaping and tree cover against arid desert and impervious asphalt surfaces.

![Sentinel-2 NDVI Vegetation Index](docs/screenshots/vegetation-ndvi.png)

### 7. Multi-City Footprint Exploration

Covers 15 U.S. cities normalized to EPSG:5070 and projected to EPSG:4326. Explore diverse urban fabrics including Chicago (14,575 lots; 27.4 km²), Los Angeles (22,858 lots; 76.6 km²), Phoenix (15,381 lots; 76.6 km²), and Seattle (6,167 lots; 10.3 km²).

![Chicago Mapped Surface Parking](docs/screenshots/multicity-chicago.png)

---

## Data Products & Scientific Methodology

| Layer / Product               | Source & Sensor                                                                                  | Resolution       | Geographic Coverage                           | Processing & Physical Criteria                                                                                                                 |
| :---------------------------- | :----------------------------------------------------------------------------------------------- | :--------------- | :-------------------------------------------- | :--------------------------------------------------------------------------------------------------------------------------------------------- |
| **Surface Parking Polygons**  | UTEL–UIUC [Parking-Lot-15cities](https://huggingface.co/datasets/UTEL-UIUC/Parking-Lot-15cities) | Vector polygons  | 15 U.S. metropolitan areas                    | 143,687 simplified polygons normalized to EPSG:5070; metrics include planar area, perimeter, and Polsby-Popper compactness.                    |
| **Surface Temperature (LST)** | Landsat 9 OLI-2/TIRS-2 Collection 2 L2                                                           | 30 m             | Phoenix extent (Scene `LC09_037037_20261004`) | Digital numbers converted via scale/offset to °C. QA-masked against cloud, shadow, saturation, and 1 km cloud proximity.                       |
| **Zonal Lot Metrics**         | Landsat 9 + Vector Polygons                                                                      | Vector attribute | Phoenix (15,381 intersecting lots)            | Coverage-fraction weighted zonal stats via `exactextract`. Strict support gate: Area ≥ 9 px (~8,100 m²), valid px ≥ 5.0, valid fraction ≥ 70%. |
| **Tree Canopy Cover (TCC)**   | USDA Forest Service NLCD v2025.6                                                                 | 30 m             | Phoenix extent                                | Modeled percent canopy cover (0–100%). Fractional-coverage zonal summaries per lot.                                                            |
| **True-Color & NDVI**         | Sentinel-2C MSI Level-2A                                                                         | 10 m             | Phoenix extent                                | SAFE XML BOA reflectance offset correction. SCL masking retains classes 4 (vegetation), 5 (bare soil), and 6 (water).                          |

> **Scientific Interpretation Notice:** Mapped parking polygons represent model-detected off-street surface parking, not verified asphalt material, active usage, or vehicle occupancy. Thermal and canopy layers are single-scene observations, not seasonal averages or causal estimates. See [scientific methodology](docs/scientific-methodology.md) and [data sources](docs/data-sources.md) for full citations and equations.

---

## Architecture Overview

```
                      ┌────────────────────────────────────────┐
                      │      UTEL-UIUC 15-City Dataset         │
                      │    (143,687 surface parking lots)      │
                      └──────────────────┬─────────────────────┘
                                         │  pipelines/ingest_parking.py
                                         ▼
                      ┌────────────────────────────────────────┐
                      │    Normalized GeoParquet & DuckDB      │
                      │       data/processed/parking_lots      │
                      └────────────┬──────────────┬────────────┘
                                   │              │
        pipelines/discover_scenes  │              │  pipelines/calculate_lot_metrics.py
        pystac-client / STAC       ▼              ▼  exactextract (coverage-weighted)
┌──────────────────────────────────────┐     ┌──────────────────────────────────────┐
│  Planetary Computer STAC Catalog     │     │     Lot-Level Analytical Metrics     │
│  - Landsat 9 Collection 2 Level-2    │     │  - Support-screened mean °C & stdev  │
│  - Sentinel-2 Level-2A (BOA/SCL)     │     │  - NLCD tree canopy percent & valid  │
│  - USDA Forest Service NLCD Canopy   │     │  - Eligibility reason audit log      │
└──────────────────┬───────────────────┘     └──────────────────┬───────────────────┘
                   │                                            │
                   │ pipelines/process_temperature.py           │
                   │ pipelines/process_canopy.py                │
                   │ pipelines/process_vegetation.py            │
                   ▼                                            ▼
┌───────────────────────────────────────────────────────────────────────────────────┐
│                           FastAPI Analytical Service                              │
│  - Spatial index bbox query & feature streaming (/api/parking/{city})             │
│  - Centroid count density grid aggregation (/api/density/{city})                  │
│  - STAC scene discovery with asset role inspection (/api/scenes/{city})           │
│  - Dynamic colormapped GeoTIFF raster preview endpoints                           │
└─────────────────────────────────────────┬─────────────────────────────────────────┘
                                          │ HTTP / JSON / PNG previews
                                          ▼
┌───────────────────────────────────────────────────────────────────────────────────┐
│                      Next.js 16 Spatial Web Application                           │
│  - Hybrid rendering: MapLibre GL engine with high-precision SVG geometry overlay │
│  - Multi-city selector, interactive layer stack, and real-time lot inspector      │
│  - Responsive scientific workspace styled with Tailwind CSS                       │
└───────────────────────────────────────────────────────────────────────────────────┘
```

---

## Quickstart & Local Installation

### Prerequisites

- **Python:** 3.11 or newer with [`uv`](https://docs.astral.sh/uv/) installed
- **Node.js:** 22 or newer with [`pnpm`](https://pnpm.io/) 10 or newer

### 1. Clone & Configure Environment

```bash
git clone https://github.com/ranajahanzaib/parking-lot-heat-exposure.git
cd parking-lot-heat-exposure

cp .env.example .env
```

The default `.env` points the frontend to the local API:

```env
NEXT_PUBLIC_API_URL=http://localhost:8000
```

### 2. Install Dependencies

```bash
# Python geospatial stack (DuckDB, GeoPandas, Rasterio, FastAPI, exactextract)
uv sync

# Frontend dependencies (Next.js 16, MapLibre GL, Tailwind CSS, Playwright)
cd apps/web && pnpm install && cd ../..
```

### 3. Verify Local Environment

```bash
make doctor
```

Output:

```text
Python geospatial stack ready
Next.js v16.4.6
```

### 4. Ingest Parking Data

On first run, download and normalize the 15-city parking dataset:

```bash
make ingest
```

This acquires the source archive, validates geometries, reprojects to EPSG:5070 for planar measurements (area, perimeter, compactness), extracts city extents, and outputs `data/processed/parking_lots.parquet` and `data/processed/parking_manifest.json`.

### 5. Launch Development Services

```bash
# Start both API and Web servers concurrently
make dev
```

Or run each service individually:

```bash
# Terminal 1: FastAPI service on port 8000 (or set API_PORT=8050)
make api

# Terminal 2: Next.js web application on port 3000 (or set WEB_PORT=3050)
make web
```

- **Spatial Web Application:** [http://localhost:3000](http://localhost:3000)
- **FastAPI Interactive Docs (Swagger):** [http://localhost:8000/docs](http://localhost:8000/docs)
- **API Health Check:** [http://localhost:8000/api/health](http://localhost:8000/api/health)

---

## Scientific Data Pipelines & CLI Tools

Thermal Atlas provides standalone CLI scripts for satellite scene discovery, raster acquisition, quality screening, and coverage-weighted lot metric calculation.

![CLI Pipeline Demonstration](docs/screenshots/cli-pipeline.png)

### Discover Landsat Satellite Scenes

Search Microsoft Planetary Computer's STAC catalog for quality-filtered Landsat 9 Collection 2 scenes:

```bash
# Discover scenes for Phoenix within a date window
python pipelines/discover_scenes.py --city Phoenix --start 2020-01-01 --end 2026-12-31 --limit 20
```

### Process Thermal Infrared Surface Temperature

Download Landsat 9 `ST_B10`, apply `QA_PIXEL` and `QA_RADSAT` screening, mask out cloud proximity, and build an optimized Cloud-Optimized GeoTIFF (COG):

```bash
python pipelines/process_temperature.py --city Phoenix --scene LC09_L2SP_037037_20261004_02_T1
```

### Compute Coverage-Weighted Lot Metrics

Execute fractional pixel extraction using C++ `exactextract` routines to compute exact per-lot mean temperatures with physical support verification:

```bash
python pipelines/calculate_lot_metrics.py \
  --city Phoenix \
  --scene LC09_L2SP_037037_20261004_02_T1 \
  --minimum-area-pixels 9.0 \
  --minimum-valid-pixels 5.0 \
  --minimum-valid-fraction 0.7
```

### Process Tree Canopy & Sentinel-2 Vegetation

```bash
# Acquire USDA Forest Service NLCD Tree Canopy Cover
python pipelines/process_canopy.py --city Phoenix --year 2025

# Acquire Sentinel-2 Level-2A BOA true-color and NDVI rasters
python pipelines/process_vegetation.py --city Phoenix
```

---

## API Reference

The FastAPI service exposes high-performance spatial endpoints:

| Endpoint                                          | Method | Description                                                         | Parameters                                          |
| :------------------------------------------------ | :----- | :------------------------------------------------------------------ | :-------------------------------------------------- |
| `/api/health`                                     | `GET`  | System health check and manifest observation counts                 | None                                                |
| `/api/cities`                                     | `GET`  | List of 15 ingested study cities with lot counts and bounding boxes | None                                                |
| `/api/parking/{city}`                             | `GET`  | GeoJSON FeatureCollection of parking polygons with zonal metrics    | `limit` (1–10000), `bbox` (`west,south,east,north`) |
| `/api/density/{city}`                             | `GET`  | 1 km² grid GeoJSON with centroid counts and lots/km²                | `cell_m` (250–5000, default 1000)                   |
| `/api/scenes/{city}`                              | `GET`  | Live Planetary Computer STAC search for intersecting scenes         | `start`, `end`, `limit` (1–100)                     |
| `/api/temperature/{city}`                         | `GET`  | Metadata for processed Landsat LST observations                     | None                                                |
| `/api/temperature/{city}/{scene_id}/preview.png`  | `GET`  | Colormapped 8-bit RGBA PNG preview with QA transparency             | None                                                |
| `/api/canopy/{city}`                              | `GET`  | Metadata for processed USDA Forest Service tree canopy rasters      | None                                                |
| `/api/canopy/{city}/{year}/preview.png`           | `GET`  | Colormapped RGBA PNG preview of tree canopy percentages             | None                                                |
| `/api/vegetation/{city}`                          | `GET`  | Metadata for processed Sentinel-2 optical observations              | None                                                |
| `/api/vegetation/{city}/{scene_id}/truecolor.png` | `GET`  | SCL-masked true-color (RGB) surface reflectance preview             | None                                                |
| `/api/vegetation/{city}/{scene_id}/ndvi.png`      | `GET`  | Colormapped RGBA preview of Normalized Difference Vegetation Index  | None                                                |

---

## Verification & Testing

The repository includes a comprehensive automated test suite validating geospatial calculations, QA bit decoding, metadata extraction, and API endpoints.

```bash
# Run full pytest test suite
.venv/bin/pytest -v

# Run code style and lint checks
make lint

# Run Next.js production build verification
make build
```

### Test Coverage Highlights

- **`tests/test_temperature.py`**: Validates Landsat Collection 2 digital number to Celsius conversion, QA bitmask decoders (rejecting cloud, shadow, and dilated cloud bits), and NLCD canopy summary calculations.
- **`tests/test_vegetation.py`**: Validates Sentinel-2 Level-2A SAFE XML metadata parsing, extracting `BOA_QUANTIFICATION_VALUE` and band-specific reflectance add-offsets.
- **`tests/test_api.py`**: Verifies all FastAPI endpoints, bounding box spatial filtering, parameter validation, error responses (404/400/422), and raster PNG preview generation.

---

## Project Structure

```text
parking-lot-heat-exposure/
├── apps/
│   ├── api/
│   │   └── thermal_atlas/
│   │       └── main.py              # FastAPI service with spatial index & raster serving
│   └── web/
│       ├── app/
│       │   ├── globals.css          # Dark-theme research styling & stacking context rules
│       │   ├── layout.tsx           # Root metadata & layout
│       │   ├── page.tsx             # Entry page
│       │   └── ui/
│       │       ├── atlas.tsx        # Atlas layout, study controls, and lot inspector
│       │       └── map-canvas.tsx   # Dual-engine MapLibre GL & projected SVG map
│       ├── next.config.ts           # Next.js 16 configuration
│       └── package.json             # Web dependencies & build scripts
├── data/
│   ├── processed/
│   │   ├── parking_lots.parquet     # 143,687 normalized parking lots across 15 cities
│   │   ├── parking_manifest.json    # City bounding boxes and geometry metrics
│   │   ├── thermal_manifest.json    # Landsat scene observations and raster bounds
│   │   ├── canopy_manifest.json     # Tree canopy observations and raster bounds
│   │   └── lot_metrics/             # Zonal exactextract parquet summaries
│   └── raster/                      # Processed Cloud-Optimized GeoTIFFs (LST, Canopy, NDVI)
├── docs/
│   ├── screenshots/                 # High-resolution showcase screenshots
│   ├── architecture.md              # Technical pipeline and layer design
│   ├── data-sources.md              # Dataset provenance and licensing
│   └── scientific-methodology.md    # Equations, physical criteria, and limitations
├── packages/
│   └── analytics/
│       ├── canopy.py                # NLCD tree canopy masks and summarization
│       └── temperature.py           # Landsat 9 LST transforms and QA bitmask decoders
├── pipelines/
│   ├── calculate_lot_metrics.py     # Coverage-weighted zonal stats (exactextract)
│   ├── discover_scenes.py           # STAC Landsat catalog search
│   ├── ingest_parking.py            # 15-city parking dataset acquisition & normalization
│   ├── process_canopy.py            # USDA Forest Service NLCD acquisition
│   ├── process_temperature.py       # QA-masked Landsat 9 thermal COG generator
│   └── process_vegetation.py        # Sentinel-2 true-color & NDVI COG generator
├── tests/
│   ├── test_api.py                  # Integration tests for FastAPI endpoints
│   ├── test_temperature.py          # Unit tests for temperature and canopy analytics
│   └── test_vegetation.py           # Unit tests for Sentinel-2 metadata parsing
├── Makefile                         # Unified development and build workflow targets
├── pyproject.toml                   # Python dependencies and tool configuration
└── README.md                        # Project documentation and showcase
```

---

## Citations & Attribution

- **Parking Dataset:** Model-derived polygons from the UTEL–UIUC [Parking-Lot-15cities](https://huggingface.co/datasets/UTEL-UIUC/Parking-Lot-15cities) dataset under Apache-2.0. If using these data in research, please cite the associated study: [doi:10.32866/001c.145256](https://doi.org/10.32866/001c.145256).
- **Satellite Rasters:** USGS/NASA Landsat 9 Collection 2 Level-2 courtesy of the U.S. Geological Survey; European Space Agency (ESA) Sentinel-2 MSI data courtesy of Copernicus; USDA Forest Service NLCD Tree Canopy Cover courtesy of the USDA Forest Service. STAC discovery facilitated via Microsoft Planetary Computer.

---

## Contributing & Policies

We welcome contributions, bug reports, and research enhancements. Please review our project policies:

- [Contributing Guidelines](CONTRIBUTING.md)
- [Code of Conduct](CODE_OF_CONDUCT.md)
- [Security Policy](.github/SECURITY.md)
- [Changelog](CHANGELOG.md)

---

## License & Custom Work

[![Hire me](https://img.shields.io/badge/Open%20to%20work-work%40withrana.com-brightgreen)](mailto:work@withrana.com) [![LinkedIn](https://img.shields.io/badge/LinkedIn-workwithrana-0A66C2?style=flat&logo=linkedin&logoColor=white)](https://www.linkedin.com/in/workwithrana)
[![Upwork](https://img.shields.io/badge/Upwork-Hire%20Me-14A800?style=flat&logo=upwork&logoColor=white)](https://www.upwork.com/freelancers/~01bbcf6edb91a8df5f)
[![Contra](https://img.shields.io/badge/Contra-Hire%20Me-000000?style=flat)](https://contra.com/ranajahanzaib/)

**License:** MIT, see [LICENSE](LICENSE). Free for personal, academic, and commercial use.

**Author:** Rana Jahanzaib

**Need custom geospatial systems, satellite pipelines, or interactive spatial visualization built for your stack?**\
Email: [work@withrana.com](mailto:work@withrana.com)
