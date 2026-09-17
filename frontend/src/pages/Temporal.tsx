import { useState } from "react";
import { Bar, BarChart, CartesianGrid, Cell, Line, LineChart, ReferenceLine, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { PageHeader } from "@/components/PageHeader";
import { CategorySelect, DistrictSelect, StateSelect } from "@/components/filters/Filters";
import { Badge, Card, CardHeader, EmptyState, ErrorState, LoadingBlock, Segmented, Stat } from "@/components/ui/primitives";
import { TrendLines } from "@/charts/Charts";
import { axisProps, tooltipStyle, useChartTheme } from "@/charts/theme";
import { useActiveDataset, useAnalysis, useSummary } from "@/hooks/queries";
import { api } from "@/services/api";
import { fmtCompact, fmtNum, fmtP, fmtPct } from "@/utils/format";

type CompareMode = "states" | "districts" | "crimes";

export default function Temporal() {
  const { dataset } = useActiveDataset();
  const ds = dataset?.dataset_id;
  const summary = useSummary(ds);
  const popOk = summary.data?.data.population_available ?? false;
  const [mode, setMode] = useState<CompareMode>("states");
  const [metric, setMetric] = useState<"count" | "rate">("rate");
  const [a, setA] = useState<string | null>("MH");
  const [b, setB] = useState<string | null>("KA");
  const [da, setDa] = useState<string | null>(null);
  const [db, setDb] = useState<string | null>(null);
  const [daState, setDaState] = useState<string | null>(null);
  const [dbState, setDbState] = useState<string | null>(null);
  const [catA, setCatA] = useState<string | null>("theft");
  const [catB, setCatB] = useState<string | null>("cyber_crime");
  const [crimeGeo, setCrimeGeo] = useState<string | null>(null);
  const [singleCat, setSingleCat] = useState<string | null>(null);
  const effMetric = popOk ? metric : "count";

  const params =
    mode === "states"
      ? { level: "state", ids: [a, b].filter(Boolean).join(","), categories: singleCat ?? "" }
      : mode === "districts"
        ? { level: "district", ids: [da, db].filter(Boolean).join(","), categories: singleCat ?? "" }
        : { level: crimeGeo ? "state" : "state", ids: crimeGeo ?? "", categories: [catA, catB].filter(Boolean).join(",") };
  const enabled = !!ds && (mode !== "districts" || !!(da || db));
  const trends = useAnalysis(["temporal-trends", ds, mode, params, effMetric], () => api.trends({ dataset: ds, ...params, metric: effMetric }), enabled);

  const [mState, setMState] = useState<string | null>(null);
  const [mCat, setMCat] = useState<string | null>(null);
  const monthly = useAnalysis(["monthly", ds, mState, mCat], () => api.monthly({ dataset: ds, state_code: mState, category: mCat }), !!ds);
  const weekday = useAnalysis(["weekday", ds, mCat], () => api.weekday({ dataset: ds, category: mCat }), !!ds);

  return (
    <div>
      <PageHeader eyebrow="Analyse" title="Temporal Analysis" description="Yearly trends with robust trend tests, monthly seasonality (STL) and day-of-week structure — each shown only when the data's temporal resolution supports it." />

      <div className="grid gap-4 p-6">
        <Card>
          <CardHeader
            eyebrow="Yearly"
            title="Compare trends"
            info="Trend tests use the Theil–Sen estimator (median of pairwise slopes) and Kendall's τ, which are robust to outliers and do not assume normality — appropriate for short annual series."
            actions={<Segmented value={mode} onChange={setMode} size="sm" options={[{ value: "states", label: "State vs State" }, { value: "districts", label: "District vs District" }, { value: "crimes", label: "Crime A vs Crime B" }]} />}
          />
          <div className="flex flex-wrap items-end gap-3 border-b border-line px-4 py-3">
            {mode === "states" && (<>
              <div className="w-48"><StateSelect label="State A" value={a} onChange={setA} /></div>
              <div className="w-48"><StateSelect label="State B" value={b} onChange={setB} /></div>
              <div className="w-56"><CategorySelect value={singleCat} onChange={setSingleCat} /></div>
            </>)}
            {mode === "districts" && (<>
              <div className="w-40"><StateSelect label="State A" value={daState} onChange={setDaState} /></div>
              <div className="w-48"><DistrictSelect label="District A" stateCode={daState} value={da} onChange={setDa} /></div>
              <div className="w-40"><StateSelect label="State B" value={dbState} onChange={setDbState} /></div>
              <div className="w-48"><DistrictSelect label="District B" stateCode={dbState} value={db} onChange={setDb} /></div>
              <div className="w-56"><CategorySelect value={singleCat} onChange={setSingleCat} /></div>
            </>)}
            {mode === "crimes" && (<>
              <div className="w-56"><CategorySelect label="Crime A" value={catA} onChange={setCatA} allowAll={false} /></div>
              <div className="w-56"><CategorySelect label="Crime B" value={catB} onChange={setCatB} allowAll={false} /></div>
              <div className="w-48"><StateSelect label="Geography" value={crimeGeo} onChange={setCrimeGeo} /></div>
            </>)}
            <Segmented label="Metric" value={effMetric} onChange={setMetric} size="sm" options={[{ value: "rate", label: "Rate /100k", disabled: !popOk }, { value: "count", label: "Count" }]} />
          </div>
          <div className="grid gap-4 p-4 lg:grid-cols-[minmax(0,1fr)_380px]">
            <div>
              {!enabled ? <EmptyState title="Select districts to compare" /> : trends.isLoading ? <LoadingBlock className="h-72" /> : trends.error ? <ErrorState error={trends.error} /> : trends.data && (
                <TrendLines series={trends.data.data.series} metricLabel={effMetric === "rate" ? "per 100k" : "cases"} height={300} />
              )}
            </div>
            <div className="overflow-x-auto">
              <table className="w-full text-[12px]">
                <thead className="text-left text-muted"><tr className="border-b border-line"><th className="py-1.5 font-medium">Series</th><th className="py-1.5 text-right font-medium">Slope/yr</th><th className="py-1.5 text-right font-medium">τ</th><th className="py-1.5 text-right font-medium">p</th><th className="py-1.5 text-right font-medium">Δ</th></tr></thead>
                <tbody>
                  {trends.data?.data.series.map((s) => (
                    <tr key={s.key} className="border-b border-line/60">
                      <td className="py-1.5 pr-2 text-ink-2">{s.name}{mode === "crimes" ? ` · ${s.category_label}` : ""}</td>
                      <td className="num py-1.5 text-right">{fmtNum(s.trend.slope_per_year, 2)}</td>
                      <td className="num py-1.5 text-right">{fmtNum(s.trend.kendall_tau, 2)}</td>
                      <td className="num py-1.5 text-right">{s.trend.p_value !== undefined && s.trend.p_value < 0.05 ? <span className="text-accent">{fmtP(s.trend.p_value)}</span> : fmtP(s.trend.p_value)}</td>
                      <td className="num py-1.5 text-right">{fmtPct(s.pct_change_first_last, 0, true)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
              <p className="mt-2 text-[11px] leading-relaxed text-muted">p &lt; 0.05 (highlighted) indicates a statistically significant monotonic trend in <i>recorded</i> values. Changes in recording practice can produce trends too.</p>
            </div>
          </div>
        </Card>

        <div className="flex flex-wrap items-end gap-3">
          <div className="w-48"><StateSelect label="Seasonality geography" value={mState} onChange={setMState} /></div>
          <div className="w-56"><CategorySelect value={mCat} onChange={setMCat} /></div>
        </div>

        <div className="grid gap-4 xl:grid-cols-2">
          <Card>
            <CardHeader eyebrow="Monthly" title="Monthly series & STL decomposition" info="STL (Seasonal-Trend decomposition using LOESS) splits the series into trend, seasonal and remainder components. Seasonal strength = max(0, 1 − Var(R)/Var(S+R))." />
            <MonthlyPanel q={monthly} />
          </Card>
          <Card>
            <CardHeader eyebrow="Seasonal index" title="Average month relative to overall mean" />
            {monthly.data?.data.status === "ok" ? <SeasonalIndex data={monthly.data.data.monthly_index ?? []} test={monthly.data.data.month_effect_test} /> : monthly.data ? <EmptyState title="Monthly resolution unavailable">{monthly.data.data.message}</EmptyState> : <LoadingBlock />}
          </Card>
          <Card className="xl:col-span-2">
            <CardHeader eyebrow="Day of week" title="Weekday distribution" info="Requires dated point records. χ² goodness-of-fit tests whether recorded incidents are uniformly spread over weekdays." />
            {weekday.isLoading ? <LoadingBlock /> : weekday.error ? <ErrorState error={weekday.error} /> : weekday.data?.data.status === "ok" ? <WeekdayPanel d={weekday.data.data} /> : <EmptyState title="Day-of-week analysis unavailable">{weekday.data?.data.message}</EmptyState>}
          </Card>
        </div>
      </div>
    </div>
  );
}

function MonthlyPanel({ q }: { q: ReturnType<typeof useAnalysis<Awaited<ReturnType<typeof api.monthly>>>> }) {
  const t = useChartTheme();
  if (q.isLoading) return <LoadingBlock />;
  if (q.error) return <ErrorState error={q.error} />;
  const d = q.data?.data;
  if (!d || d.status !== "ok") return <EmptyState title="Monthly resolution unavailable">{d?.message}</EmptyState>;
  const comps = d.stl?.components ?? [];
  const rows = (d.series ?? []).map((s, i) => ({ date: s.date, count: s.count, trend: comps[i]?.trend, seasonal: comps[i]?.seasonal }));
  return (
    <div className="p-3">
      <div className="mb-2 flex flex-wrap gap-2 px-1">
        <Badge tone="neutral">{d.n_months} months</Badge>
        {d.stl && <Badge tone="accent">seasonal strength {fmtNum(d.stl.seasonal_strength, 2)}</Badge>}
        {d.note && <span className="text-[11px] text-muted">{d.note}</span>}
      </div>
      <ResponsiveContainer width="100%" height={200}>
        <LineChart data={rows} margin={{ top: 4, right: 12, bottom: 0, left: 0 }}>
          <CartesianGrid stroke={t.grid} vertical={false} />
          <XAxis dataKey="date" {...axisProps(t)} interval={11} />
          <YAxis {...axisProps(t)} width={52} tickFormatter={(v) => fmtCompact(v)} />
          <Tooltip {...tooltipStyle(t)} />
          <Line dataKey="count" stroke={t.muted} dot={false} strokeWidth={1.2} isAnimationActive={false} name="Recorded" />
          <Line dataKey="trend" stroke={t.accent} dot={false} strokeWidth={2} isAnimationActive={false} name="STL trend" />
        </LineChart>
      </ResponsiveContainer>
      {d.stl && (
        <ResponsiveContainer width="100%" height={110}>
          <LineChart data={rows} margin={{ top: 4, right: 12, bottom: 0, left: 0 }}>
            <CartesianGrid stroke={t.grid} vertical={false} />
            <XAxis dataKey="date" {...axisProps(t)} interval={11} hide />
            <YAxis {...axisProps(t)} width={52} tickFormatter={(v) => fmtCompact(v)} />
            <ReferenceLine y={0} stroke={t.axis} />
            <Tooltip {...tooltipStyle(t)} />
            <Line dataKey="seasonal" stroke={t.teal} dot={false} strokeWidth={1.5} isAnimationActive={false} name="Seasonal" />
          </LineChart>
        </ResponsiveContainer>
      )}
    </div>
  );
}

function SeasonalIndex({ data, test }: { data: { month: string; index: number | null }[]; test?: { method: string; H: number; p_value: number } }) {
  const t = useChartTheme();
  return (
    <div className="p-3">
      <ResponsiveContainer width="100%" height={250}>
        <BarChart data={data.map((d) => ({ ...d, dev: d.index === null ? null : (d.index - 1) * 100 }))} margin={{ top: 8, right: 12, bottom: 0, left: 0 }}>
          <CartesianGrid stroke={t.grid} vertical={false} />
          <XAxis dataKey="month" {...axisProps(t)} />
          <YAxis {...axisProps(t)} width={44} tickFormatter={(v) => `${v > 0 ? "+" : ""}${v.toFixed(0)}%`} />
          <ReferenceLine y={0} stroke={t.axis} />
          <Tooltip {...tooltipStyle(t)} formatter={(v) => [fmtPct(Number(v), 1, true), "vs mean"]} />
          <Bar dataKey="dev" maxBarSize={28} isAnimationActive={false}>
            {data.map((d, i) => <Cell key={i} fill={(d.index ?? 1) >= 1 ? t.pos : t.neg} />)}
          </Bar>
        </BarChart>
      </ResponsiveContainer>
      {test && <div className="mt-2 px-1 text-[12px] text-muted">{test.method}: H = <span className="num text-ink">{fmtNum(test.H, 1)}</span>, p = <span className="num text-ink">{fmtP(test.p_value)}</span> {test.p_value < 0.05 ? "— month-of-year differences are statistically significant." : "— no significant month effect."}</div>}
    </div>
  );
}

function WeekdayPanel({ d }: { d: NonNullable<Awaited<ReturnType<typeof api.weekday>>["data"]> }) {
  const t = useChartTheme();
  return (
    <div className="grid gap-4 p-4 md:grid-cols-[minmax(0,1fr)_280px]">
      <ResponsiveContainer width="100%" height={220}>
        <BarChart data={d.counts} margin={{ top: 8, right: 12, bottom: 0, left: 0 }}>
          <CartesianGrid stroke={t.grid} vertical={false} />
          <XAxis dataKey="day" {...axisProps(t)} />
          <YAxis {...axisProps(t)} width={44} tickFormatter={(v) => `${v}%`} domain={[0, "auto"]} />
          <ReferenceLine y={100 / 7} stroke={t.axis} strokeDasharray="4 3" label={{ value: "uniform", fill: t.axis, fontSize: 10, position: "right" }} />
          <Tooltip {...tooltipStyle(t)} formatter={(v) => [fmtPct(Number(v), 2), "share"]} />
          <Bar dataKey="share" fill={t.accent} maxBarSize={40} radius={[3, 3, 0, 0]} isAnimationActive={false} />
        </BarChart>
      </ResponsiveContainer>
      <div className="flex flex-col gap-3">
        <Stat label="Point records" value={d.n?.toLocaleString("en-IN")} />
        <Stat label="χ² statistic" value={fmtNum(d.test?.chi2, 1)} sub={`p = ${fmtP(d.test?.p_value)}`} />
        <p className="text-[12px] leading-relaxed text-ink-2">{d.test?.interpretation}.</p>
      </div>
    </div>
  );
}
