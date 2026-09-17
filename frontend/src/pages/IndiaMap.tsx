import { ChevronLeft, ChevronRight, Filter, Layers as LayersIcon, Map as MapIcon, X } from "lucide-react";
import { useEffect, useMemo, useRef, useState } from "react";
import { useNavigate } from "react-router-dom";
import { Badge, Button, ErrorState, InfoTip, Segmented, Switch, Warnings } from "@/components/ui/primitives";
import { CategorySelect, DistrictSelect, LevelToggle, METRIC_OPTIONS, RawCountNotice, StateSelect } from "@/components/filters/Filters";
import { ExportMenu } from "@/components/ExportMenu";
import { searchBus } from "@/components/layout/SearchBox";
import { useActiveDataset, useAnalysis, useStates, useYears } from "@/hooks/queries";
import { GeoMap, type GeoMapHandle } from "@/maps/GeoMap";
import { ChoroplethLegend } from "@/maps/Legend";
import { ChoroplethTooltip, useChoropleth, useChoroplethColors, useValueIndex } from "@/maps/useChoropleth";
import { api } from "@/services/api";
import { useFilters } from "@/store/filters";
import { useTheme } from "@/store/theme";
import type { SearchHit } from "@/types/api";
import { makeColorScale } from "@/utils/colors";
import { buildPdfReport, downloadDataUrl, imageSize } from "@/utils/export";
import { fmtInt, fmtMetric, fmtNum, fmtPopulation, humanize } from "@/utils/format";
import { cn } from "@/utils/cn";

type Panel = "filters" | "layers" | null;

export default function IndiaMap() {
  const navigate = useNavigate();
  const mapRef = useRef<GeoMapHandle>(null);
  const theme = useTheme((s) => s.theme);
  const { dataset } = useActiveDataset();
  const { years, year, summary } = useYears();
  const f = useFilters();
  const { data: states } = useStates();
  const [panel, setPanel] = useState<Panel>("filters");
  const [basemap, setBasemap] = useState<"none" | "carto">("none");
  const [opacity, setOpacity] = useState(0.88);
  const [showStates, setShowStates] = useState(true);
  const [showDistrictLines, setShowDistrictLines] = useState(true);
  const [contextVar, setContextVar] = useState<string | null>(null);
  const [fitBbox, setFitBbox] = useState<[number, number, number, number] | null>(null);
  const [selected, setSelected] = useState<string | null>(f.districtId);

  const choro = useChoropleth({ dataset: dataset?.dataset_id, year, category: f.category, metric: f.metric, level: f.level, stateCode: null });
  const layers = useAnalysis(["layers", dataset?.dataset_id], () => api.layers(dataset!.dataset_id), !!dataset);
  const contextChoro = useAnalysis(
    ["relationship", dataset?.dataset_id, year, contextVar],
    () => api.relationship({ dataset: dataset?.dataset_id, year, variable: contextVar!, response: "count" }),
    !!dataset && !!contextVar && f.level === "district",
  );
  const crimeColors = useChoroplethColors(choro.data?.data);
  const index = useValueIndex(choro.data?.data);

  const contextColors = useMemo(() => {
    const d = contextChoro.data?.data;
    if (!contextVar || !d?.scatter) return undefined;
    const vals = d.scatter.map((s) => s.x).sort((a, b) => a - b);
    const q = (p: number) => vals[Math.floor(p * (vals.length - 1))];
    const breaks = [0, 0.17, 0.33, 0.5, 0.67, 0.83, 1].map(q);
    const scale = makeColorScale(breaks, theme, false);
    return Object.fromEntries(d.scatter.map((s) => [s.district_id, scale(s.x)]));
  }, [contextChoro.data, contextVar, theme]);

  const colors = contextVar && f.level === "district" ? contextColors : crimeColors;

  useEffect(() => {
    const onSelect = (e: Event) => {
      const hit = (e as CustomEvent<SearchHit>).detail;
      if (hit.bbox) setFitBbox([...hit.bbox] as [number, number, number, number]);
      if (hit.level === "district") setSelected(hit.id);
    };
    searchBus.addEventListener("select", onSelect);
    return () => searchBus.removeEventListener("select", onSelect);
  }, []);

  useEffect(() => {
    if (f.stateCode && f.level === "district") {
      const hit = states?.find((s) => s.id === f.stateCode);
      if (hit) api.search(hit.name).then((h) => { const b = h.find((x) => x.id === f.stateCode)?.bbox; if (b) setFitBbox(b); });
    }
  }, [f.stateCode, f.level, states]);

  useEffect(() => {
    if (f.districtId) {
      setSelected(f.districtId);
      api.search(f.districtId.split("-").slice(1).join(" ")).then((h) => { const b = h.find((x) => x.id === f.districtId)?.bbox; if (b) setFitBbox(b); });
    }
  }, [f.districtId]);

  const sel = selected ? index.get(selected) : undefined;
  const ds = dataset?.dataset_id;
  const catLabel = f.category ? f.category.replace(/_/g, " ") : "all categories";

  async function exportPdf() {
    const png = mapRef.current?.toDataURL();
    const size = png ? await imageSize(png) : null;
    const d = choro.data?.data;
    const rows = (d?.values ?? []).filter((v) => v.value !== null).sort((a, b) => (b.value ?? 0) - (a.value ?? 0)).slice(0, 15);
    await buildPdfReport({
      title: `${d?.metric_info.label ?? "Map"} — ${catLabel}, ${year}`,
      dataset: choro.data!.dataset,
      geography: f.stateCode ? states?.find((s) => s.id === f.stateCode)?.name ?? f.stateCode : `India (${f.level === "district" ? "district" : "state"} level)`,
      crimeType: catLabel,
      timeRange: String(year),
      metric: d?.metric_info.label ?? f.metric,
      sections: [
        { heading: "Map", image: png && size ? { dataUrl: png, ...size } : null, body: ["Quantile classes; hatched areas have no value (e.g. missing population denominator)."] },
        { heading: "Values (descriptive, sorted by displayed metric)", table: { head: ["Area", "Value", "Cases", "Rate/100k"], rows: rows.map((r) => [r.name, fmtMetric(f.metric, r.value), fmtInt(r.count), fmtNum(r.rate, 1)]) } },
        ...(d?.warnings.length ? [{ heading: "Warnings", body: d.warnings }] : []),
      ],
      sourceLines: [`${dataset?.name} — ${dataset?.provider ?? ""}${dataset?.source_url ? ` (${dataset.source_url})` : ""}`, "Boundaries: geoBoundaries gbOpen IND ADM1/ADM2."],
    });
  }

  return (
    <div className="absolute inset-0">
      <GeoMap
        key={f.level}
        ref={mapRef}
        className="absolute inset-0"
        level={f.level === "district" ? "districts" : "states"}
        colors={colors}
        selectedId={selected}
        fillOpacity={opacity}
        showStates={showStates}
        showDistrictLines={showDistrictLines}
        basemap={basemap}
        fitBbox={fitBbox}
        renderTooltip={(id) => <ChoroplethTooltip id={id} data={choro.data?.data} index={index} />}
        onSelect={(id) => setSelected(id)}
      >
        {/* toolbar */}
        <div className="absolute left-3 top-3 z-10 flex items-center gap-1.5">
          <div className="glass flex items-center gap-1 p-1">
            <ToolbarButton active={panel === "filters"} onClick={() => setPanel(panel === "filters" ? null : "filters")} icon={<Filter className="size-3.5" />} label="Filter" />
            <ToolbarButton active={panel === "layers"} onClick={() => setPanel(panel === "layers" ? null : "layers")} icon={<LayersIcon className="size-3.5" />} label="Layers" />
          </div>
          <ExportMenu
            csvUrl={ds ? api.exportUrl("csv", { dataset: ds, year, category: f.category, level: f.level, state_code: f.stateCode }) : undefined}
            geojsonUrl={ds ? api.exportUrl("geojson", { dataset: ds, year, category: f.category, metric: f.metric, level: f.level }) : undefined}
            onPng={() => { const u = mapRef.current?.toDataURL(); if (u) downloadDataUrl(u, `bharatcrime-map-${f.metric}-${year}.png`); }}
            onPdf={choro.data ? exportPdf : undefined}
          />
        </div>

        {/* left panel */}
        {panel && (
          <div className="glass fade-in absolute left-3 top-14 z-10 flex max-h-[calc(100%-7rem)] w-72 flex-col overflow-hidden">
            <div className="flex items-center justify-between border-b border-line px-3 py-2">
              <div className="text-[13px] font-semibold">{panel === "filters" ? "Filters" : "Layers"}</div>
              <button onClick={() => setPanel(null)} aria-label="Close panel" className="text-muted hover:text-ink"><X className="size-4" /></button>
            </div>
            <div className="flex flex-col gap-3 overflow-y-auto p-3">
              {panel === "filters" ? (
                <>
                  <YearSlider years={years} year={year} onChange={f.setYear} />
                  <LevelToggle />
                  <StateSelect />
                  {f.level === "district" && <DistrictSelect />}
                  <CategorySelect />
                  <div className="flex flex-col gap-1">
                    <span className="eyebrow">Metric</span>
                    <div className="flex flex-col gap-1">
                      {METRIC_OPTIONS.map((m) => {
                        const disabled = m.needsPopulation && summary.data && !summary.data.data.population_available;
                        return (
                          <label key={m.value} className={cn("flex cursor-pointer items-center gap-2 rounded px-2 py-1.5 text-[12.5px]", f.metric === m.value ? "bg-elevated text-ink ring-1 ring-line" : "text-ink-2 hover:bg-panel-2", disabled && "cursor-not-allowed opacity-40")}>
                            <input type="radio" name="metric" className="accent-[var(--accent)]" checked={f.metric === m.value} disabled={!!disabled} onChange={() => f.setMetric(m.value)} />
                            {m.label}
                          </label>
                        );
                      })}
                    </div>
                  </div>
                  <RawCountNotice />
                </>
              ) : (
                <>
                  <div className="eyebrow">Base</div>
                  <Segmented value={basemap} onChange={setBasemap} size="sm" options={[{ value: "none", label: "Plain" }, { value: "carto", label: "OSM/CARTO" }]} />
                  <label className="flex flex-col gap-1 text-[12.5px] text-ink-2">
                    <span className="flex justify-between"><span>Choropleth opacity</span><span className="num text-muted">{Math.round(opacity * 100)}%</span></span>
                    <input type="range" min={0.2} max={1} step={0.05} value={opacity} onChange={(e) => setOpacity(Number(e.target.value))} className="accent-[var(--accent)]" />
                  </label>
                  <Switch checked={showStates} onCheckedChange={setShowStates} label="State boundaries" />
                  <Switch checked={showDistrictLines} onCheckedChange={setShowDistrictLines} label="District boundaries" />
                  <div className="mt-1 flex items-center gap-1.5">
                    <span className="eyebrow">District context variables</span>
                    <InfoTip>Contextual covariates shown instead of crime values. They describe places; they are not evidence that any feature causes crime.</InfoTip>
                  </div>
                  {f.level !== "district" && <div className="text-[11.5px] text-muted">Switch to district geography to display context variables.</div>}
                  <div className="flex flex-col gap-1">
                    <LayerRadio checked={!contextVar} onChange={() => setContextVar(null)} label="Crime metric (default)" />
                    {(layers.data?.data.district_variables ?? []).map((v) => (
                      <LayerRadio key={v.id} checked={contextVar === v.id} disabled={f.level !== "district"} onChange={() => setContextVar(v.id)} label={humanize(v.id)} badge={v.source.includes("synthetic") ? "demo" : undefined} />
                    ))}
                  </div>
                  <div className="eyebrow mt-1">OpenStreetMap layers</div>
                  {(layers.data?.data.vector ?? []).map((l) => (
                    <div key={l.id} className="flex items-center justify-between gap-2 text-[12.5px] text-ink-2">
                      <span>{l.label}</span>
                      {l.available ? <Badge tone="ok">ready</Badge> : (
                        <span title={l.how_to_import}><Badge tone="neutral">not imported</Badge></span>
                      )}
                    </div>
                  ))}
                  <div className="eyebrow mt-1">Raster layers</div>
                  {(layers.data?.data.raster ?? []).map((l) => (
                    <div key={l.id} className="flex items-center justify-between gap-2 text-[12.5px] text-ink-2">
                      <span>{l.label}</span>
                      <span title={l.how_to_import}><Badge tone="neutral">research ext.</Badge></span>
                    </div>
                  ))}
                  <p className="text-[11px] leading-relaxed text-muted">{layers.data?.data.note}</p>
                </>
              )}
            </div>
          </div>
        )}

        {/* legend */}
        {choro.data && !(contextVar && f.level === "district") && (
          <ChoroplethLegend
            className="absolute bottom-10 right-3 z-10"
            title={choro.data.data.metric_info.label}
            unit={`${year} · ${catLabel}`}
            breaks={choro.data.data.breaks}
            metric={f.metric}
            diverging={choro.data.data.diverging}
            info="Quantile classes of displayed values. Hatched = no value (never zero)."
          />
        )}
        {contextVar && f.level === "district" && (
          <div className="glass absolute bottom-10 right-3 z-10 w-64 px-3 py-2 text-[12px]">
            <div className="font-semibold">{humanize(contextVar)}</div>
            <div className="text-muted">Quantile classes · low → high{dataset?.kind === "demo" ? " · synthetic demo variable" : ""}</div>
          </div>
        )}

        {/* info panel */}
        <InfoPanel
          selected={selected}
          onClose={() => setSelected(null)}
          level={f.level}
          metric={f.metric}
          data={sel}
          warnings={choro.data?.warnings}
          onProfile={() => { if (selected) { f.setDistrict(selected, selected.split("-")[0]); navigate(`/districts?d=${selected}`); } }}
          nationalRate={choro.data?.data.national_rate ?? null}
        />
        {choro.error && (
          <div className="glass absolute left-1/2 top-4 z-20 w-96 -translate-x-1/2">
            <ErrorState error={choro.error} className="min-h-0 py-3" />
          </div>
        )}
      </GeoMap>
    </div>
  );
}

function ToolbarButton({ active, onClick, icon, label }: { active: boolean; onClick: () => void; icon: React.ReactNode; label: string }) {
  return (
    <button onClick={onClick} aria-pressed={active} className={cn("flex h-7 items-center gap-1.5 rounded px-2.5 text-[12.5px] font-medium", active ? "bg-elevated text-ink ring-1 ring-line" : "text-ink-2 hover:text-ink")}>
      {icon}
      {label}
    </button>
  );
}

function LayerRadio({ checked, onChange, label, disabled, badge }: { checked: boolean; onChange: () => void; label: string; disabled?: boolean; badge?: string }) {
  return (
    <label className={cn("flex cursor-pointer items-center gap-2 rounded px-2 py-1 text-[12.5px] text-ink-2 hover:bg-panel-2", disabled && "cursor-not-allowed opacity-40")}>
      <input type="radio" name="layer" checked={checked} disabled={disabled} onChange={onChange} className="accent-[var(--accent)]" />
      <span className="flex-1">{label}</span>
      {badge && <Badge tone="accent">{badge}</Badge>}
    </label>
  );
}

function YearSlider({ years, year, onChange }: { years: number[]; year: number | null; onChange: (y: number) => void }) {
  if (!years.length || year === null) return null;
  const i = years.indexOf(year);
  return (
    <div className="flex flex-col gap-1">
      <div className="flex items-center justify-between">
        <span className="eyebrow">Year</span>
        <div className="flex items-center gap-1">
          <button aria-label="Previous year" disabled={i <= 0} onClick={() => onChange(years[i - 1])} className="text-muted hover:text-ink disabled:opacity-30"><ChevronLeft className="size-4" /></button>
          <span className="num text-sm font-semibold text-accent">{year}</span>
          <button aria-label="Next year" disabled={i >= years.length - 1} onClick={() => onChange(years[i + 1])} className="text-muted hover:text-ink disabled:opacity-30"><ChevronRight className="size-4" /></button>
        </div>
      </div>
      <input aria-label="Year slider" type="range" min={0} max={years.length - 1} value={i} onChange={(e) => onChange(years[Number(e.target.value)])} className="accent-[var(--accent)]" />
      <div className="num flex justify-between text-[10px] text-muted"><span>{years[0]}</span><span>{years[years.length - 1]}</span></div>
    </div>
  );
}

function InfoPanel({ selected, onClose, level, metric, data, warnings, onProfile, nationalRate }: {
  selected: string | null; onClose: () => void; level: string; metric: string; data?: { name: string; value: number | null; count: number; rate: number | null; population: number | null };
  warnings?: string[]; onProfile: () => void; nationalRate: number | null;
}) {
  if (!selected) {
    return (
      <div className="glass absolute right-14 top-3 z-10 hidden w-64 px-3 py-2.5 text-[12px] text-muted md:block">
        <div className="mb-1 flex items-center gap-1.5 font-semibold text-ink"><MapIcon className="size-3.5 text-accent" /> Explore the map</div>
        Hover for values, click a {level} for details. Press <kbd className="rounded border border-line px-1 font-mono text-[10px]">⌘K</kbd> to search.
        {warnings && warnings.length > 0 && <div className="mt-2"><Warnings items={warnings} /></div>}
      </div>
    );
  }
  return (
    <div className="glass fade-in absolute right-14 top-3 z-10 w-72 overflow-hidden">
      <div className="flex items-start justify-between border-b border-line px-3 py-2">
        <div>
          <div className="eyebrow">{level === "district" ? selected.split("-")[0] : "State / UT"}</div>
          <div className="text-[15px] font-semibold">{data?.name ?? selected}</div>
        </div>
        <button onClick={onClose} aria-label="Clear selection" className="text-muted hover:text-ink"><X className="size-4" /></button>
      </div>
      <div className="grid grid-cols-2 gap-3 px-3 py-3">
        <div><div className="eyebrow">Displayed</div><div className="num text-lg font-semibold text-accent">{data ? fmtMetric(metric, data.value) : "—"}</div></div>
        <div><div className="eyebrow">Cases</div><div className="num text-lg font-semibold">{fmtInt(data?.count)}</div></div>
        <div><div className="eyebrow">Rate /100k</div><div className="num text-sm">{data?.rate === null ? "n/a" : fmtNum(data?.rate, 1)}</div></div>
        <div><div className="eyebrow">Population</div><div className="num text-sm">{fmtPopulation(data?.population)}</div></div>
        {nationalRate !== null && <div className="col-span-2 text-[11.5px] text-muted">National rate (covered units): <span className="num text-ink-2">{fmtNum(nationalRate, 1)}</span> per 100k</div>}
      </div>
      {level === "district" && (
        <div className="border-t border-line px-3 py-2">
          <Button size="sm" variant="primary" className="w-full" onClick={onProfile}>Open district crime fingerprint</Button>
        </div>
      )}
    </div>
  );
}
