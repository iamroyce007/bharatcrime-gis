import { useQuery } from "@tanstack/react-query";
import { Gavel } from "lucide-react";
import { useMemo, useState } from "react";
import { CartesianGrid, Legend, Line, LineChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { PageHeader } from "@/components/PageHeader";
import { ExportMenu } from "@/components/ExportMenu";
import { Badge, Callout, Card, CardHeader, EmptyState, ErrorState, InfoTip, LoadingBlock, Select, Stat, Warnings } from "@/components/ui/primitives";
import { axisProps, tooltipStyle, useChartTheme } from "@/charts/theme";
import { useAnalysis } from "@/hooks/queries";
import { GeoMap } from "@/maps/GeoMap";
import { ChoroplethLegend } from "@/maps/Legend";
import { api } from "@/services/api";
import { useTheme } from "@/store/theme";
import { makeColorScale, SEQUENTIAL } from "@/utils/colors";
import { fmtInt, fmtNum } from "@/utils/format";
import { cn } from "@/utils/cn";

const STAGE_LABEL: Record<string, string> = { police: "Police", court: "Courts", persons: "Persons" };

export default function JusticeOutcomes() {
  const theme = useTheme((s) => s.theme);
  const datasets = useQuery({ queryKey: ["justice-datasets"], queryFn: api.justiceDatasets, staleTime: 60_000 });
  const [dataset, setDataset] = useState<string | null>(null);
  const ds = dataset ?? datasets.data?.[0]?.dataset_id ?? null;
  const catalog = useAnalysis(["justice-catalog", ds], () => api.justiceCatalog(ds!), !!ds);
  const cat = catalog.data?.data;
  const available = useMemo(() => (cat?.rates ?? []).filter((r) => r.available), [cat]);
  const [rate, setRate] = useState<string | null>(null);
  const currentRate = rate && available.some((r) => r.id === rate) ? rate : available.find((r) => r.id === "conviction_rate")?.id ?? available[0]?.id ?? null;
  const [year, setYear] = useState<number | null>(null);
  const [category, setCategory] = useState<string | null>(null);
  const [selected, setSelected] = useState<string | null>(null);

  const rates = useAnalysis(["justice-rates", ds, currentRate, year, category], () => api.justiceRates({ dataset: ds, rate: currentRate, year, category }), !!ds && !!currentRate);
  const r = rates.data?.data;
  const trends = useAnalysis(["justice-trends", ds, currentRate, category, selected], () => api.justiceTrends({ dataset: ds, rate: currentRate, category, ids: selected ?? "" }), !!ds && !!currentRate);
  const colors = useMemo(() => {
    if (!r) return undefined;
    // a single reporting unit (or identical values) yields one break: draw it in the mid-ramp colour
    const scale = r.breaks.length >= 2 ? makeColorScale(r.breaks, theme, false) : () => SEQUENTIAL[theme][4];
    return Object.fromEntries(r.values.map((v) => [v.id, v.value === null ? null : scale(v.value)]));
  }, [r, theme]);
  const byId = useMemo(() => new Map((r?.values ?? []).map((v) => [v.id, v])), [r]);

  if (datasets.isLoading) return <LoadingBlock className="h-96" />;
  if (datasets.error) return <ErrorState error={datasets.error} className="h-96" />;
  if (!datasets.data?.length) return <NotImported />;

  const rateInfo = r?.rate ?? cat?.rates.find((x) => x.id === currentRate);
  const sel = selected ? byId.get(selected) : undefined;

  return (
    <div>
      <PageHeader
        eyebrow="Analyse · criminal justice"
        title="Arrests, Charge-sheeting & Convictions"
        description="How police and courts dispose of recorded IPC cases across States/UTs, from NCRB 'Crime in India' tables 17A (police disposal), 18A (court disposal) and 19A (persons arrested)."
        actions={<ExportMenu csvUrl={ds ? api.justiceExportUrl({ dataset: ds, year: r?.year, category }) : undefined} />}
      />
      <div className="flex flex-wrap items-end gap-3 border-b border-line px-6 py-3">
        {(datasets.data?.length ?? 0) > 1 && (
          <div className="w-72">
            <Select label="Dataset" value={ds ?? ""} onChange={(e) => { setDataset(e.target.value); setYear(null); }}>
              {datasets.data!.map((d) => <option key={d.dataset_id} value={d.dataset_id}>[{d.kind.toUpperCase()}] {d.name}</option>)}
            </Select>
          </div>
        )}
        <div className="w-24">
          <Select label="Year" value={r?.year ?? ""} onChange={(e) => setYear(Number(e.target.value))}>
            {[...(r?.years_available ?? [])].reverse().map((y) => <option key={y}>{y}</option>)}
          </Select>
        </div>
        <div className="w-52">
          <Select label="Crime head" value={category ?? ""} onChange={(e) => setCategory(e.target.value && e.target.value !== "__total__" ? e.target.value : null)}>
            {(cat?.categories ?? []).map((c) => <option key={c.id} value={c.id === "__total__" ? "" : c.id}>{c.label}</option>)}
          </Select>
        </div>
        {cat && <Badge tone={cat.provenance.kind === "official" ? "ok" : cat.provenance.kind === "demo" ? "accent" : "teal"}>{cat.provenance.kind}</Badge>}
      </div>

      <div className="grid gap-4 p-6 xl:grid-cols-[300px_minmax(0,1fr)_340px]">
        <Card className="self-start">
          <CardHeader title="Indicator" eyebrow="recomputed from NCRB counts" />
          <div className="flex flex-col py-1">
            {(cat?.rates ?? []).map((x) => (
              <button
                key={x.id}
                disabled={!x.available}
                onClick={() => { setRate(x.id); setYear(null); }}
                title={x.reason ?? x.definition}
                className={cn("flex items-start justify-between gap-2 px-4 py-2 text-left text-[13px] disabled:cursor-not-allowed disabled:opacity-40",
                  currentRate === x.id ? "bg-panel-2 text-ink" : "text-ink-2 hover:bg-panel-2/60")}
              >
                <span>{x.label}<span className="block text-[11px] text-muted">{x.unit}</span></span>
                <Badge tone={currentRate === x.id ? "accent" : "neutral"}>{STAGE_LABEL[x.stage ?? ""] ?? x.stage}</Badge>
              </button>
            ))}
          </div>
        </Card>

        <Card className="relative h-[620px] self-start overflow-hidden">
          {rates.error ? <ErrorState error={rates.error} className="h-full" /> : (
            <GeoMap
              className="absolute inset-0"
              level="states"
              colors={colors}
              selectedId={selected}
              onSelect={setSelected}
              renderTooltip={(id) => {
                const v = byId.get(id);
                return v ? (
                  <div className="flex flex-col gap-0.5">
                    <div className="font-semibold text-ink">{v.name}</div>
                    <div className="flex justify-between gap-4"><span className="text-muted">{rateInfo?.label}</span><span className="num text-accent">{v.value === null ? "no data" : fmtNum(v.value, 1)}</span></div>
                    <div className="flex justify-between gap-4"><span className="text-muted">Numerator / denominator</span><span className="num">{fmtInt(v.numerator)} / {fmtInt(v.denominator)}</span></div>
                    {v.published !== null && <div className="flex justify-between gap-4"><span className="text-muted">NCRB published</span><span className="num">{fmtNum(v.published, 1)}</span></div>}
                  </div>
                ) : <div className="text-muted">Not reported for this indicator/year</div>;
              }}
            >
              {r && r.breaks.length >= 2 && (
                <ChoroplethLegend className="absolute bottom-8 left-3" title={r.rate.label} unit={`${r.year} · ${r.rate.unit}`} breaks={r.breaks} metric="rate" diverging={false} info={r.aggregation} />
              )}
              {rates.isFetching && <div className="glass absolute right-14 top-3 px-2 py-1 text-[11px] text-muted">updating…</div>}
            </GeoMap>
          )}
        </Card>

        <div className="flex flex-col gap-4">
          <Card>
            <CardHeader title={sel ? sel.name : "India (States/UTs reported)"} eyebrow={`${r?.year ?? ""} · ${rateInfo?.label ?? ""}`} info={rateInfo?.definition} />
            {rates.isLoading ? <LoadingBlock /> : (
              <div className="grid grid-cols-2 gap-3 px-4 py-3">
                <Stat label="Rate" value={fmtNum(sel ? sel.value : r?.national?.value, 1)} sub={rateInfo?.unit} />
                <Stat label="NCRB published" value={sel ? fmtNum(sel.published, 1) : "—"} sub={sel ? "for comparison" : "per State/UT"} />
                <Stat label="Numerator" value={fmtInt(sel ? sel.numerator : r?.national?.numerator)} />
                <Stat label="Denominator" value={fmtInt(sel ? sel.denominator : r?.national?.denominator)} />
              </div>
            )}
            {rateInfo && <div className="border-t border-line px-4 py-2 text-[11.5px] leading-relaxed text-muted">{rateInfo.caveat}</div>}
          </Card>
          <Card>
            <CardHeader title="Trend" eyebrow={selected ? `India vs ${sel?.name ?? selected}` : "India — click a State/UT to compare"} />
            {trends.isLoading ? <LoadingBlock /> : trends.error ? <ErrorState error={trends.error} /> : <TrendChart data={trends.data?.data} />}
          </Card>
          {r && <Warnings items={r.warnings} />}
        </div>

        <Card className="overflow-hidden xl:col-span-2">
          <CardHeader title="State/UT table" eyebrow={`${r?.year ?? ""} · sortable descriptive values`} info="Ranking States/UTs by these rates is not a measure of the quality of policing or justice: case mix, backlog, legal procedure and recording practices differ." />
          <div className="max-h-[420px] overflow-auto">
            <table className="w-full min-w-[640px] text-[12.5px]">
              <thead className="sticky top-0 bg-panel text-left text-muted">
                <tr className="border-b border-line">
                  <th className="px-4 py-2 font-medium">State/UT</th>
                  <th className="px-3 py-2 text-right font-medium">Rate</th>
                  <th className="px-3 py-2 text-right font-medium">Numerator</th>
                  <th className="px-3 py-2 text-right font-medium">Denominator</th>
                  <th className="px-4 py-2 text-right font-medium">NCRB published <InfoTip>Rates are recomputed from counts. Differences above 0.15 pp are listed in the import report.</InfoTip></th>
                </tr>
              </thead>
              <tbody>
                {(r?.values ?? []).map((v) => (
                  <tr key={v.id} onClick={() => setSelected(v.id)} className={cn("cursor-pointer border-b border-line/60 hover:bg-panel-2", selected === v.id && "bg-panel-2")}>
                    <td className="px-4 py-1.5 text-ink">{v.name}</td>
                    <td className="num px-3 py-1.5 text-right text-accent">{fmtNum(v.value, 1)}</td>
                    <td className="num px-3 py-1.5 text-right">{fmtInt(v.numerator)}</td>
                    <td className="num px-3 py-1.5 text-right">{fmtInt(v.denominator)}</td>
                    <td className={cn("num px-4 py-1.5 text-right", v.published !== null && v.value !== null && Math.abs(v.published - v.value) > 0.15 && "text-warn")}>{fmtNum(v.published, 1)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </Card>

        <div className="flex flex-col gap-4">
          <Callout tone="accent" title="Reading these figures">{cat?.ethics_note}</Callout>
          <Card>
            <CardHeader title="Provenance" eyebrow="per imported table" />
            <div className="flex flex-col gap-1 px-4 py-3 text-[12px] text-ink-2">
              <div>{cat?.provenance.provider}</div>
              <div className="text-muted">Licence: {cat?.provenance.license ?? "—"} · imported {cat?.provenance.imported_at ? new Date(cat.provenance.imported_at).toLocaleDateString("en-IN") : "—"}</div>
              {cat?.provenance.source_url && <a className="text-accent underline" href={cat.provenance.source_url} target="_blank" rel="noreferrer">Source catalogue</a>}
              <ul className="mt-2 max-h-48 overflow-y-auto">
                {(cat?.sources ?? []).map((s, i) => (
                  <li key={i} className="flex items-center justify-between gap-2 border-t border-line/50 py-1">
                    <span className="truncate">{s.source ?? "table"}</span>
                    <span className="num shrink-0 text-muted">{s.rate_validation ? `${s.rate_validation.checked - s.rate_validation.mismatches}/${s.rate_validation.checked} rates match` : ""}</span>
                  </li>
                ))}
              </ul>
            </div>
          </Card>
        </div>
      </div>
    </div>
  );
}

function TrendChart({ data }: { data?: { rate: { unit: string }; series: { id: string; name: string; points: { year: number; value: number | null }[] }[] } }) {
  const t = useChartTheme();
  if (!data || !data.series.some((s) => s.points.length)) return <EmptyState title="No trend data" />;
  const years = Array.from(new Set(data.series.flatMap((s) => s.points.map((p) => p.year)))).sort();
  const rows = years.map((year) => Object.fromEntries([["year", year], ...data.series.map((s) => [s.id, s.points.find((p) => p.year === year)?.value ?? null])]));
  return (
    <div className="p-2">
      <ResponsiveContainer width="100%" height={200}>
        <LineChart data={rows} margin={{ top: 8, right: 12, bottom: 0, left: 0 }}>
          <CartesianGrid stroke={t.grid} vertical={false} />
          <XAxis dataKey="year" {...axisProps(t)} />
          <YAxis {...axisProps(t)} width={40} tickFormatter={(v) => fmtNum(v, 0)} />
          <Tooltip {...tooltipStyle(t)} formatter={(v, n) => [fmtNum(Number(v), 1), data.series.find((s) => s.id === n)?.name ?? String(n)]} />
          <Legend formatter={(id) => <span style={{ color: t.text, fontSize: 11.5 }}>{data.series.find((s) => s.id === id)?.name}</span>} />
          {data.series.map((s, i) => <Line key={s.id} dataKey={s.id} stroke={t.series[i]} strokeWidth={2} dot={{ r: 2.5 }} connectNulls={false} isAnimationActive={false} />)}
        </LineChart>
      </ResponsiveContainer>
    </div>
  );
}

function NotImported() {
  return (
    <div>
      <PageHeader eyebrow="Analyse · criminal justice" title="Arrests, Charge-sheeting & Convictions" description="Official NCRB State/UT tables on police disposal, court disposal and persons arrested." />
      <div className="mx-auto max-w-3xl p-6">
        <Card>
          <EmptyState icon={<Gavel className="size-6" />} title="No official justice-outcome tables imported yet">
            This page only shows official NCRB figures — no synthetic values. Import them in three steps:
          </EmptyState>
          <ol className="flex list-decimal flex-col gap-2 px-10 pb-6 text-[13px] text-ink-2">
            <li><code className="num">python scripts/ingestion/fetch_ncrb_tables.py --set justice</code> — downloads tables 17A.2, 18A.2 and 19A.6 straight from <a className="text-accent underline" href="https://www.ncrb.gov.in/crime-in-india-table-content.html" target="_blank" rel="noreferrer">ncrb.gov.in</a>. No API key, about 60 KB.</li>
            <li><code className="num">python scripts/ingestion/import_ncrb_justice.py</code> — validates, recomputes every rate against NCRB's published value and creates the official dataset.</li>
            <li>Restart the API.</li>
          </ol>
          <div className="border-t border-line px-6 py-3 text-[12px] text-muted">NCRB publishes each table as an .xlsx file, so nothing here needs a registered key. You can also drop the files into <code className="num">data/raw/ncrb/&lt;year&gt;/</code> yourself — the importer detects the table type from the columns.</div>
        </Card>
      </div>
    </div>
  );
}
