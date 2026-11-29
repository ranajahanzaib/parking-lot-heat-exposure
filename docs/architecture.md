# Architecture

```mermaid
flowchart LR
  HF[UTEL–UIUC Shapefile] --> ING[Parking normalization pipeline]
  ING --> GP[GeoParquet + provenance manifest]
  STAC[Planetary Computer STAC] --> DISC[Landsat discovery + QA masking]
  STAC --> S2[Sentinel-2 scene + reflectance correction + SCL masking]
  GP --> API[FastAPI read-only spatial API]
  API --> UI[Next.js + MapLibre Thermal Atlas]
  DISC --> COG[QA-masked ST_B10 COG + manifest]
  COG --> API
  S2 --> OPT[True-color and NDVI COGs + manifest]
  OPT --> API
  USFS[USFS NLCD Tree Canopy Cover] --> TCC[Canopy COG + polygon summaries]
  TCC --> API
```

GeoParquet is the normalized local geometry store. FastAPI serves bounded GeoJSON features, centroid-grid summaries, city-specific thermal, canopy, and optical manifests, and colorized previews from local COGs without rerunning scene analytics during interactive requests. MapLibre provides map interaction; the application also renders vector geometries and raster overlays in SVG. No third-party map tiles or map API key are required. The API can discover Landsat scenes from the public STAC catalog. Processed satellite products currently cover Phoenix only.
