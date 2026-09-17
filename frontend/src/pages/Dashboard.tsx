import { ArrowUpRight, Layers, MapPinned, Shapes, CalendarRange, FileBarChart } from "lucide-react";
import { useNavigate, Link } from "react-router-dom";
import { Card, CardHeader, ErrorState, LoadingBlock, Skeleton, Warnings, Badge } from "@/components/ui/primitives";
import { CategorySelect, LevelToggle, MetricToggle, RawCountNotice, YearSelect } from "@/components/filters/Filters";
import { HBar, Sparkline } from "@/charts/Charts";
import { useActiveDataset, useYears } from "@/hooks/queries";
import { GeoMap } from "@/maps/GeoMap";
import { ChoroplethLegend } from "@/maps/Legend";
import { ChoroplethTooltip, useChoropleth, useChoroplethColors, useValueIndex } from "@/maps/useChoropleth";
import { useFilters } from "@/store/filters";
import { fmtCompact, fmtInt, fmtPct } from "@/utils/format";

function StatCard({ label, value, sub, icon: Icon, loading }: { label: string; value: string; sub?: string; icon: typeof Layers; loading?: boolean }) {
  return (
    <Card className="fade-in flex items-start justify-between gap-3 px-4 py-3.5">
      <div className="min-w-0">
        <div className="eyebrow">{label}</div>
        {loading ? <Skeleton className="mt-2 h-6 w-24" /> : <div className="num mt-1 text-[22px] font-semibold leading-tight text-ink">{value}</div>}
        {sub && <div className="mt-0.5 truncate text-[11.5px] text-muted">{sub}</div>}
      </div>
      <Icon className="size-4 shrink-0 text-muted" />
    </Card>
  );
}

export default function Dashboard() {
  const navigate = useNavigate();
  const { dataset, isLoading: dsLoading, error: dsError } = useActiveDataset();
  const { year, summary } = useYears();
  const { category, metric, level, setDistrict } = useFilters();
  const choro = useChoropleth({ dataset: dataset?.dataset_id, year, category, metric, level });
  const colors = useChoroplethColors(choro.data?.data);
  const index = useValueIndex(choro.data?.data);
  const s = summary.data?.data;
  const series = s?.national_series ?? [];
  const last = series[series.length - 1];
  const prev = series[series.length - 2];
  const change = last && prev ? ((last.count - prev.count) / prev.count) * 100 : null;

  if (dsError) return <ErrorState error={dsError} className="h-96" />;
  if (!dsLoading && !dataset)
    return (
      <div className="p-10">
        <Card className="p-8">
          <h2 className="text-lg font-semibold">No datasets imported</h2>
          <p className="mt-2 text-sm text-muted">Run <code className="num">python scripts/processing/generate_demo_data.py</code> for the labelled demo dataset, or import NCRB tables with <code className="num">scripts/ingestion/import_ncrb.py</code>.</p>
        </Card>
      </div>
    );

  const top = (s?.latest_year_by_category ?? []).slice(0, 8);
  const totalLatest = s?.latest_year_cases ?? 0;

  return (
    <div className="flex flex-col gap-4 p-4 md:p-6">
      <div className="flex flex-wrap items-end justify-between gap-3">
        <div>
          <div className="eyebrow">National overview · {dataset?.kind === "demo" ? "demo dataset" : dataset?.provider}</div>
          <h1 className="text-[22px] font-semibold tracking-tight">Reported crime across India</h1>
        </div>
        <div className="flex items-center gap-2 text-xs text-muted">
          {s && <Badge tone="neutral">{s.years_available[0]}–{s.years_available[s.years_available.length - 1]}</Badge>}
          {s && !s.population_available && <Badge tone="warn">rates disabled</Badge>}
        </div>
      </div>

      <div className="grid grid-cols-2 gap-3 md:grid-cols-3 xl:grid-cols-5">
        <StatCard label="Total reported cases" icon={FileBarChart} loading={!s} value={fmtCompact(s?.total_reported_cases)} sub={s ? `${fmtInt(s.total_reported_cases)} across all years` : undefined} />
        <StatCard label="States / UTs covered" icon={MapPinned} loading={!s} value={String(s?.states_covered ?? "")} sub="of 36" />
        <StatCard label="Districts covered" icon={Layers} loading={!s} value={String(s?.districts_covered ?? "")} sub="mapped to boundaries" />
        <StatCard label="Crime categories" icon={Shapes} loading={!s} value={String(s?.crime_categories ?? "")} sub="NCRB-aligned taxonomy" />
        <StatCard label="Years available" icon={CalendarRange} loading={!s} value={String(s?.years_available.length ?? "")} sub={s ? `${s.years_available[0]} – ${s.latest_year}` : undefined} />
      </div>

      <div className="grid gap-4 xl:grid-cols-[minmax(0,1fr)_340px]">
        <Card className="flex h-[640px] flex-col self-start overflow-hidden">
          <div className="flex flex-wrap items-end gap-3 border-b border-line px-4 py-3">
            <div className="w-24"><YearSelect /></div>
            <div className="w-56"><CategorySelect /></div>
            <MetricToggle />
            <LevelToggle />
            <div className="ml-auto flex items-center gap-2">
              <RawCountNotice />
              <Link to="/map" className="inline-flex items-center gap-1 text-[12.5px] text-ink-2 hover:text-accent">Open full GIS view <ArrowUpRight className="size-3.5" /></Link>
            </div>
          </div>
          <div className="relative flex-1">
            <GeoMap
              key={level}
              className="absolute inset-0"
              level={level === "district" ? "districts" : "states"}
              colors={colors}
              renderTooltip={(id) => <ChoroplethTooltip id={id} data={choro.data?.data} index={index} />}
              onSelect={(id) => {
                if (!id) return;
                if (level === "district") {
                  setDistrict(id, id.split("-")[0]);
                  navigate(`/districts?d=${id}`);
                } else {
                  useFilters.getState().setState(id);
                  navigate("/explorer");
                }
              }}
            >
              {choro.data && (
                <ChoroplethLegend
                  className="absolute bottom-3 left-3"
                  title={choro.data.data.metric_info.label}
                  unit={`${choro.data.data.year} · ${choro.data.data.category === "all" ? "all categories" : choro.data.data.category.replace(/_/g, " ")} · quantile classes`}
                  breaks={choro.data.data.breaks}
                  metric={metric}
                  diverging={choro.data.data.diverging}
                  info="Classes are quantiles of the displayed values. Hatched areas have no value — typically a missing population denominator — and are never shown as zero."
                />
              )}
              {choro.isFetching && <div className="glass absolute right-14 top-3 px-2 py-1 text-[11px] text-muted">updating…</div>}
              {choro.error && (
                <div className="glass absolute left-1/2 top-4 w-96 -translate-x-1/2">
                  <ErrorState error={choro.error} className="min-h-0 py-3" />
                </div>
              )}
            </GeoMap>
          </div>
          {choro.data && choro.data.warnings.length > 0 && (
            <div className="border-t border-line p-3">
              <Warnings items={choro.data.warnings} />
            </div>
          )}
        </Card>

        <div className="flex flex-col gap-4">
          <Card>
            <CardHeader eyebrow="All covered units" title="National series" />
            <div className="px-4 pb-3 pt-3">
              {!s ? (
                <LoadingBlock />
              ) : (
                <>
                  <div className="flex items-baseline justify-between">
                    <div className="num text-2xl font-semibold">{fmtCompact(last?.count)}</div>
                    <div className={`num text-sm ${change !== null && change > 0 ? "text-danger" : "text-ok"}`}>{fmtPct(change, 1, true)} vs {prev?.year}</div>
                  </div>
                  <div className="text-[11.5px] text-muted">reported cases in {last?.year}</div>
                  <div className="mt-2">
                    <Sparkline data={series} height={80} />
                  </div>
                </>
              )}
            </div>
          </Card>
          <Card className="flex-1">
            <CardHeader eyebrow={`${s?.latest_year ?? ""} · share of recorded cases`} title="Category composition" info="Shares of recorded cases by category. Composition reflects both incidence and differences in reporting across crime types." />
            <div className="px-2 py-3">
              {!s ? <LoadingBlock /> : <HBar data={top.map((c) => ({ label: c.label, value: (c.count / totalLatest) * 100 }))} />}
            </div>
          </Card>
          <Card className="px-4 py-3 text-[12px] leading-relaxed text-muted">
            Choropleths show <span className="text-ink-2">recorded</span> incidents. Differences between areas can reflect reporting and recording practices as well as incidence.{" "}
            <Link className="text-ink-2 underline underline-offset-2 hover:text-accent" to="/methodology#ethics">Read limitations</Link>.
          </Card>
        </div>
      </div>
    </div>
  );
}
