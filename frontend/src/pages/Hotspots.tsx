import { useMemo, useRef, useState } from "react";
import { CartesianGrid, Line, LineChart, ReferenceLine, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { PageHeader } from "@/components/PageHeader";
import { ExportMenu } from "@/components/ExportMenu";
import { CategorySelect, YearSelect } from "@/components/filters/Filters";
import { Badge, Callout, Card, CardHeader, EmptyState, ErrorState, LoadingBlock, Segmented, Select, Stat, Switch, Tabs, TabsContent, TabsList, TabsTrigger, Warnings } from "@/components/ui/primitives";
import { axisProps, tooltipStyle, useChartTheme } from "@/charts/theme";
import { useActiveDataset, useAnalysis, useYears } from "@/hooks/queries";
import { GeoMap, type GeoMapHandle } from "@/maps/GeoMap";
import { CategoricalLegend } from "@/maps/Legend";
import { api } from "@/services/api";
import { useFilters } from "@/store/filters";
import type { HotspotResult } from "@/types/api";
import { clusterColor, GI_COLORS, LISA_COLORS } from "@/utils/colors";
import { downloadDataUrl } from "@/utils/export";
import { fmtNum, fmtP } from "@/utils/format";

const GI_ORDER = ["hot_99", "hot_95", "hot_90", "not_significant", "cold_90", "cold_95", "cold_99", "insufficient_data"];
const LISA_ORDER = ["HH", "HL", "LH", "LL", "not_significant", "insufficient_data"];

const GI_HELP = (
  <span>
    <b>Getis–Ord Gi*</b> compares the sum of values in a district and its neighbours with what would be expected if values were spatially random.
    A significant positive z-score is a <i>statistical hotspot</i> — a cluster of high recorded values; a negative one is a cluster of low values.
    It describes the spatial pattern of <i>recorded</i> data only: not causes, and not any individual's risk.
  </span>
);

type Mode = "gistar" | "lisa" | "kde";

export default function Hotspots() {
  const { dataset } = useActiveDataset();
  const { year, summary } = useYears();
  const f = useFilters();
  const ds = dataset?.dataset_id;
  const [mode, setMode] = useState<Mode>("gistar");
  const [metric, setMetric] = useState<"rate" | "count" | "density">("rate");
  const [fdr, setFdr] = useState(true);
  const [selected, setSelected] = useState<string | null>(null);
  const mapRef = useRef<GeoMapHandle>(null);
  const popOk = summary.data?.data.population_available ?? true;
  const effMetric = !popOk && metric === "rate" ? "count" : metric;

  const hot = useAnalysis(["hotspots", ds, mode, year, f.category, effMetric, fdr], () => api.hotspots({ dataset: ds, method: mode === "lisa" ? "lisa" : "gistar", year, category: f.category, metric: effMetric, fdr }), !!ds && !!year && mode !== "kde");
  const moran = useAnalysis(["moran", ds, f.category, effMetric], () => api.moransSeries({ dataset: ds, category: f.category, metric: effMetric }), !!ds && mode !== "kde");

  const results = hot.data?.data.results;
  const byId = useMemo(() => new Map((results ?? []).map((r) => [r.district_id, r])), [results]);
  const colors = useMemo(() => {
    if (!results) return undefined;
    const palette = mode === "lisa" ? LISA_COLORS : GI_COLORS;
    return Object.fromEntries(results.map((r) => [r.district_id, palette[r.classification] === "nodata" ? null : palette[r.classification]]));
  }, [results, mode]);

  const counts = hot.data?.data.class_counts ?? {};
  const order = mode === "lisa" ? LISA_ORDER : GI_ORDER;
  const classes = hot.data?.data.classes ?? {};
  const legendItems = order.map((k) => ({ key: k, label: classes[k] ?? k, color: (mode === "lisa" ? LISA_COLORS : GI_COLORS)[k], count: counts[k] ?? 0, hatch: k === "insufficient_data" }));
  const sel = selected ? byId.get(selected) : undefined;
  const hotList = (results ?? []).filter((r) => r.classification.startsWith("hot") || r.classification === "HH").sort((a, b) => (b.z ?? b.local_i ?? 0) - (a.z ?? a.local_i ?? 0)).slice(0, 12);

  return (
    <div>
      <PageHeader
        eyebrow="Analyse"
        title="Statistical Hotspot Analysis"
        description="Where do high or low recorded values cluster geographically more than chance would suggest? Gi* and LISA on district polygons; kernel density on point records."
        actions={<ExportMenu onPng={() => { const u = mapRef.current?.toDataURL(); if (u) downloadDataUrl(u, `bharatcrime-hotspots-${mode}-${year}.png`); }} />}
      />
      <Tabs value={mode} onValueChange={(v) => setMode(v as Mode)}>
        <div className="flex flex-wrap items-end gap-3 border-b border-line px-6 pt-2">
          <TabsList className="border-b-0">
            <TabsTrigger value="gistar">Getis–Ord Gi*</TabsTrigger>
            <TabsTrigger value="lisa">Local Moran's I (LISA)</TabsTrigger>
            <TabsTrigger value="kde">Kernel density (KDE)</TabsTrigger>
          </TabsList>
        </div>
        <TabsContent value="gistar" className="outline-none"><PolygonControls {...{ metric: effMetric, setMetric, popOk, fdr, setFdr, showFdr: true }} /></TabsContent>
        <TabsContent value="lisa" className="outline-none"><PolygonControls {...{ metric: effMetric, setMetric, popOk, fdr, setFdr, showFdr: false }} /></TabsContent>
        <TabsContent value="kde" className="outline-none"><KdePanel ds={ds} /></TabsContent>
      </Tabs>

      {mode !== "kde" && (
        <div className="grid gap-4 p-6 xl:grid-cols-[minmax(0,1fr)_360px]">
          <Card className="relative h-[680px] self-start overflow-hidden">
            <GeoMap
              ref={mapRef}
              className="absolute inset-0"
              level="districts"
              colors={colors}
              selectedId={selected}
              onSelect={setSelected}
              renderTooltip={(id) => <HotspotTooltip r={byId.get(id)} id={id} mode={mode} />}
            >
              {hot.data && <CategoricalLegend className="absolute bottom-8 left-3" title={mode === "lisa" ? "LISA cluster type" : "Gi* classification"} items={legendItems} info={mode === "lisa" ? "Local Moran's I with conditional permutation inference (999 permutations, α = 0.05). HH/LL are clusters; HL/LH are spatial outliers." : GI_HELP} />}
              {hot.isFetching && <div className="glass absolute right-14 top-3 px-2 py-1 text-[11px] text-muted">computing…</div>}
              {hot.error && <div className="glass absolute left-1/2 top-4 w-96 -translate-x-1/2"><ErrorState error={hot.error} className="min-h-0 py-3" /></div>}
            </GeoMap>
          </Card>
          <div className="flex flex-col gap-4">
            <Card>
              <CardHeader eyebrow={`${year} · ${effMetric}`} title="Global spatial autocorrelation" info="Global Moran's I summarises whether similar values are near each other across all districts. E[I] = −1/(n−1) under spatial randomness." />
              <div className="grid grid-cols-3 gap-3 px-4 py-3">
                {hot.data?.data.global_morans_i ? (
                  <>
                    <Stat label="Moran's I" value={fmtNum(hot.data.data.global_morans_i.I, 3)} />
                    <Stat label="z" value={fmtNum(hot.data.data.global_morans_i.z_normal, 2)} />
                    <Stat label="p (perm.)" value={fmtP(hot.data.data.global_morans_i.p_permutation)} />
                  </>
                ) : moran.data ? (
                  <Stat label="Moran's I" value={fmtNum(moran.data.data.series.find((s) => s.year === year)?.I, 3)} className="col-span-3" />
                ) : <LoadingBlock className="col-span-3 min-h-16" />}
              </div>
              <MoranChart series={moran.data?.data.series ?? []} year={year} />
            </Card>
            <Card>
              <CardHeader title="Method" eyebrow={hot.data?.data.method} />
              <div className="flex flex-col gap-2 px-4 py-3 text-[12px] leading-relaxed text-ink-2">
                {mode === "gistar" ? GI_HELP : <span>LISA decomposes global Moran's I into a local statistic per district. <b>HH</b>: high value among high neighbours; <b>LL</b>: low among low; <b>HL/LH</b>: spatial outliers.</span>}
                <div className="text-muted">Neighbours: {hot.data?.data.weights?.type ?? "queen contiguity"}. Multiple testing: {hot.data?.data.multiple_testing ?? `permutation α = ${hot.data?.data.alpha ?? 0.05}`}.</div>
              </div>
              {hot.data && <div className="px-4 pb-3"><Warnings items={hot.data.warnings} /></div>}
            </Card>
            <Card className="flex-1">
              <CardHeader title={sel ? sel.name ?? sel.district_id : "High-value clusters"} eyebrow={sel ? "selected district" : "strongest statistics"} />
              {sel ? (
                <div className="grid grid-cols-2 gap-3 px-4 py-3">
                  <Stat label="Value" value={fmtNum(sel.value, 1)} />
                  <Stat label="Class" value={<Badge tone={sel.classification.startsWith("hot") || sel.classification === "HH" ? "danger" : sel.classification.startsWith("cold") || sel.classification === "LL" ? "teal" : "neutral"}>{sel.classification.replace("_", " ")}</Badge>} />
                  {mode === "gistar" ? <><Stat label="Gi* z-score" value={fmtNum(sel.z, 2)} /><Stat label={fdr ? "q (FDR)" : "p"} value={fmtP(fdr ? sel.q : sel.p)} /></> : <><Stat label="Local I" value={fmtNum(sel.local_i, 3)} /><Stat label="pseudo p" value={fmtP(sel.p_sim)} /></>}
                </div>
              ) : hot.isLoading ? <LoadingBlock /> : hotList.length === 0 ? <EmptyState title="No significant high-value clusters" /> : (
                <ul className="max-h-72 divide-y divide-line overflow-y-auto">
                  {hotList.map((r) => (
                    <li key={r.district_id}>
                      <button className="flex w-full items-center justify-between px-4 py-1.5 text-left text-[12.5px] hover:bg-panel-2" onClick={() => setSelected(r.district_id)}>
                        <span className="text-ink">{r.name ?? r.district_id} <span className="text-muted">· {r.district_id.split("-")[0]}</span></span>
                        <span className="num text-muted">{mode === "gistar" ? `z ${fmtNum(r.z, 2)}` : `I ${fmtNum(r.local_i, 2)}`}</span>
                      </button>
                    </li>
                  ))}
                </ul>
              )}
            </Card>
          </div>
        </div>
      )}
    </div>
  );
}

function PolygonControls({ metric, setMetric, popOk, fdr, setFdr, showFdr }: { metric: string; setMetric: (m: "rate" | "count" | "density") => void; popOk: boolean; fdr: boolean; setFdr: (v: boolean) => void; showFdr: boolean }) {
  return (
    <div className="flex flex-wrap items-end gap-3 border-b border-line px-6 py-3">
      <div className="w-24"><YearSelect /></div>
      <div className="w-56"><CategorySelect /></div>
      <Segmented label="Analysed variable" value={metric as "rate"} onChange={setMetric} size="sm" options={[
        { value: "rate", label: "Rate /100k", disabled: !popOk, title: popOk ? undefined : "Population denominator unavailable" },
        { value: "count", label: "Count" },
        { value: "density", label: "Density" },
      ]} />
      {showFdr && <div className="w-64 pb-1"><Switch checked={fdr} onCheckedChange={setFdr} label="Benjamini–Hochberg FDR correction" /></div>}
      {metric === "count" && <Callout tone="warn" className="py-1.5">Counts mostly mirror population — hotspots of counts largely show where people live.</Callout>}
    </div>
  );
}

function HotspotTooltip({ r, id, mode }: { r?: HotspotResult; id: string; mode: Mode }) {
  if (!r) return <div className="text-muted">{id}</div>;
  return (
    <div className="flex flex-col gap-0.5">
      <div className="font-semibold text-ink">{r.name ?? r.district_id}</div>
      <div className="text-muted">{r.classification === "insufficient_data" ? "Insufficient data (no value or denominator)" : r.classification.replace(/_/g, " ")}</div>
      {r.value !== null && r.value !== undefined && <div className="flex justify-between gap-4"><span className="text-muted">Value</span><span className="num">{fmtNum(r.value, 1)}</span></div>}
      {mode === "gistar" && r.z !== null && r.z !== undefined && <div className="flex justify-between gap-4"><span className="text-muted">z / q</span><span className="num">{fmtNum(r.z, 2)} / {fmtP(r.q)}</span></div>}
      {mode === "lisa" && r.local_i !== null && r.local_i !== undefined && <div className="flex justify-between gap-4"><span className="text-muted">I / p</span><span className="num">{fmtNum(r.local_i, 2)} / {fmtP(r.p_sim)}</span></div>}
    </div>
  );
}

function MoranChart({ series, year }: { series: { year: number; I: number; expected_I: number; p_permutation: number | null }[]; year: number | null }) {
  const t = useChartTheme();
  if (!series.length) return null;
  return (
    <div className="px-2 pb-3">
      <div className="eyebrow px-2 pb-1">Moran's I by year</div>
      <ResponsiveContainer width="100%" height={130}>
        <LineChart data={series} margin={{ top: 4, right: 12, bottom: 0, left: 0 }}>
          <CartesianGrid stroke={t.grid} vertical={false} />
          <XAxis dataKey="year" {...axisProps(t)} />
          <YAxis {...axisProps(t)} width={40} tickFormatter={(v) => v.toFixed(2)} />
          <ReferenceLine y={series[0].expected_I} stroke={t.axis} strokeDasharray="3 3" />
          {year && <ReferenceLine x={year} stroke={t.accent} strokeOpacity={0.4} />}
          <Tooltip {...tooltipStyle(t)} formatter={(v, _n, p) => [`${Number(v).toFixed(3)} (p=${fmtP((p.payload as { p_permutation: number }).p_permutation)})`, "I"]} />
          <Line dataKey="I" stroke={t.accent} strokeWidth={2} dot={{ r: 2 }} isAnimationActive={false} />
        </LineChart>
      </ResponsiveContainer>
    </div>
  );
}

function KdePanel({ ds }: { ds?: string }) {
  const f = useFilters();
  const coverage = useAnalysis(["point-coverage", ds], () => api.pointCoverage(ds!), !!ds);
  const cov = coverage.data?.data;
  const [district, setDistrict] = useState<string | null>(null);
  const [bandwidth, setBandwidth] = useState<number | null>(null);
  const [showClusters, setShowClusters] = useState(false);
  const [eps, setEps] = useState(600);
  const current = district ?? cov?.districts[0]?.district_id ?? null;
  const entry = cov?.districts.find((d) => d.district_id === current);
  const kde = useAnalysis(["kde", ds, current, f.category, bandwidth], () => api.kde({ dataset: ds, district_id: current, category: f.category, bandwidth_m: bandwidth }), !!ds && !!current);
  const pc = useAnalysis(["point-clusters", ds, current, f.category, eps], () => api.pointClusters({ dataset: ds, district_id: current, category: f.category, eps_m: eps, min_samples: 20 }), !!ds && !!current && showClusters);
  const k = kde.data?.data;

  if (coverage.isLoading) return <LoadingBlock className="h-96" />;
  if (!cov?.available)
    return (
      <EmptyState className="h-96" title="KDE requires point-level records">
        This dataset contains only aggregate tables (as NCRB publishes). Kernel density is computed only where geocoded, aggregate-safe point records (location, date, category) exist. Use Gi* or LISA for district polygons.
      </EmptyState>
    );

  return (
    <>
      <div className="flex flex-wrap items-end gap-3 border-b border-line px-6 py-3">
        <div className="w-60">
          <Select label="District with point data" value={current ?? ""} onChange={(e) => setDistrict(e.target.value)}>
            {cov.districts.map((d) => <option key={d.district_id} value={d.district_id}>{d.name} ({d.n.toLocaleString("en-IN")})</option>)}
          </Select>
        </div>
        <div className="w-56"><CategorySelect /></div>
        <label className="flex w-56 flex-col gap-1">
          <span className="eyebrow flex justify-between"><span>Bandwidth h</span><span className="num normal-case">{bandwidth ? `${bandwidth} m` : `auto (${k?.bandwidth_m ?? "…"} m)`}</span></span>
          <input type="range" min={0} max={3000} step={100} value={bandwidth ?? 0} onChange={(e) => setBandwidth(Number(e.target.value) || null)} className="accent-[var(--accent)]" aria-label="Bandwidth" />
        </label>
        <div className="w-60 pb-1"><Switch checked={showClusters} onCheckedChange={setShowClusters} label="Overlay DBSCAN point clusters" /></div>
        {showClusters && (
          <label className="flex w-44 flex-col gap-1">
            <span className="eyebrow flex justify-between"><span>DBSCAN ε</span><span className="num normal-case">{eps} m</span></span>
            <input type="range" min={200} max={2000} step={50} value={eps} onChange={(e) => setEps(Number(e.target.value))} className="accent-[var(--accent)]" aria-label="DBSCAN epsilon" />
          </label>
        )}
      </div>
      <div className="grid gap-4 p-6 xl:grid-cols-[minmax(0,1fr)_340px]">
        <Card className="relative h-[680px] self-start overflow-hidden">
          <GeoMap
            key={current}
            className="absolute inset-0"
            level="districts"
            colors={{}}
            fillOpacity={0.35}
            kde={k?.status === "ok" ? (k as unknown as GeoJSON.FeatureCollection) : null}
            points={showClusters && pc.data?.data.points ? pc.data.data.points.filter((p) => p.label >= 0).map((p) => ({ lon: p.lon, lat: p.lat, color: clusterColor(p.label) })) : null}
            fitBbox={entry ? entry.bbox : null}
            basemap="carto"
          >
            {kde.isFetching && <div className="glass absolute right-14 top-3 px-2 py-1 text-[11px] text-muted">estimating density…</div>}
            <div className="glass absolute bottom-8 left-3 w-64 px-3 py-2 text-[11.5px]">
              <div className="font-semibold text-ink">Relative kernel density</div>
              <div className="my-1.5 h-2 rounded" style={{ background: "linear-gradient(90deg,#1b2733,#2a7a7a,#d5b44a,#f2a93b,#f06a3c)" }} />
              <div className="flex justify-between text-muted"><span>low</span><span>peak {fmtNum(k?.peak_density_per_km2, 1)} /km²</span></div>
            </div>
          </GeoMap>
        </Card>
        <div className="flex flex-col gap-4">
          <Card>
            <CardHeader title="Kernel density estimate" eyebrow="Gaussian kernel · equal-area projection" info="f̂(s) = 1/(n·h²) Σ K(‖s − sᵢ‖/h). The bandwidth h controls smoothness: small h shows local peaks, large h regional patterns. KDE is a visual smoothing of recorded point locations, not a statistical significance test." />
            {k?.status === "ok" ? (
              <div className="grid grid-cols-2 gap-3 px-4 py-3">
                <Stat label="Points" value={k.n_points?.toLocaleString("en-IN")} />
                <Stat label="Bandwidth" value={`${fmtNum(k.bandwidth_m, 0)} m`} sub={k.bandwidth_rule} />
                <Stat label="Grid cell" value={`${fmtNum(k.cell_size_m, 0)} m`} />
                <Stat label="Peak" value={fmtNum(k.peak_density_per_km2, 1)} sub="recorded incidents / km²" />
              </div>
            ) : kde.error ? <ErrorState error={kde.error} /> : k?.status === "insufficient_data" ? <EmptyState title="Insufficient points">{k.message}</EmptyState> : <LoadingBlock />}
          </Card>
          {showClusters && (
            <Card>
              <CardHeader title="DBSCAN (haversine)" eyebrow={`ε = ${eps} m · min samples 20`} info="Density-based clustering of point locations: a cluster is a set of points with at least min_samples neighbours within ε metres. Points in no cluster are noise." />
              {pc.data?.data.status === "ok" ? (
                <div className="px-4 py-3 text-[12.5px]">
                  <div className="mb-2 grid grid-cols-2 gap-3"><Stat label="Clusters" value={pc.data.data.n_clusters} /><Stat label="Noise points" value={pc.data.data.noise} /></div>
                  <ul className="flex max-h-48 flex-col gap-1 overflow-y-auto">
                    {pc.data.data.clusters?.map((c) => <li key={c.label} className="flex items-center justify-between"><span className="flex items-center gap-2"><span className="size-2.5 rounded-sm" style={{ background: clusterColor(c.label) }} />{c.name}</span><span className="num text-muted">{c.size}</span></li>)}
                  </ul>
                </div>
              ) : <LoadingBlock />}
            </Card>
          )}
          <Callout tone={ds?.startsWith("demo") ? "accent" : "neutral"} title="Interpretation">
            Density surfaces show where <i>recorded</i> incidents are concentrated, which strongly follows where people are and where incidents get reported. They do not identify people, predict individual behaviour or mark areas as inherently unsafe.
          </Callout>
        </div>
      </div>
    </>
  );
}
