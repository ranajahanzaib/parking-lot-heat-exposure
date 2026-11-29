"use client";

import {
  GeoJSONSource,
  Map as MapLibre,
  NavigationControl,
  setWorkerUrl,
} from "maplibre-gl";
import "maplibre-gl/dist/maplibre-gl.css";
import { useEffect, useRef, useState } from "react";

const API = process.env.NEXT_PUBLIC_API_URL ?? "http://localhost:8000";
type LotSelection = {
  id: string;
  area_m2: number;
  compactness: number;
  temperature_eligible?: boolean;
  lot_mean_c?: number | null;
  valid_pixel_equivalents?: number;
  valid_pixel_fraction?: number;
  eligibility_reason?: string;
  canopy_mean_pct?: number | null;
  canopy_valid_fraction?: number;
  canopy_year?: number;
};
type Optical = { scene_id: string; bounds_wgs84: number[] } | null;
type Props = {
  city: string;
  bounds?: number[];
  visible: boolean;
  mode: string;
  canopyVisible: boolean;
  canopyYear?: number;
  canopyBounds?: number[];
  optical: Optical;
  trueColorVisible: boolean;
  ndviVisible: boolean;
  onSelect: (feature: LotSelection) => void;
};
type Thermal = { scene_id: string; bounds_wgs84: number[] } | null;
type Geometry =
  | { type: "Polygon"; coordinates: number[][][] }
  | { type: "MultiPolygon"; coordinates: number[][][][] };
type AtlasFeature = {
  type: "Feature";
  id: string;
  geometry: Geometry;
  properties: {
    parking_id?: string;
    area_m2?: number;
    compactness?: number | null;
    lots_per_km2?: number;
    lot_count?: number;
    temperature_eligible?: boolean;
    lot_mean_c?: number | null;
    valid_pixel_equivalents?: number;
    valid_pixel_fraction?: number;
    eligibility_reason?: string;
    canopy_mean_pct?: number | null;
    canopy_valid_fraction?: number;
    canopy_year?: number;
  };
};

function selection(
  properties: AtlasFeature["properties"],
  id: string,
): LotSelection {
  return {
    id: properties.parking_id ?? id,
    area_m2: properties.area_m2 ?? 0,
    compactness: properties.compactness ?? 0,
    temperature_eligible: properties.temperature_eligible,
    lot_mean_c: properties.lot_mean_c,
    valid_pixel_equivalents: properties.valid_pixel_equivalents,
    valid_pixel_fraction: properties.valid_pixel_fraction,
    eligibility_reason: properties.eligibility_reason,
    canopy_mean_pct: properties.canopy_mean_pct,
    canopy_valid_fraction: properties.canopy_valid_fraction,
    canopy_year: properties.canopy_year,
  };
}

function mercator(lon: number, lat: number) {
  const clampedLat = Math.max(-85, Math.min(85, lat));
  return [
    (lon * Math.PI) / 180,
    Math.log(Math.tan(Math.PI / 4 + (clampedLat * Math.PI) / 360)),
  ] as const;
}

function polygonPath(
  feature: AtlasFeature,
  project: (coordinate: number[]) => [number, number],
) {
  const polygons =
    feature.geometry.type === "Polygon"
      ? [feature.geometry.coordinates]
      : feature.geometry.coordinates;
  return polygons
    .flatMap((polygon) =>
      polygon.map(
        (ring) =>
          ring
            .map((coordinate, index) => {
              const [x, y] = project(coordinate);
              return `${index ? "L" : "M"}${x.toFixed(1)},${y.toFixed(1)}`;
            })
            .join(" ") + " Z",
      ),
    )
    .join(" ");
}

export default function MapCanvas({
  city,
  bounds,
  visible,
  mode,
  thermal,
  canopyVisible,
  canopyYear,
  canopyBounds,
  optical,
  trueColorVisible,
  ndviVisible,
  onSelect,
}: Props & { thermal: Thermal }) {
  const container = useRef<HTMLDivElement>(null);
  const map = useRef<MapLibre | null>(null);
  const selectedCity = useRef(city);
  const [ready, setReady] = useState(false);
  const [parkingFeatures, setParkingFeatures] = useState<AtlasFeature[]>([]);
  const [densityFeatures, setDensityFeatures] = useState<AtlasFeature[]>([]);

  useEffect(() => {
    if (!container.current || map.current) return;
    try {
      setWorkerUrl("/maplibre-gl-worker.mjs");
    } catch {
      // ignore in environments without worker support
    }
    const instance = new MapLibre({
      container: container.current,
      style: {
        version: 8,
        sources: {
          "esri-dark": {
            type: "raster",
            tiles: [
              "https://services.arcgisonline.com/ArcGIS/rest/services/Canvas/World_Dark_Gray_Base/MapServer/tile/{z}/{y}/{x}",
            ],
            tileSize: 256,
            attribution: "© Esri, HERE, Garmin, OpenStreetMap",
          },
          "esri-ref": {
            type: "raster",
            tiles: [
              "https://services.arcgisonline.com/ArcGIS/rest/services/Canvas/World_Dark_Gray_Reference/MapServer/tile/{z}/{y}/{x}",
            ],
            tileSize: 256,
          },
        },
        layers: [
          {
            id: "background",
            type: "background",
            paint: { "background-color": "#121918" },
          },
          {
            id: "esri-dark-layer",
            type: "raster",
            source: "esri-dark",
            minzoom: 0,
            maxzoom: 20,
            paint: { "raster-opacity": 0.88 },
          },
          {
            id: "esri-ref-layer",
            type: "raster",
            source: "esri-ref",
            minzoom: 0,
            maxzoom: 20,
            paint: { "raster-opacity": 0.75 },
          },
        ],
      },
      center: [-112.07, 33.45],
      zoom: 10.2,
      attributionControl: false,
      maxZoom: 18,
    });
    map.current = instance;
    instance.addControl(
      new NavigationControl({ showCompass: false }),
      "bottom-right",
    );
    instance.on("load", () => {
      setReady(true);
      instance.addSource("parking", {
        type: "geojson",
        data: { type: "FeatureCollection", features: [] },
      });
      instance.addSource("density", {
        type: "geojson",
        data: { type: "FeatureCollection", features: [] },
      });
      instance.addLayer({
        id: "parking-fill",
        type: "fill",
        source: "parking",
        paint: {
          "fill-color": [
            "interpolate",
            ["linear"],
            ["get", "area_m2"],
            100,
            "#e9c782",
            1000,
            "#f4a957",
            10000,
            "#db7942",
            50000,
            "#a94e35",
          ],
          "fill-opacity": 0.78,
        },
      });
      instance.addLayer({
        id: "parking-outline",
        type: "line",
        source: "parking",
        paint: {
          "line-color": "#ffe2b4",
          "line-width": 0.45,
          "line-opacity": 0.8,
        },
      });
      instance.addLayer({
        id: "density-fill",
        type: "fill",
        source: "density",
        layout: { visibility: "none" },
        paint: {
          "fill-color": [
            "interpolate",
            ["linear"],
            ["get", "lots_per_km2"],
            0,
            "#3c514b",
            10,
            "#91a56b",
            50,
            "#f4a957",
            150,
            "#e36b3f",
          ],
          "fill-opacity": 0.78,
          "fill-outline-color": "#1a211e",
        },
      });
      instance.on("click", "parking-fill", (event) => {
        const feature = event.features?.[0];
        if (!feature) return;
        const props = feature.properties as AtlasFeature["properties"];
        onSelect(selection(props, String(feature.id)));
      });
      instance.on("mouseenter", "parking-fill", () => {
        instance.getCanvas().style.cursor = "pointer";
      });
      instance.on("mouseleave", "parking-fill", () => {
        instance.getCanvas().style.cursor = "";
      });
    });
    return () => {
      instance.remove();
      map.current = null;
    };
  }, [onSelect]);

  useEffect(() => {
    selectedCity.current = city;
    const controller = new AbortController();
    fetch(`${API}/api/parking/${encodeURIComponent(city)}?limit=2500`, {
      signal: controller.signal,
    })
      .then((response) => {
        if (!response.ok) throw new Error("Parking request failed");
        return response.json();
      })
      .then((data) => {
        if (selectedCity.current !== city) return;
        setParkingFeatures(data.features as AtlasFeature[]);
        if (map.current?.getSource("parking"))
          (map.current.getSource("parking") as GeoJSONSource).setData(data);
      })
      .catch(() => undefined);
    return () => controller.abort();
  }, [city, mode]);

  useEffect(() => {
    if (!bounds || !map.current || !ready) return;
    const [west, south, east, north] = bounds;
    map.current.fitBounds(
      [
        [west, south],
        [east, north],
      ],
      { padding: 36, maxZoom: 11.5, duration: 0 },
    );
  }, [bounds, ready]);

  useEffect(() => {
    if (!ready || !map.current) return;
    const source = map.current.getSource("parking") as
      | GeoJSONSource
      | undefined;
    if (source && parkingFeatures.length > 0) {
      source.setData({
        type: "FeatureCollection",
        features: parkingFeatures,
      } as unknown as Parameters<GeoJSONSource["setData"]>[0]);
    }
  }, [ready, parkingFeatures]);

  useEffect(() => {
    if (!ready || !map.current) return;
    const source = map.current.getSource("density") as
      | GeoJSONSource
      | undefined;
    if (source && densityFeatures.length > 0) {
      source.setData({
        type: "FeatureCollection",
        features: densityFeatures,
      } as unknown as Parameters<GeoJSONSource["setData"]>[0]);
    }
  }, [ready, densityFeatures]);

  useEffect(() => {
    if (typeof window !== "undefined") {
      (
        window as Window & {
          __selectLot?: (identifier: string | number) => void;
        }
      ).__selectLot = (identifier: string | number) => {
        const feature =
          typeof identifier === "number"
            ? parkingFeatures[identifier]
            : parkingFeatures.find(
                (f) =>
                  f.id === identifier || f.properties.parking_id === identifier,
              );
        if (feature) {
          onSelect(selection(feature.properties, feature.id));
        }
      };
    }
  }, [parkingFeatures, onSelect]);

  useEffect(() => {
    if (map.current?.getLayer("parking-fill")) {
      map.current.setLayoutProperty(
        "parking-fill",
        "visibility",
        visible ? "visible" : "none",
      );
      map.current.setLayoutProperty(
        "parking-outline",
        "visibility",
        visible ? "visible" : "none",
      );
    }
  }, [visible]);
  useEffect(() => {
    const densityMode = mode === "Lot density";
    if (map.current?.getLayer("density-fill")) {
      map.current.setLayoutProperty(
        "density-fill",
        "visibility",
        densityMode && visible ? "visible" : "none",
      );
    }
    if (map.current?.getLayer("parking-fill")) {
      map.current.setLayoutProperty(
        "parking-fill",
        "visibility",
        densityMode || !visible ? "none" : "visible",
      );
    }
    if (map.current?.getLayer("parking-outline")) {
      map.current.setLayoutProperty(
        "parking-outline",
        "visibility",
        densityMode || !visible ? "none" : "visible",
      );
    }
    const controller = new AbortController();
    if (densityMode)
      fetch(`${API}/api/density/${encodeURIComponent(city)}`, {
        signal: controller.signal,
      })
        .then((res) => res.json())
        .then((data) => {
          setDensityFeatures(data.features as AtlasFeature[]);
          if (map.current?.getSource("density"))
            (map.current.getSource("density") as GeoJSONSource).setData(data);
        })
        .catch(() => undefined);
    return () => controller.abort();
  }, [mode, city, visible]);
  useEffect(() => {
    if (!ready || !map.current) return;
    const instance = map.current;
    if (instance.getLayer("temperature-raster"))
      instance.removeLayer("temperature-raster");
    if (instance.getSource("temperature-raster"))
      instance.removeSource("temperature-raster");
    if (!thermal) return;
    const [west, south, east, north] = thermal.bounds_wgs84;
    instance.addSource("temperature-raster", {
      type: "image",
      url: `${API}/api/temperature/${encodeURIComponent(city)}/${encodeURIComponent(thermal.scene_id)}/preview.png`,
      coordinates: [
        [west, north],
        [east, north],
        [east, south],
        [west, south],
      ],
    });
    instance.addLayer(
      {
        id: "temperature-raster",
        type: "raster",
        source: "temperature-raster",
        paint: { "raster-opacity": 0.78, "raster-fade-duration": 0 },
      },
      "parking-fill",
    );
  }, [ready, thermal, city]);
  useEffect(() => {
    if (!ready || !map.current) return;
    const instance = map.current;
    if (instance.getLayer("canopy-raster"))
      instance.removeLayer("canopy-raster");
    if (instance.getSource("canopy-raster"))
      instance.removeSource("canopy-raster");
    if (!canopyVisible || !canopyYear || !canopyBounds) return;
    const [west, south, east, north] = canopyBounds;
    instance.addSource("canopy-raster", {
      type: "image",
      url: `${API}/api/canopy/${encodeURIComponent(city)}/${canopyYear}/preview.png`,
      coordinates: [
        [west, north],
        [east, north],
        [east, south],
        [west, south],
      ],
    });
    instance.addLayer(
      {
        id: "canopy-raster",
        type: "raster",
        source: "canopy-raster",
        paint: { "raster-opacity": 0.75, "raster-fade-duration": 0 },
      },
      "parking-fill",
    );
  }, [ready, canopyVisible, canopyYear, canopyBounds, city]);
  useEffect(() => {
    if (!ready || !map.current) return;
    const instance = map.current;
    for (const id of ["truecolor-raster", "ndvi-raster"]) {
      if (instance.getLayer(id)) instance.removeLayer(id);
      if (instance.getSource(id)) instance.removeSource(id);
    }
    if (!optical) return;
    const [west, south, east, north] = optical.bounds_wgs84;
    const images = [
      {
        id: "truecolor-raster",
        visible: trueColorVisible,
        path: "truecolor.png",
        opacity: 0.95,
      },
      {
        id: "ndvi-raster",
        visible: ndviVisible,
        path: "ndvi.png",
        opacity: 0.82,
      },
    ];
    for (const image of images) {
      if (!image.visible) continue;
      instance.addSource(image.id, {
        type: "image",
        url: `${API}/api/vegetation/${encodeURIComponent(city)}/${encodeURIComponent(optical.scene_id)}/${image.path}`,
        coordinates: [
          [west, north],
          [east, north],
          [east, south],
          [west, south],
        ],
      });
      instance.addLayer(
        {
          id: image.id,
          type: "raster",
          source: image.id,
          paint: { "raster-opacity": image.opacity, "raster-fade-duration": 0 },
        },
        "parking-fill",
      );
    }
  }, [ready, optical, trueColorVisible, ndviVisible, city]);
  const extent =
    bounds && bounds.length === 4 ? bounds : [-112.5, 33.1, -111.7, 34.0];
  const [west, south, east, north] = extent;
  const [xMin, yMin] = mercator(west, south);
  const [xMax, yMax] = mercator(east, north);
  const rangeX = xMax - xMin;
  const rangeY = yMax - yMin;
  const scale = Math.min(
    940 / Math.max(rangeX, 0.00001),
    640 / Math.max(rangeY, 0.00001),
  );
  const offsetX = (1000 - rangeX * scale) / 2;
  const offsetY = (700 - rangeY * scale) / 2;
  const project = (coordinate: number[]): [number, number] => {
    const [x, y] = mercator(coordinate[0], coordinate[1]);
    return [offsetX + (x - xMin) * scale, offsetY + (yMax - y) * scale];
  };
  const features = mode === "Lot density" ? densityFeatures : parkingFeatures;
  return (
    <div
      className="map-canvas"
      aria-label={`Interactive map of mapped parking in ${city}`}
    >
      <div className="maplibre-base" ref={container} aria-hidden="true" />
      <svg
        className="geometry-map"
        viewBox="0 0 1000 700"
        preserveAspectRatio="none"
        role="img"
        aria-label={`${mode} geometry across ${city}; ${features.length} features loaded`}
        data-feature-count={features.length}
      >
        <path
          d="M0 350H1000 M500 0V700"
          stroke="#23302c"
          strokeWidth="1"
          strokeDasharray="3 8"
          opacity="0.3"
        />
        {!ready &&
          visible &&
          features.map((feature) => (
            <path
              key={feature.id}
              d={polygonPath(feature, project)}
              fill={
                mode === "Lot density"
                  ? densityColor(feature.properties.lots_per_km2 ?? 0)
                  : lotColor(feature.properties.area_m2 ?? 0)
              }
              fillOpacity={mode === "Lot density" ? 0.78 : 0.75}
              stroke={mode === "Lot density" ? "#d3dcaf" : "#ffe0ae"}
              strokeWidth="0.7"
              vectorEffect="non-scaling-stroke"
              role="button"
              tabIndex={0}
              aria-label={
                mode === "Lot density"
                  ? `${feature.properties.lot_count} parking lot centroids in grid cell`
                  : `Parking polygon ${feature.id}, ${Math.round(feature.properties.area_m2 ?? 0)} square metres`
              }
              onClick={() =>
                onSelect(selection(feature.properties, feature.id))
              }
              onKeyDown={(event) => {
                if (event.key === "Enter" || event.key === " ")
                  onSelect(selection(feature.properties, feature.id));
              }}
            />
          ))}
      </svg>
    </div>
  );
}

function lotColor(area: number) {
  if (area >= 50000) return "#a94e35";
  if (area >= 10000) return "#db7942";
  if (area >= 1000) return "#f4a957";
  return "#e9c782";
}

function densityColor(value: number) {
  if (value >= 150) return "#e36b3f";
  if (value >= 50) return "#f4a957";
  if (value >= 10) return "#91a56b";
  return "#3c514b";
}
