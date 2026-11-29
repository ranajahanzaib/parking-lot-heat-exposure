"use client";

import {
  ArrowUpRight,
  Layers3,
  MapPin,
  Search,
  SlidersHorizontal,
  Trees,
  X,
} from "lucide-react";
import dynamic from "next/dynamic";
import { useCallback, useEffect, useMemo, useState } from "react";

const MapCanvas = dynamic(() => import("./map-canvas"), {
  ssr: false,
  loading: () => (
    <div className="map-loading">Opening the spatial workspace…</div>
  ),
});
const API = process.env.NEXT_PUBLIC_API_URL ?? "http://localhost:8000";
type City = {
  name: string;
  lot_count: number;
  mapped_area_km2: number;
  bbox_wgs84: number[];
};
type ThermalObservation = {
  scene_id: string;
  acquired_at: string;
  platform: string;
  bounds_wgs84: number[];
  temperature_celsius_median: number;
  temperature_celsius_p02: number;
  temperature_celsius_p98: number;
  valid_fraction: number;
};
type CanopyObservation = {
  year: number;
  bounds_wgs84: number[];
  canopy_mean_percent?: number;
  spatial_resolution_m: number;
  version: string;
};
type OpticalObservation = {
  scene_id: string;
  acquired_at: string;
  platform: string;
  bounds_wgs84: number[];
  scene_cloud_cover_percent: number;
  valid_observation_fraction: number;
  note: string;
};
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

export function Atlas() {
  const [cities, setCities] = useState<City[]>([]);
  const [city, setCity] = useState("Phoenix");
  const [mode, setMode] = useState("Parking extent");
  const [showLots, setShowLots] = useState(true);
  const [selected, setSelected] = useState<LotSelection | null>(null);
  const [status, setStatus] = useState("Connecting to local research data");
  const [error, setError] = useState("");
  const [sceneCount, setSceneCount] = useState<number | null>(null);
  const [thermalObservation, setThermalObservation] =
    useState<ThermalObservation | null>(null);
  const [thermalCity, setThermalCity] = useState<string | null>(null);
  const [canopyObservation, setCanopyObservation] =
    useState<CanopyObservation | null>(null);
  const [showCanopy, setShowCanopy] = useState(false);
  const [opticalObservation, setOpticalObservation] =
    useState<OpticalObservation | null>(null);
  const [showTrueColor, setShowTrueColor] = useState(false);
  const [showNdvi, setShowNdvi] = useState(false);
  const current = useMemo(
    () => cities.find((item) => item.name === city),
    [cities, city],
  );
  const handleSelect = useCallback(
    (feature: LotSelection) => setSelected(feature),
    [],
  );
  const showThermal = thermalCity === city;

  useEffect(() => {
    fetch(`${API}/api/cities`)
      .then(async (res) => {
        if (!res.ok) throw new Error("API unavailable");
        return res.json();
      })
      .then((data) => {
        setCities(data.cities);
        setStatus(`${data.cities.length} source cities ready`);
      })
      .catch(() => {
        setStatus("Local API unavailable");
        setError(
          "Start the API with `make api` after processing parking data.",
        );
      });
  }, []);

  useEffect(() => {
    const controller = new AbortController();
    fetch(`${API}/api/temperature/${encodeURIComponent(city)}`, {
      signal: controller.signal,
    })
      .then((response) => response.json())
      .then((data) => {
        const observations = (data.observations ?? []) as ThermalObservation[];
        observations.sort((a, b) => b.acquired_at.localeCompare(a.acquired_at));
        setThermalObservation(observations[0] ?? null);
      })
      .catch(() => {
        if (!controller.signal.aborted) setThermalObservation(null);
      });
    return () => controller.abort();
  }, [city]);

  useEffect(() => {
    const controller = new AbortController();
    fetch(`${API}/api/vegetation/${encodeURIComponent(city)}`, {
      signal: controller.signal,
    })
      .then((response) => response.json())
      .then((data) => {
        const observations = (data.observations ?? []) as OpticalObservation[];
        observations.sort(
          (a, b) =>
            b.valid_observation_fraction - a.valid_observation_fraction ||
            b.acquired_at.localeCompare(a.acquired_at),
        );
        const bestOptical = observations[0] ?? null;
        setOpticalObservation(bestOptical);
        setShowTrueColor(false);
        setShowNdvi(false);
      })
      .catch(() => {
        if (!controller.signal.aborted) setOpticalObservation(null);
      });
    return () => controller.abort();
  }, [city]);

  useEffect(() => {
    const controller = new AbortController();
    fetch(`${API}/api/canopy/${encodeURIComponent(city)}`, {
      signal: controller.signal,
    })
      .then((response) => response.json())
      .then((data) => {
        const observations = (data.observations ?? []) as CanopyObservation[];
        observations.sort((a, b) => b.year - a.year);
        setCanopyObservation(observations[0] ?? null);
        setShowCanopy(false);
      })
      .catch(() => {
        if (!controller.signal.aborted) setCanopyObservation(null);
      });
    return () => controller.abort();
  }, [city]);

  async function inspectScenes() {
    setSceneCount(null);
    try {
      const response = await fetch(
        `${API}/api/scenes/${encodeURIComponent(city)}?start=2020-01-01&end=2026-12-31&limit=100`,
      );
      const data = await response.json();
      if (!response.ok) throw new Error(data.detail ?? "STAC discovery failed");
      setSceneCount(data.count);
    } catch {
      setSceneCount(-1);
    }
  }

  return (
    <main className="workspace">
      <header className="topbar">
        <a className="brand" href="#" aria-label="Thermal Atlas home">
          <span className="brand-mark">
            <span />
          </span>
          <span>
            <strong>THERMAL</strong>
            <small>ATLAS / RESEARCH</small>
          </span>
        </a>
        <div className="project-label">
          <span className="live-dot" /> URBAN SURFACE SYSTEMS{" "}
          <span className="divider">/</span> PARKING & HEAT
        </div>
        <div className="top-actions">
          <span className="status-pill">{status}</span>
          <button className="icon-button" title="Search" aria-label="Search">
            <Search size={17} />
          </button>
          <button className="avatar" aria-label="Research workspace">
            TA
          </button>
        </div>
      </header>
      <section className="title-row">
        <div>
          <div className="eyebrow">
            SPATIAL RESEARCH WORKSPACE <span>•</span> 01 / ATLAS
          </div>
          <h1>
            Parking infrastructure <em>&</em> urban heat
          </h1>
          <p>
            Explore the geography of mapped surface parking. Thermal
            measurements appear only when a quality-screened Landsat observation
            is processed.
          </p>
        </div>
        <div className="study-meta">
          <span>STUDY EXTENT</span>
          <strong>15 U.S. cities</strong>
          <small>Source geometries · UTEL–UIUC</small>
        </div>
      </section>
      <section
        className="stats-row"
        aria-label="Selected city source statistics"
      >
        <div className="stat">
          <span>MAPPED SURFACE LOTS</span>
          <strong>{current ? current.lot_count.toLocaleString() : "—"}</strong>
          <small>
            Model-derived polygons <i>↗</i>
          </small>
        </div>
        <div className="stat">
          <span>POLYGON AREA</span>
          <strong>
            {current ? current.mapped_area_km2.toLocaleString() : "—"}
            <b> km²</b>
          </strong>
          <small>Mapped geometry sum</small>
        </div>
        <div className="stat">
          <span>THERMAL OBSERVATIONS</span>
          <strong className="muted-stat">—</strong>
          <small className="pending">
            <span />{" "}
            {sceneCount === null
              ? "Not yet queried"
              : sceneCount < 0
                ? "Catalog request failed"
                : `${sceneCount} Landsat scenes found · not processed`}
          </small>
        </div>
        <button className="action-button" onClick={inspectScenes}>
          <span>DISCOVER LANDSAT SCENES</span>
          <ArrowUpRight size={16} />
        </button>
      </section>
      <section className="atlas-layout">
        <aside className="side-panel">
          <div className="panel-head">
            <div>
              <span className="eyebrow">GEOGRAPHY</span>
              <h2>Study area</h2>
            </div>
            <button className="icon-button" aria-label="Filter geography">
              <SlidersHorizontal size={16} />
            </button>
          </div>
          <label className="field-label" htmlFor="city">
            CITY
          </label>
          <div className="select-wrap">
            <MapPin size={15} />
            <select
              id="city"
              value={city}
              onChange={(event) => {
                setCity(event.target.value);
                setSelected(null);
                setSceneCount(null);
                setThermalCity(null);
              }}
            >
              {cities.map((item) => (
                <option key={item.name}>{item.name}</option>
              ))}
            </select>
          </div>
          <div className="rule" />
          <div className="panel-head layer-heading">
            <div>
              <span className="eyebrow">MAP LAYERS</span>
              <h2>Visible data</h2>
            </div>
            <Layers3 size={16} />
          </div>
          <button
            className={`layer-row ${showLots ? "active" : ""}`}
            onClick={() => setShowLots(!showLots)}
          >
            <span className="layer-swatch lots" />
            <span>
              <strong>Mapped parking</strong>
              <small>Source polygons · map caps at 2,500</small>
            </span>
            <span className={`toggle ${showLots ? "on" : ""}`}>
              <i />
            </span>
          </button>
          <button
            className={`layer-row ${thermalObservation ? "" : "unavailable"}`}
            aria-disabled={!thermalObservation}
            onClick={() =>
              thermalObservation && setThermalCity(showThermal ? null : city)
            }
          >
            <span className="layer-swatch temp" />
            <span>
              <strong>Surface temperature</strong>
              <small>
                {thermalObservation
                  ? `${thermalObservation.platform.replace("landsat-", "Landsat ")} · ${new Date(thermalObservation.acquired_at).toLocaleDateString("en-US", { dateStyle: "medium" })}`
                  : "No processed ST_B10 raster for this city"}
              </small>
            </span>
            {thermalObservation ? (
              <span className={`toggle ${showThermal ? "on" : ""}`}>
                <i />
              </span>
            ) : (
              <span className="lock-label">PENDING</span>
            )}
          </button>
          <button
            className={`layer-row ${canopyObservation ? "" : "unavailable"}`}
            aria-disabled={!canopyObservation}
            onClick={() => canopyObservation && setShowCanopy(!showCanopy)}
          >
            <span className="layer-swatch canopy" />
            <span>
              <strong>Tree canopy</strong>
              <small>
                {canopyObservation
                  ? `USFS NLCD · ${canopyObservation.year} · 30 m`
                  : "No processed canopy raster for this city"}
              </small>
            </span>
            {canopyObservation ? (
              <span className={`toggle ${showCanopy ? "on" : ""}`}>
                <i />
              </span>
            ) : (
              <span className="lock-label">PENDING</span>
            )}
          </button>
          <button
            className={`layer-row ${opticalObservation ? "" : "unavailable"}`}
            aria-disabled={!opticalObservation}
            onClick={() =>
              opticalObservation && setShowTrueColor(!showTrueColor)
            }
          >
            <span className="layer-swatch optical" />
            <span>
              <strong>Sentinel-2 true color</strong>
              <small>
                {opticalObservation
                  ? `${opticalObservation.platform} · ${new Date(opticalObservation.acquired_at).toLocaleDateString("en-US", { dateStyle: "medium" })} · ${(opticalObservation.valid_observation_fraction * 100).toFixed(0)}% clear`
                  : "No processed optical scene for this city"}
              </small>
            </span>
            {opticalObservation ? (
              <span className={`toggle ${showTrueColor ? "on" : ""}`}>
                <i />
              </span>
            ) : (
              <span className="lock-label">PENDING</span>
            )}
          </button>
          <button
            className={`layer-row ${opticalObservation ? "" : "unavailable"}`}
            aria-disabled={!opticalObservation}
            onClick={() => opticalObservation && setShowNdvi(!showNdvi)}
          >
            <span className="layer-swatch ndvi" />
            <span>
              <strong>Vegetation index</strong>
              <small>
                {opticalObservation
                  ? `NDVI · ${opticalObservation.scene_id.slice(0, 24)}…`
                  : "No processed optical scene for this city"}
              </small>
            </span>
            {opticalObservation ? (
              <span className={`toggle ${showNdvi ? "on" : ""}`}>
                <i />
              </span>
            ) : (
              <span className="lock-label">PENDING</span>
            )}
          </button>
          <div className="rule" />
          <span className="field-label">RENDERING</span>
          <div className="segmented">
            {["Parking extent", "Lot density"].map((value) => (
              <button
                key={value}
                onClick={() => setMode(value)}
                className={mode === value ? "selected" : ""}
              >
                {value}
              </button>
            ))}
          </div>
          <div className="note-card">
            <Trees size={16} />
            <p>
              <strong>Scientific context</strong>
              <br />A mapped parking polygon indicates model-detected off-street
              surface parking. It does not confirm pavement material, current
              use, or lot occupancy.
            </p>
          </div>
        </aside>
        <section className="map-stage">
          <MapCanvas
            city={city}
            bounds={current?.bbox_wgs84}
            visible={showLots}
            mode={mode}
            thermal={showThermal ? thermalObservation : null}
            canopyVisible={showCanopy}
            canopyYear={canopyObservation?.year}
            canopyBounds={canopyObservation?.bounds_wgs84}
            optical={opticalObservation}
            trueColorVisible={showTrueColor}
            ndviVisible={showNdvi}
            onSelect={handleSelect}
          />
          <div className="map-topline">
            <div className="map-chip">
              <span className="live-dot" /> {city.toUpperCase()} <span>/</span>{" "}
              {mode.toUpperCase()}
            </div>
            <div className="map-chip quiet">
              EPSG:4326 <span>·</span> WGS84 FEATURES
            </div>
          </div>
          <div className="map-legend">
            <span className="legend-title">
              {showCanopy && canopyObservation
                ? `TREE CANOPY COVER · ${canopyObservation.year} · %`
                : showThermal && thermalObservation
                  ? "LANDSAT SURFACE TEMPERATURE · °C"
                  : mode.toUpperCase()}
            </span>
            <div
              className={`legend-bar ${showCanopy ? "canopy-legend" : showThermal && thermalObservation ? "thermal-legend" : ""}`}
            />
            <div className="legend-labels">
              <span>
                {showCanopy
                  ? "0%"
                  : showThermal && thermalObservation
                    ? `${thermalObservation.temperature_celsius_p02}° · P02`
                    : mode === "Lot density"
                      ? "Fewer lots"
                      : "Smaller lots"}
              </span>
              <span>
                {showCanopy
                  ? "100%"
                  : showThermal && thermalObservation
                    ? `${thermalObservation.temperature_celsius_p98}° · P98`
                    : mode === "Lot density"
                      ? "More lots"
                      : "Larger lots"}
              </span>
            </div>
            <small>
              {showCanopy && canopyObservation
                ? `USFS NLCD TCC v${canopyObservation.version} · 30 m product; mapped canopy cover, not direct shade.`
                : showThermal && thermalObservation
                  ? `Median ${thermalObservation.temperature_celsius_median}°C · QA-clear fraction ${(thermalObservation.valid_fraction * 100).toFixed(1)}%. Raster is scene-scale, not lot averages.`
                  : mode === "Lot density"
                    ? "Centroid counts per 1 km² grid cell."
                    : "Individual mapped polygon footprints; not temperature."}
            </small>
          </div>
          <div className="map-attribution">
            Geometry extent derived from published parking polygons · 2,500
            feature display cap
          </div>
          {selected && (
            <div className="inspector">
              <button
                onClick={() => setSelected(null)}
                aria-label="Close inspector"
              >
                <X size={15} />
              </button>
              <span className="eyebrow">PARKING FEATURE</span>
              <h3>
                {selected.temperature_eligible && selected.lot_mean_c != null
                  ? `${selected.lot_mean_c.toFixed(1)}°C`
                  : `${(selected.area_m2 / 10000).toFixed(2)} ha`}
              </h3>
              <div className="inspector-grid">
                <span>
                  AREA <b>{selected.area_m2.toLocaleString()} m²</b>
                </span>
                <span>
                  COMPACTNESS <b>{selected.compactness || "—"}</b>
                </span>
                {selected.canopy_mean_pct != null && (
                  <span>
                    CANOPY · {selected.canopy_year}{" "}
                    <b>{selected.canopy_mean_pct.toFixed(1)}%</b>
                  </span>
                )}
              </div>
              {selected.temperature_eligible && selected.lot_mean_c != null ? (
                <p>
                  Coverage-weighted lot mean for the latest processed scene.{" "}
                  {selected.valid_pixel_equivalents?.toFixed(1)} valid pixel
                  equivalents ·{" "}
                  {((selected.valid_pixel_fraction ?? 0) * 100).toFixed(0)}%
                  coverage.
                </p>
              ) : (
                <p>
                  {selected.eligibility_reason
                    ? `Thermal estimate withheld: ${selected.eligibility_reason}.`
                    : "No lot-level zonal metrics processed for this scene."}{" "}
                  The raster is 30 m, so small footprints cannot support a
                  reliable lot-sized estimate.
                </p>
              )}
              {selected.canopy_mean_pct != null && (
                <p>
                  USFS NLCD modeled canopy-cover percentage over the mapped
                  polygon. It is not a measurement of shade.
                </p>
              )}
            </div>
          )}
        </section>
      </section>
      <footer className="footer">
        <span>
          THERMAL ATLAS <i>—</i> A reproducible urban surface research
          instrument
        </span>
        <span>
          DATA STATUS <b>{error ? "API OFFLINE" : "PARKING GEOMETRY LOADED"}</b>
        </span>
      </footer>
    </main>
  );
}
