# Scientific methodology and current data status

## Parking geometry

The application ingests the UTEL–UIUC `Parking-Lot-15cities` public archive. The archive is one Shapefile (`all_simp/all_cities_parking.shp`) in EPSG:5070 and has `city_name` as its observed attribute. The published archive contains simplified geometries; it does not include an unsimplified geometry layer. These are model-derived mapped off-street surface parking areas, not field-verified pavement, occupancy, or current-use observations.

`make ingest` validates/repaints geometry as needed, drops empty and non-polygon geometries, de-duplicates equal city/geometry pairs, calculates area, perimeter, compactness and a content-derived stable feature ID, then writes GeoParquet and a provenance manifest. The map's density view counts polygon centroids within 1 km grid cells and reports counts per km². It is not an estimate of impervious fraction.

## Thermal observations

Scene discovery queries the Microsoft Planetary Computer STAC API for Landsat Collection 2 Level-2 (`landsat-c2-l2`) items intersecting the discovered city bounds. Asset roles and raster metadata are inspected to locate the temperature, QA_PIXEL, QA_RADSAT, and optional cloud-distance assets. The processor signs public Planetary Computer asset links, crops to the city-extent/scene overlap, and writes a local COG. Scene `LC09_L2SP_037037_20261004_02_T1` has been processed for Phoenix.

For raw, unscaled ST_B10 digital numbers, Collection 2 surface temperature is converted using STAC-provided scale and offset (observed: `DN × 0.00341802 + 149.0` kelvin), then subtract 273.15 for Celsius. Embedded scales are checked against STAC metadata to avoid applying the transform twice. The processor excludes fill, dilated cloud, cirrus, cloud, cloud shadow, and snow QA_PIXEL bits; all nonzero QA_RADSAT; and pixels within 1 km of clouds when ST_CDIST is available. The processed scene has no ST_QA asset in its STAC asset list, so uncertainty cannot yet be propagated.

## Interpretation limits

Landsat thermal pixels are coarser than many parking polygons. `make lot-metrics CITY=Phoenix SCENE=LC09_L2SP_037037_20261004_02_T1` computes coverage-fraction weighted zonal means, medians, standard deviations, and valid pixel equivalents. Of the 15,381 mapped Phoenix polygons intersecting the processed raster, 2,093 meet the current support rule: area at least 9 nominal 30 m pixels, at least 5 valid pixel equivalents, and at least 70% valid coverage. The other 13,288 remain available for geometry inspection, but their temperature estimate is withheld. These operational thresholds do not remove mixed-pixel effects or establish ground truth. Resampling does not create finer thermal information. Phoenix also has a separate 2025 Forest Service NLCD TCC v2025.6 product at 30 m, summarized by fractional pixel overlap. Its vintage differs from the October 2026 Landsat observation, and canopy-cover percentage does not measure shade at overpass. Local contrasts require comparable nearby reference land cover, matched acquisition times, quality screening, and uncertainty intervals. Demographic joins describe aggregate geographies and must not be interpreted as individual exposure.

## Optical observations

One Phoenix Sentinel-2C Level-2A scene (`S2C_MSIL2A_20260710T180911_R084_T12SUC_20260710T231209`) is processed to 10 m true-color and NDVI COGs. The processor reads BOA quantification and per-band additive offsets from the product's SAFE metadata before converting digital numbers to reflectance. It retains Scene Classification Layer (SCL) classes 4 (vegetation), 5 (non-vegetated), and 6 (water); cloud, shadow, defective, and other classes remain transparent. Clear pixels cover 74.9% of the rectangular processing extent, so neither layer has complete spatial coverage. NDVI is a spectral vegetation index; it is not tree-canopy cover, shade, or a temperature measurement. This single date does not support seasonal vegetation conclusions.

## Implementation status

The current release includes real parking geometry for 15 cities, one quality-masked Phoenix ST_B10 COG and support-screened lot-level zonal statistics, Phoenix 2025 TCC raster and parking summaries, and one Phoenix Sentinel-2C scene processed to masked true-color and NDVI COGs. It does not yet contain land-cover zonal summaries, census joins, matched local thermal contrasts, multi-date seasonal analysis, or uncertainty intervals. The temperature overlay displays the coarse scene raster; eligible per-lot means appear only in the feature inspector with pixel support. Canopy is exposed as an independently dated layer. Further satellite products are not processed for the other cities.
