import { GitCompareArrows } from "lucide-react";
import { useEffect, useMemo, useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { PageHeader } from "@/components/PageHeader";
import { DistrictSelect, StateSelect, YearSelect } from "@/components/filters/Filters";
import { Badge, Callout, Card, CardHeader, EmptyState, ErrorState, InfoTip, LoadingBlock, Stat } from "@/components/ui/primitives";
import { CompositionRadar, HBar, TrendLines } from "@/charts/Charts";
import { useActiveDataset, useAnalysis, useYears } from "@/hooks/queries";
import { GeoMap } from "@/maps/GeoMap";
import { api } from "@/services/api";
import { useFilters } from "@/store/filters";
import type { DistrictProfile } from "@/types/api";
import { fmtInt, fmtNum, fmtPct, fmtPopulation } from "@/utils/format";

function Fingerprint({ p }: { p: DistrictProfile }) {
  const rel = p.rate_per_100k !== null && p.national_rate_per_100k ? p.rate_per_100k / p.national_rate_per_100k : null;
  return (
    <div className="flex flex-col gap-4">
      <div className="font-mono text-[12px] leading-relaxed text-ink-2">
        <div className="eyebrow mb-1">District profile</div>
        <div className="text-[20px] font-semibold tracking-tight text-ink" style={{ fontFamily: "var(--font-sans)" }}>{p.name}</div>
        <div className="text-muted">{p.state_name} · {fmtNum(p.area_km2, 0)} km² · {p.year}</div>
      </div>
      <div className="grid grid-cols-2 gap-4 md:grid-cols-4">
        <Stat label="Population" value={fmtPopulation(p.population)} sub={p.population === null ? "denominator unavailable" : fmtInt(p.population)} />
        <Stat label="Reported cases" value={fmtInt(p.reported_cases)} />
        <Stat label="Rate / 100k" value={fmtNum(p.rate_per_100k, 1)} sub={rel !== null ? `${fmtNum(rel, 2)}× national rate` : undefined} info="Ratio to the national rate of covered districts. Reflects recorded incidents, which depend on reporting practices." />
        <Stat label="State rate" value={fmtNum(p.state_rate_per_100k, 1)} sub={`National ${fmtNum(p.national_rate_per_100k, 1)}`} />
      </div>
      {p.population_note && <Callout tone="warn">{p.population_note}</Callout>}
      <div>
        <div className="eyebrow mb-2">Crime composition</div>
        <div className="font-mono text-[12px]">
          {p.composition.slice(0, 8).map((c) => (
            <div key={c.category_id} className="grid grid-cols-[150px_1fr_52px] items-center gap-2 py-[3px]">
              <span className="truncate text-ink-2" style={{ fontFamily: "var(--font-sans)" }}>{c.label}</span>
              <div className="h-2 overflow-hidden rounded-sm bg-panel-2">
                <div className="h-full rounded-sm bg-accent" style={{ width: `${Math.min(100, (c.share ?? 0) * 2.2)}%` }} />
              </div>
              <span className="text-right text-ink">{fmtPct(c.share, 1)}</span>
            </div>
          ))}
          {p.composition.length > 8 && (
            <div className="grid grid-cols-[150px_1fr_52px] items-center gap-2 py-[3px] text-muted">
              <span style={{ fontFamily: "var(--font-sans)" }}>Other ({p.composition.length - 8})</span>
              <span />
              <span className="text-right">{fmtPct(p.composition.slice(8).reduce((a, c) => a + (c.share ?? 0), 0), 1)}</span>
            </div>
          )}
        </div>
      </div>
    </div>
  );
}

export default function DistrictComparison() {
  const [params, setParams] = useSearchParams();
  const { dataset } = useActiveDataset();
  const { year } = useYears();
  const f = useFilters();
  const ds = dataset?.dataset_id;
  const a = params.get("d") ?? f.districtId;
  const [b, setB] = useState<string | null>(params.get("b"));
  const [bState, setBState] = useState<string | null>(null);

  useEffect(() => {
    if (!params.get("d") && f.districtId) setParams({ d: f.districtId }, { replace: true });
  }, [f.districtId, params, setParams]);

  const profile = useAnalysis(["district", ds, a, year], () => api.district(a!, { dataset: ds, year }), !!ds && !!a && !!year);
  const compare = useAnalysis(["compare", ds, a, b, year], () => api.trends({ dataset: ds, level: "district", ids: [a, b].filter(Boolean).join(","), metric: "rate" }), !!ds && !!a);
  const other = useAnalysis(["district", ds, b, year], () => api.district(b!, { dataset: ds, year }), !!ds && !!b && !!year);
  const p = profile.data?.data;

  const radar = useMemo(() => {
    if (!p) return [];
    return p.composition.slice(0, 9).map((c) => {
      const o = other.data?.data.composition.find((x) => x.category_id === c.category_id);
      return { label: c.label.replace(/ \(.*\)/, "").slice(0, 18), district: c.share, state: c.state_share, national: c.national_share, other: o?.share ?? null };
    });
  }, [p, other.data]);

  const radarKeys = [
    { key: "district", label: p?.name ?? "District" },
    ...(other.data ? [{ key: "other", label: other.data.data.name }] : []),
    { key: "state", label: `${p?.state_name ?? "State"} (state)` },
    { key: "national", label: "National" },
  ];

  const pairwise = useMemo(() => {
    if (!p || !other.data) return null;
    const va = new Map(p.composition.map((c) => [c.category_id, (c.share ?? 0) / 100]));
    const vb = new Map(other.data.data.composition.map((c) => [c.category_id, (c.share ?? 0) / 100]));
    const keys = Array.from(new Set([...va.keys(), ...vb.keys()]));
    let dot = 0, na = 0, nb = 0;
    keys.forEach((k) => { const x = va.get(k) ?? 0; const y = vb.get(k) ?? 0; dot += x * y; na += x * x; nb += y * y; });
    return dot / Math.sqrt(na * nb);
  }, [p, other.data]);

  const setA = (id: string | null) => {
    f.setDistrict(id);
    const next: Record<string, string> = {};
    if (id) next.d = id;
    if (b) next.b = b;
    setParams(next);
  };

  return (
    <div>
      <PageHeader
        eyebrow="Explore"
        title="District Comparison & Crime Fingerprint"
        description="A district's recorded-crime composition compared with its state, the nation and statistically similar districts."
        actions={<div className="w-24"><YearSelect /></div>}
      />
      <div className="flex flex-wrap items-end gap-3 border-b border-line px-6 py-3">
        <div className="w-44"><StateSelect /></div>
        <div className="w-56"><DistrictSelect value={a} onChange={setA} label="District A" /></div>
        <GitCompareArrows className="mb-2 size-4 text-muted" />
        <div className="w-44"><StateSelect label="State (B)" value={bState} onChange={setBState} /></div>
        <div className="w-56"><DistrictSelect label="District B (optional)" stateCode={bState} value={b} onChange={(v) => { setB(v); const n: Record<string, string> = {}; if (a) n.d = a; if (v) n.b = v; setParams(n); }} /></div>
      </div>

      {!a ? (
        <EmptyState className="h-96" title="Select a district" icon={<GitCompareArrows className="size-6" />}>
          Choose a district above, search with ⌘K, or click a district on any map to open its crime fingerprint.
        </EmptyState>
      ) : profile.isLoading ? (
        <LoadingBlock className="h-96" label="Building district profile" />
      ) : profile.error ? (
        <ErrorState error={profile.error} className="h-96" onRetry={profile.refetch} />
      ) : p ? (
        <div className="grid gap-4 p-6 xl:grid-cols-3">
          <Card className="px-5 py-5 xl:col-span-2">
            <Fingerprint p={p} />
          </Card>
          <Card className="flex min-h-80 flex-col overflow-hidden">
            <CardHeader eyebrow="Dashed outline = contiguous neighbours" title="Location" />
            <div className="relative flex-1">
              <GeoMap
                className="absolute inset-0"
                level="districts"
                selectedId={p.district_id}
                highlightIds={p.neighbours.map((n) => n.district_id)}
                colors={Object.fromEntries([[p.district_id, "#f2a93b"], ...p.neighbours.map((n) => [n.district_id, "rgba(59,201,176,0.30)"]), ...(b ? [[b, "#8c9cfb"]] : [])])}
                renderTooltip={(id) => <span>{id}</span>}
                onSelect={(id) => id && setA(id)}
                fitToId={p.district_id}
                interactive
              />
            </div>
          </Card>

          <Card>
            <CardHeader title="Composition radar" eyebrow="% of recorded cases" info="Category shares remove the effect of district size. The radar compares the district with its state and the national composition." />
            <div className="px-2 py-2"><CompositionRadar data={radar} keys={radarKeys} /></div>
          </Card>

          <Card>
            <CardHeader title="Rate per 100k over time" eyebrow={b ? "A vs B" : "all categories"} />
            <div className="p-3">
              {compare.error ? <ErrorState error={compare.error} /> : compare.data ? <TrendLines series={compare.data.data.series} metricLabel="per 100k" height={280} /> : <LoadingBlock />}
              {p.trend.status === "ok" && <div className="mt-2 text-[12px] text-muted">{p.name}: {p.trend.interpretation} (τ = {fmtNum(p.trend.kendall_tau, 2)}, p = {fmtNum(p.trend.p_value, 3)})</div>}
            </div>
          </Card>

          <Card>
            <CardHeader title="Most similar districts" eyebrow="cosine similarity of category shares" info={`${p.similarity_method}. 1.0 = identical composition. Similar composition does not imply similar levels or causes.`} />
            <ul className="divide-y divide-line">
              {p.similar_districts.map((s) => (
                <li key={s.district_id} className="flex items-center justify-between gap-2 px-4 py-2 text-[12.5px]">
                  <button className="text-left text-ink hover:text-accent" onClick={() => { setB(s.district_id); setBState(s.state_code); setParams({ d: a!, b: s.district_id }); }}>
                    {s.name} <span className="text-muted">· {s.state_code}</span>
                  </button>
                  <div className="flex items-center gap-2">
                    <div className="h-1.5 w-16 overflow-hidden rounded bg-panel-2"><div className="h-full bg-teal" style={{ width: `${Math.max(0, (s.cosine_similarity - 0.9) * 1000)}%` }} /></div>
                    <span className="num w-12 text-right">{s.cosine_similarity.toFixed(3)}</span>
                  </div>
                </li>
              ))}
            </ul>
            <div className="px-4 py-2 text-[11px] text-muted">Click a district to compare it as B.</div>
          </Card>

          {other.data && (
            <Card className="px-5 py-5 xl:col-span-2">
              <div className="mb-3 flex items-center gap-2">
                <Badge tone="teal">District B</Badge>
                {pairwise !== null && <span className="text-[12.5px] text-muted">Composition cosine similarity A↔B: <span className="num text-ink">{pairwise.toFixed(3)}</span></span>}
              </div>
              <Fingerprint p={other.data.data} />
            </Card>
          )}
          <Card className={other.data ? "" : "xl:col-span-3"}>
            <CardHeader title="Category rates vs state" eyebrow={`${p.year} · share difference (percentage points)`} />
            <div className="px-2 py-3">
              <HBar
                data={p.composition.slice(0, 10).map((c) => ({ label: c.label.slice(0, 22), value: (c.share ?? 0) - (c.state_share ?? 0) }))}
                formatter={(v) => `${v > 0 ? "+" : ""}${v.toFixed(1)} pp`}
              />
            </div>
            <div className="border-t border-line px-4 py-2 text-[11.5px] text-muted">
              Neighbours: {p.neighbours.map((n, i) => <span key={n.district_id}>{i ? ", " : ""}<Link className="hover:text-accent" to={`/districts?d=${n.district_id}`} onClick={() => setA(n.district_id)}>{n.name}</Link></span>)}
              <InfoTip>Queen contiguity (shared boundary or vertex) on geoBoundaries districts.</InfoTip>
            </div>
          </Card>
        </div>
      ) : null}
    </div>
  );
}
