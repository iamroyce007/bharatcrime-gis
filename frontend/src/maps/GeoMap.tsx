import * as maplibregl from "maplibre-gl";
import type { GeoJSONSource, LngLatBoundsLike, Map as MLMap, MapLayerMouseEvent, MapMouseEvent, StyleSpecification } from "maplibre-gl";
import { forwardRef, useEffect, useImperativeHandle, useRef, useState, type ReactNode } from "react";
import { useBoundaries } from "@/hooks/queries";
import { useTheme } from "@/store/theme";
import { LoadingBlock, ErrorState } from "@/components/ui/primitives";
import { cn } from "@/utils/cn";
// MapLibre v6 locates its worker relative to import.meta.url, which breaks under Vite pre-bundling.
// Bundle the worker explicitly so dev and production builds both resolve it.
import workerUrl from "maplibre-gl/dist/maplibre-gl-worker.mjs?worker&url";

maplibregl.setWorkerUrl(workerUrl);

export const INDIA_BOUNDS: LngLatBoundsLike = [[67.5, 6.2], [97.8, 37.3]];

export interface GeoMapHandle {
  toDataURL: () => string | null;
  fitBounds: (bbox: [number, number, number, number], padding?: number) => void;
  map: () => MLMap | null;
}

export interface PointOverlay {
  lon: number;
  lat: number;
  color: string;
}

export interface GeoMapProps {
  level: "states" | "districts";
  /** id → CSS colour; null means "insufficient data" (hatched). Ids absent from the map are drawn as no-data. */
  colors?: Record<string, string | null>;
  selectedId?: string | null;
  highlightIds?: string[];
  onHover?: (id: string | null) => void;
  onSelect?: (id: string | null) => void;
  renderTooltip?: (id: string) => ReactNode;
  fillOpacity?: number;
  showStates?: boolean;
  showDistrictLines?: boolean;
  basemap?: "none" | "carto";
  kde?: GeoJSON.FeatureCollection | null;
  points?: PointOverlay[] | null;
  className?: string;
  children?: ReactNode;
  interactive?: boolean;
  fitBbox?: [number, number, number, number] | null;
  /** zoom to a feature of the primary level (with neighbours in view) */
  fitToId?: string | null;
}

const THEME = {
  dark: { bg: "#070a0e", land: "#121821", line: "#2f3945", lineStrong: "#aab4c2", nodata: "#1a212b", hatch: "#3a4552", ns: "#2a323d", select: "#f2a93b", kde: ["#1b2733", "#2a7a7a", "#d5b44a", "#f2a93b", "#f06a3c"] },
  light: { bg: "#dfe6ea", land: "#f1efe8", line: "#b3b0a6", lineStrong: "#3f4652", nodata: "#e9e6de", hatch: "#b9b4a8", ns: "#d9d6cd", select: "#b8680a", kde: ["#f3ecd9", "#e3b35d", "#d98a3a", "#c0592b", "#5e2120"] },
};

function resolveColor(c: string | null | undefined, theme: "dark" | "light"): { color: string | null; nodata: boolean } {
  if (c === null || c === undefined || c === "nodata") return { color: null, nodata: true };
  if (c === "var(--ns)") return { color: THEME[theme].ns, nodata: false };
  return { color: c, nodata: false };
}

function hatchImage(color: string, bg: string) {
  const size = 8;
  const canvas = document.createElement("canvas");
  canvas.width = canvas.height = size;
  const ctx = canvas.getContext("2d")!;
  ctx.fillStyle = bg;
  ctx.fillRect(0, 0, size, size);
  ctx.strokeStyle = color;
  ctx.lineWidth = 1;
  ctx.beginPath();
  ctx.moveTo(0, size);
  ctx.lineTo(size, 0);
  ctx.stroke();
  return ctx.getImageData(0, 0, size, size);
}

function baseStyle(theme: "dark" | "light", basemap: "none" | "carto"): StyleSpecification {
  const t = THEME[theme];
  const style: StyleSpecification = {
    version: 8,
    sources: {},
    layers: [{ id: "background", type: "background", paint: { "background-color": t.bg } }],
  };
  if (basemap === "carto") {
    const variant = theme === "dark" ? "dark_nolabels" : "light_nolabels";
    style.sources.basemap = {
      type: "raster",
      tiles: ["a", "b", "c", "d"].map((s) => `https://${s}.basemaps.cartocdn.com/${variant}/{z}/{x}/{y}.png`),
      tileSize: 256,
      attribution: "© OpenStreetMap contributors © CARTO",
    };
    style.layers.push({ id: "basemap", type: "raster", source: "basemap", paint: { "raster-opacity": 0.85 } });
  }
  return style;
}

export function featureBbox(feature: GeoJSON.Feature): [number, number, number, number] {
  let minX = Infinity, minY = Infinity, maxX = -Infinity, maxY = -Infinity;
  const walk = (c: unknown): void => {
    if (Array.isArray(c) && typeof c[0] === "number") {
      const [x, y] = c as number[];
      if (x < minX) minX = x;
      if (y < minY) minY = y;
      if (x > maxX) maxX = x;
      if (y > maxY) maxY = y;
    } else if (Array.isArray(c)) c.forEach(walk);
  };
  const g = feature.geometry as GeoJSON.Polygon | GeoJSON.MultiPolygon;
  walk(g.coordinates);
  return [minX, minY, maxX, maxY];
}

export const GeoMap = forwardRef<GeoMapHandle, GeoMapProps>(function GeoMap(
  { level, colors, selectedId, highlightIds, onHover, onSelect, renderTooltip, fillOpacity = 0.88, showStates = true, showDistrictLines = true,
    basemap = "none", kde, points, className, children, interactive = true, fitBbox, fitToId },
  ref,
) {
  const container = useRef<HTMLDivElement>(null);
  const mapRef = useRef<MLMap | null>(null);
  const [ready, setReady] = useState(false);
  const [hover, setHover] = useState<{ id: string; x: number; y: number } | null>(null);
  const theme = useTheme((s) => s.theme);
  const districts = useBoundaries("districts");
  const states = useBoundaries("states");
  const primary = level === "districts" ? districts : states;
  const prevState = useRef<{ selected: string | null; highlight: string[]; colored: Set<string> }>({ selected: null, highlight: [], colored: new Set() });
  const callbacks = useRef({ onHover, onSelect });
  callbacks.current = { onHover, onSelect };

  useImperativeHandle(ref, () => ({
    toDataURL: () => mapRef.current?.getCanvas().toDataURL("image/png") ?? null,
    fitBounds: (bbox, padding = 40) => mapRef.current?.fitBounds([[bbox[0], bbox[1]], [bbox[2], bbox[3]]], { padding, duration: 700, maxZoom: 10 }),
    map: () => mapRef.current,
  }));

  // ---- create map once boundaries are loaded -------------------------------------------------
  useEffect(() => {
    if (!container.current || !districts.data || !states.data || mapRef.current) return;
    const t = THEME[theme];
    const map = new maplibregl.Map({
      container: container.current,
      style: baseStyle(theme, basemap),
      bounds: INDIA_BOUNDS,
      fitBoundsOptions: { padding: 20 },
      attributionControl: { compact: true, customAttribution: "Boundaries: geoBoundaries (CC BY / ODbL) — not an authoritative depiction" },
      interactive,
      dragRotate: false,
      pitchWithRotate: false,
      maxBounds: [[55, -2], [110, 45]],
      canvasContextAttributes: { preserveDrawingBuffer: true },
    } as maplibregl.MapOptions);
    mapRef.current = map;
    if (import.meta.env.DEV) (window as unknown as { __bcgMaps?: MLMap[] }).__bcgMaps = [...((window as unknown as { __bcgMaps?: MLMap[] }).__bcgMaps ?? []), map];
    if (interactive) {
      map.addControl(new maplibregl.NavigationControl({ showCompass: false }), "top-right");
      map.addControl(new maplibregl.ScaleControl({ maxWidth: 100, unit: "metric" }), "bottom-right");
    }
    map.touchZoomRotate.disableRotation();

    map.on("load", () => {
      map.addImage("hatch", hatchImage(t.hatch, t.nodata));
      map.addSource("districts", { type: "geojson", data: districts.data, promoteId: "id" });
      map.addSource("states", { type: "geojson", data: states.data, promoteId: "id" });
      map.addSource("kde", { type: "geojson", data: { type: "FeatureCollection", features: [] } });
      map.addSource("points", { type: "geojson", data: { type: "FeatureCollection", features: [] } });
      const src = level;
      map.addLayer({ id: "fill", type: "fill", source: src, paint: {
        "fill-color": ["to-color", ["coalesce", ["feature-state", "color"], t.nodata]],
        "fill-opacity": fillOpacity,
      } });
      map.addLayer({ id: "nodata", type: "fill", source: src, paint: {
        "fill-pattern": "hatch",
        "fill-opacity": ["case", ["boolean", ["feature-state", "nodata"], false], 1, 0],
      } });
      map.addLayer({ id: "kde", type: "fill", source: "kde", paint: {
        "fill-color": ["interpolate", ["linear"], ["get", "relative"], 0, t.kde[0], 0.25, t.kde[1], 0.5, t.kde[2], 0.75, t.kde[3], 1, t.kde[4]],
        "fill-opacity": ["interpolate", ["linear"], ["get", "relative"], 0, 0.15, 0.3, 0.6, 1, 0.9],
      } });
      map.addLayer({ id: "district-lines", type: "line", source: "districts", paint: {
        "line-color": t.line, "line-width": ["interpolate", ["linear"], ["zoom"], 4, 0.25, 8, 0.9],
        "line-opacity": showDistrictLines ? 0.9 : 0,
      } });
      map.addLayer({ id: "state-lines", type: "line", source: "states", paint: {
        "line-color": t.lineStrong, "line-width": ["interpolate", ["linear"], ["zoom"], 4, 0.6, 8, 1.6], "line-opacity": showStates ? 0.55 : 0,
      } });
      map.addLayer({ id: "points", type: "circle", source: "points", paint: {
        "circle-radius": ["interpolate", ["linear"], ["zoom"], 6, 1.4, 12, 3.5], "circle-color": ["get", "color"], "circle-opacity": 0.85,
      } });
      map.addLayer({ id: "highlight", type: "line", source: src, paint: {
        "line-color": t.lineStrong, "line-width": ["case", ["boolean", ["feature-state", "highlight"], false], 1.4, 0],
        "line-dasharray": [2, 1.5],
      } });
      map.addLayer({ id: "hover", type: "line", source: src, paint: {
        "line-color": t.lineStrong, "line-width": ["case", ["boolean", ["feature-state", "hover"], false], 1.8, 0],
      } });
      map.addLayer({ id: "selected", type: "line", source: src, paint: {
        "line-color": t.select, "line-width": ["case", ["boolean", ["feature-state", "selected"], false], 2.6, 0],
      } });
      setReady(true);
    });

    let hovered: string | null = null;
    map.on("mousemove", "fill", (e: MapLayerMouseEvent) => {
      const f = e.features?.[0];
      const id = f ? String(f.id ?? f.properties?.id) : null;
      if (id !== hovered) {
        if (hovered) map.setFeatureState({ source: level, id: hovered }, { hover: false });
        hovered = id;
        if (id) map.setFeatureState({ source: level, id }, { hover: true });
        callbacks.current.onHover?.(id);
      }
      map.getCanvas().style.cursor = id ? "pointer" : "";
      setHover(id ? { id, x: e.point.x, y: e.point.y } : null);
    });
    map.on("mouseleave", "fill", () => {
      if (hovered) map.setFeatureState({ source: level, id: hovered }, { hover: false });
      hovered = null;
      map.getCanvas().style.cursor = "";
      setHover(null);
      callbacks.current.onHover?.(null);
    });
    map.on("click", (e: MapMouseEvent) => {
      const f = map.queryRenderedFeatures(e.point, { layers: ["fill"] })[0];
      callbacks.current.onSelect?.(f ? String(f.id ?? f.properties?.id) : null);
    });
    const ro = new ResizeObserver(() => map.resize());
    ro.observe(container.current);
    return () => {
      ro.disconnect();
      map.remove();
      mapRef.current = null;
      setReady(false);
    };
    // the map is created once; later prop changes are applied by the effects below
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [districts.data, states.data]);

  // ---- theme / basemap: rebuild paint in place -------------------------------------------------
  useEffect(() => {
    const map = mapRef.current;
    if (!map || !ready) return;
    const t = THEME[theme];
    map.setPaintProperty("background", "background-color", t.bg);
    map.setPaintProperty("fill", "fill-color", ["to-color", ["coalesce", ["feature-state", "color"], t.nodata]]);
    map.setPaintProperty("district-lines", "line-color", t.line);
    map.setPaintProperty("state-lines", "line-color", t.lineStrong);
    map.setPaintProperty("hover", "line-color", t.lineStrong);
    map.setPaintProperty("highlight", "line-color", t.lineStrong);
    map.setPaintProperty("selected", "line-color", t.select);
    if (map.hasImage("hatch")) map.updateImage("hatch", hatchImage(t.hatch, t.nodata));
    const hasBase = !!map.getLayer("basemap");
    if (basemap === "carto" && !hasBase) {
      const s = baseStyle(theme, "carto");
      map.addSource("basemap", s.sources.basemap);
      map.addLayer(s.layers[1], "fill");
    } else if (basemap === "carto" && hasBase) {
      map.removeLayer("basemap");
      map.removeSource("basemap");
      const s = baseStyle(theme, "carto");
      map.addSource("basemap", s.sources.basemap);
      map.addLayer(s.layers[1], "fill");
    } else if (basemap === "none" && hasBase) {
      map.removeLayer("basemap");
      map.removeSource("basemap");
    }
  }, [theme, basemap, ready]);

  useEffect(() => {
    const map = mapRef.current;
    if (!map || !ready) return;
    map.setPaintProperty("fill", "fill-opacity", fillOpacity);
    map.setPaintProperty("state-lines", "line-opacity", showStates ? 0.55 : 0);
    map.setPaintProperty("district-lines", "line-opacity", showDistrictLines ? 0.9 : 0);
  }, [fillOpacity, showStates, showDistrictLines, ready]);

  // ---- colours via feature-state -----------------------------------------------------------------
  useEffect(() => {
    const map = mapRef.current;
    const fc = primary.data;
    if (!map || !ready || !fc) return;
    const colored = new Set<string>();
    for (const f of fc.features) {
      const id = String(f.properties?.id);
      if (!colors) {
        map.setFeatureState({ source: level, id }, { color: null, nodata: false });
        continue;
      }
      const { color, nodata } = resolveColor(colors[id], theme);
      map.setFeatureState({ source: level, id }, { color, nodata });
      colored.add(id);
    }
    prevState.current.colored = colored;
  }, [colors, ready, primary.data, level, theme]);

  // ---- selection / highlight ------------------------------------------------------------------------
  useEffect(() => {
    const map = mapRef.current;
    if (!map || !ready) return;
    const prev = prevState.current;
    if (prev.selected) map.setFeatureState({ source: level, id: prev.selected }, { selected: false });
    if (selectedId) map.setFeatureState({ source: level, id: selectedId }, { selected: true });
    prev.highlight.forEach((id) => map.setFeatureState({ source: level, id }, { highlight: false }));
    (highlightIds ?? []).forEach((id) => map.setFeatureState({ source: level, id }, { highlight: true }));
    prevState.current = { ...prev, selected: selectedId ?? null, highlight: highlightIds ?? [] };
  }, [selectedId, highlightIds, ready, level]);

  // ---- overlays -------------------------------------------------------------------------------------------
  useEffect(() => {
    const map = mapRef.current;
    if (!map || !ready) return;
    (map.getSource("kde") as GeoJSONSource).setData(kde ?? { type: "FeatureCollection", features: [] });
  }, [kde, ready]);

  useEffect(() => {
    const map = mapRef.current;
    if (!map || !ready) return;
    (map.getSource("points") as GeoJSONSource).setData({
      type: "FeatureCollection",
      features: (points ?? []).map((p) => ({ type: "Feature", geometry: { type: "Point", coordinates: [p.lon, p.lat] }, properties: { color: p.color } })),
    });
  }, [points, ready]);

  useEffect(() => {
    if (!fitBbox || !ready) return;
    mapRef.current?.fitBounds([[fitBbox[0], fitBbox[1]], [fitBbox[2], fitBbox[3]]], { padding: 40, duration: 700, maxZoom: 10 });
  }, [fitBbox, ready]);

  useEffect(() => {
    if (!fitToId || !ready || !primary.data) return;
    const feat = primary.data.features.find((f: GeoJSON.Feature) => f.properties?.id === fitToId);
    if (!feat) return;
    const b = featureBbox(feat);
    const padX = (b[2] - b[0]) * 1.2, padY = (b[3] - b[1]) * 1.2;
    mapRef.current?.fitBounds([[b[0] - padX, b[1] - padY], [b[2] + padX, b[3] + padY]], { duration: 600, maxZoom: 9 });
  }, [fitToId, ready, primary.data]);

  if (districts.error || states.error) return <ErrorState error={districts.error ?? states.error} className={className} />;

  return (
    <div className={cn("relative overflow-hidden", className)}>
      <div ref={container} style={{ position: "absolute", inset: 0 }} aria-label="Interactive map of India" role="region" />
      {(!ready || primary.isLoading) && (
        <div className="absolute inset-0 grid-bg">
          <LoadingBlock label="Loading boundaries" />
        </div>
      )}
      {hover && renderTooltip && (
        <div
          className="glass pointer-events-none absolute z-20 min-w-44 max-w-64 px-3 py-2 text-xs"
          style={{ left: Math.min(hover.x + 14, (container.current?.clientWidth ?? 800) - 260), top: Math.max(hover.y - 10, 8) }}
        >
          {renderTooltip(hover.id)}
        </div>
      )}
      {children}
    </div>
  );
});
