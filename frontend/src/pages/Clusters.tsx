import { useMemo, useState } from "react";
import { CartesianGrid, Line, LineChart, ResponsiveContainer, Scatter, ScatterChart, Tooltip, XAxis, YAxis, ZAxis } from "recharts";
import { PageHeader } from "@/components/PageHeader";
import { YearSelect } from "@/components/filters/Filters";
import { Badge, Callout, Card, CardHeader, EmptyState, ErrorState, LoadingBlock, Segmented, Stat, Switch } from "@/components/ui/primitives";
import { axisProps, tooltipStyle, useChartTheme } from "@/charts/theme";
import { useActiveDataset, useAnalysis, useYears } from "@/hooks/queries";
import { GeoMap } from "@/maps/GeoMap";
import { CategoricalLegend } from "@/maps/Legend";
import { api } from "@/services/api";
import type { ClusterProfile } from "@/types/api";
import { clusterColor } from "@/utils/colors";
import { fmtNum, humanize } from "@/utils/format";

type Method = "kmeans" | "dbscan" | "hdbscan";

export default function Clusters() {
  const { dataset } = useActiveDataset();
  const { year } = useYears();
  const ds = dataset?.dataset_id;
  const [method, setMethod] = useState<Method>("kmeans");
  const [k, setK] = useState<number | null>(null);
  const [minSamples, setMinSamples] = useState(8);
  const [eps, setEps] = useState<number | null>(null);
  const [minCluster, setMinCluster] = useState(15);
  const [context, setContext] = useState(true);
  const [focus, setFocus] = useState<number | null>(null);

  const q = useAnalysis(
    ["clusters", ds, year, method, k, minSamples, eps, minCluster, context],
    () => api.clusters({ dataset: ds, year, method, k: method === "kmeans" ? k : undefined, eps: method === "dbscan" ? eps : undefined, min_samples: minSamples, min_cluster_size: minCluster, include_context: context }),
    !!ds && !!year,
  );
  const d = q.data?.data;
  const colors = useMemo(() => {
    if (!d?.assignments) return undefined;
    const out: Record<string, string | null> = {};
    d.assignments.forEach((a) => (out[a.district_id] = focus === null || focus === a.label ? clusterColor(a.label) : "rgba(120,130,145,0.18)"));
    return out;
  }, [d, focus]);
  const byId = useMemo(() => new Map((d?.assignments ?? []).map((a) => [a.district_id, a])), [d]);

  return (
    <div>
      <PageHeader
        eyebrow="Analyse"
        title="Spatial Clusters"
        description="Group districts by their multivariate crime-rate and context profile. Cluster names are neutral letters; each is described only by its statistical characteristics."
      />
      <div className="flex flex-wrap items-end gap-3 border-b border-line px-6 py-3">
        <div className="w-24"><YearSelect /></div>
        <Segmented label="Method" value={method} onChange={(m) => { setMethod(m); setFocus(null); }} size="sm" options={[{ value: "kmeans", label: "K-Means" }, { value: "dbscan", label: "DBSCAN" }, { value: "hdbscan", label: "HDBSCAN" }]} />
        {method === "kmeans" && (
          <label className="flex w-48 flex-col gap-1">
            <span className="eyebrow flex justify-between"><span>k clusters</span><span className="num normal-case">{k ?? "auto (silhouette)"}</span></span>
            <input type="range" min={1} max={10} value={k ?? 1} onChange={(e) => setK(Number(e.target.value) < 2 ? null : Number(e.target.value))} className="accent-[var(--accent)]" aria-label="k" />
          </label>
        )}
        {method === "dbscan" && (
          <>
            <label className="flex w-44 flex-col gap-1">
              <span className="eyebrow flex justify-between"><span>ε (z-units)</span><span className="num normal-case">{eps ?? "auto"}</span></span>
              <input type="range" min={0} max={6} step={0.25} value={eps ?? 0} onChange={(e) => setEps(Number(e.target.value) || null)} className="accent-[var(--accent)]" aria-label="epsilon" />
            </label>
            <label className="flex w-40 flex-col gap-1">
              <span className="eyebrow flex justify-between"><span>min samples</span><span className="num normal-case">{minSamples}</span></span>
              <input type="range" min={3} max={30} value={minSamples} onChange={(e) => setMinSamples(Number(e.target.value))} className="accent-[var(--accent)]" aria-label="min samples" />
            </label>
          </>
        )}
        {method === "hdbscan" && (
          <label className="flex w-48 flex-col gap-1">
            <span className="eyebrow flex justify-between"><span>min cluster size</span><span className="num normal-case">{minCluster}</span></span>
            <input type="range" min={5} max={60} value={minCluster} onChange={(e) => setMinCluster(Number(e.target.value))} className="accent-[var(--accent)]" aria-label="min cluster size" />
          </label>
        )}
        <div className="w-64 pb-1"><Switch checked={context} onCheckedChange={setContext} label="Include context variables" /></div>
      </div>

      {q.isLoading ? <LoadingBlock className="h-96" label="Clustering districts" /> : q.error ? <ErrorState error={q.error} className="h-96" onRetry={q.refetch} /> : d?.status !== "ok" ? <EmptyState className="h-96" title="Clustering unavailable">{d?.message}</EmptyState> : (
        <div className="grid gap-4 p-6 xl:grid-cols-[minmax(0,1fr)_380px]">
          <Card className="relative h-[680px] self-start overflow-hidden">
            <GeoMap
              className="absolute inset-0"
              level="districts"
              colors={colors}
              renderTooltip={(id) => { const a = byId.get(id); return a ? <div><div className="font-semibold text-ink">{a.name}</div><div className="flex items-center gap-1.5"><span className="size-2.5 rounded-sm" style={{ background: clusterColor(a.label) }} />{a.cluster}</div></div> : <div className="text-muted">Excluded (incomplete features)</div>; }}
            >
              <CategoricalLegend
                className="absolute bottom-8 left-3"
                title={`${d.method} · ${d.profiles.filter((p) => p.label >= 0).length} clusters`}
                items={[...d.profiles.map((p) => ({ key: String(p.label), label: p.name, color: clusterColor(p.label), count: p.size })), { key: "x", label: "Excluded / incomplete", color: "", hatch: true, count: d.excluded_districts.length }]}
                info="Click a cluster card on the right to isolate it on the map."
              />
            </GeoMap>
          </Card>
          <div className="flex flex-col gap-4">
            <Card>
              <CardHeader title="Model diagnostics" eyebrow={d.preprocessing} />
              <div className="grid grid-cols-3 gap-3 px-4 py-3">
                <Stat label="Clusters" value={d.k ?? d.n_clusters} sub={d.k_selection} />
                <Stat label="Silhouette" value={fmtNum(d.silhouette ?? d.silhouette_non_noise, 3)} info="Mean silhouette coefficient in [−1, 1]: how much closer each district is to its own cluster than to the next. > 0.25 weak structure, > 0.5 reasonable." />
                <Stat label={d.noise !== undefined ? "Noise" : "Features"} value={d.noise ?? d.features.length} />
              </div>
              {d.diagnostics && d.diagnostics.length > 0 && <SilhouetteChart data={d.diagnostics} chosen={d.k} />}
            </Card>
            <Card className="flex-1">
              <CardHeader title="Cluster profiles" eyebrow="mean z-score vs all districts" />
              <div className="flex max-h-[520px] flex-col divide-y divide-line overflow-y-auto">
                {d.profiles.map((p) => <ProfileCard key={p.label} p={p} active={focus === p.label} onClick={() => setFocus(focus === p.label ? null : p.label)} />)}
              </div>
            </Card>
          </div>
          <Card className="xl:col-span-2">
            <CardHeader title="Feature space (PCA projection)" eyebrow={`PC1 ${fmtNum((d.pca.explained_variance[0] ?? 0) * 100, 0)}% · PC2 ${fmtNum((d.pca.explained_variance[1] ?? 0) * 100, 0)}% of variance`} info="Principal component projection of the standardised feature vectors, for visual inspection only. Clusters are computed in the full feature space." />
            <PcaScatter points={d.assignments} />
          </Card>
          <Callout className="xl:col-span-2" title="Reading clusters responsibly">{d.note} Cluster membership depends on the chosen features, scaling and algorithm parameters; districts near cluster boundaries could plausibly belong to either group.</Callout>
        </div>
      )}
    </div>
  );
}

function ProfileCard({ p, active, onClick }: { p: ClusterProfile; active: boolean; onClick: () => void }) {
  const top = Object.entries(p.feature_z_means).sort((a, b) => Math.abs(b[1]) - Math.abs(a[1])).slice(0, 6);
  return (
    <button onClick={onClick} className={`flex flex-col gap-2 px-4 py-3 text-left transition-colors ${active ? "bg-panel-2" : "hover:bg-panel-2/60"}`}>
      <div className="flex items-center justify-between">
        <span className="flex items-center gap-2 text-[13px] font-semibold"><span className="size-3 rounded-sm" style={{ background: clusterColor(p.label) }} />{p.name}</span>
        <Badge tone="neutral">{p.size} districts</Badge>
      </div>
      <div className="flex flex-col gap-1">
        {top.map(([feat, z]) => (
          <div key={feat} className="grid grid-cols-[1fr_120px_44px] items-center gap-2 text-[11.5px]">
            <span className="truncate text-ink-2">{humanize(feat)}</span>
            <div className="relative h-2 rounded-sm bg-panel-2">
              <div className="absolute top-0 h-2 rounded-sm" style={{ left: z >= 0 ? "50%" : `${50 + Math.max(-50, z * 25)}%`, width: `${Math.min(50, Math.abs(z) * 25)}%`, background: z >= 0 ? "#e8704f" : "#5b9ccf" }} />
              <div className="absolute left-1/2 top-[-2px] h-3 w-px bg-line-strong" />
            </div>
            <span className="num text-right text-muted">{z > 0 ? "+" : ""}{z.toFixed(2)}</span>
          </div>
        ))}
      </div>
    </button>
  );
}

function SilhouetteChart({ data, chosen }: { data: { k: number; silhouette: number }[]; chosen?: number }) {
  const t = useChartTheme();
  return (
    <div className="px-2 pb-3">
      <ResponsiveContainer width="100%" height={110}>
        <LineChart data={data} margin={{ top: 4, right: 12, bottom: 0, left: 0 }}>
          <CartesianGrid stroke={t.grid} vertical={false} />
          <XAxis dataKey="k" {...axisProps(t)} />
          <YAxis {...axisProps(t)} width={40} tickFormatter={(v) => v.toFixed(2)} />
          <Tooltip {...tooltipStyle(t)} formatter={(v) => [Number(v).toFixed(3), "silhouette"]} labelFormatter={(k) => `k = ${k}${k === chosen ? " (selected)" : ""}`} />
          <Line dataKey="silhouette" stroke={t.accent} strokeWidth={2} dot={(props) => { const { cx, cy, payload } = props as { cx: number; cy: number; payload: { k: number } }; return <circle key={payload.k} cx={cx} cy={cy} r={payload.k === chosen ? 4.5 : 2.5} fill={payload.k === chosen ? t.accent : t.axis} />; }} isAnimationActive={false} />
        </LineChart>
      </ResponsiveContainer>
    </div>
  );
}

function PcaScatter({ points }: { points: { district_id: string; name: string; label: number; cluster: string; pc1: number; pc2: number }[] }) {
  const t = useChartTheme();
  const groups = Array.from(new Set(points.map((p) => p.label))).sort((a, b) => a - b);
  return (
    <div className="p-3">
      <ResponsiveContainer width="100%" height={320}>
        <ScatterChart margin={{ top: 8, right: 16, bottom: 4, left: 0 }}>
          <CartesianGrid stroke={t.grid} />
          <XAxis type="number" dataKey="pc1" name="PC1" {...axisProps(t)} tickFormatter={(v) => v.toFixed(1)} />
          <YAxis type="number" dataKey="pc2" name="PC2" {...axisProps(t)} width={40} tickFormatter={(v) => v.toFixed(1)} />
          <ZAxis range={[22, 22]} />
          <Tooltip {...tooltipStyle(t)} content={({ payload }) => { const p = payload?.[0]?.payload as (typeof points)[number] | undefined; return p ? <div className="glass px-2 py-1 text-xs"><b>{p.name}</b> · {p.cluster}</div> : null; }} />
          {groups.map((g) => <Scatter key={g} data={points.filter((p) => p.label === g)} fill={clusterColor(g)} fillOpacity={0.8} isAnimationActive={false} />)}
        </ScatterChart>
      </ResponsiveContainer>
    </div>
  );
}
