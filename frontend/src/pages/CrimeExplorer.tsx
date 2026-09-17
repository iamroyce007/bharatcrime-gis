import { ArrowDown, ArrowUp, ArrowUpDown } from "lucide-react";
import { useEffect, useMemo, useRef, useState } from "react";
import { Link } from "react-router-dom";
import { PageHeader } from "@/components/PageHeader";
import { ExportMenu } from "@/components/ExportMenu";
import { CategorySelect, DistrictSelect, StateSelect } from "@/components/filters/Filters";
import { Badge, Button, Card, CardHeader, ErrorState, LoadingBlock, Select, Stat, Warnings } from "@/components/ui/primitives";
import { HBar, TrendLines, YearBars } from "@/charts/Charts";
import { useActiveDataset, useAnalysis, useStates, useYears } from "@/hooks/queries";
import { GeoMap, type GeoMapHandle } from "@/maps/GeoMap";
import { ChoroplethLegend } from "@/maps/Legend";
import { ChoroplethTooltip, useChoropleth, useChoroplethColors, useValueIndex } from "@/maps/useChoropleth";
import { api } from "@/services/api";
import { useFilters } from "@/store/filters";
import { buildPdfReport, imageSize, nodeToPng } from "@/utils/export";
import { fmtCompact, fmtInt, fmtNum, fmtPct, fmtPopulation } from "@/utils/format";

type SortKey = "name" | "count" | "rate" | "yoy" | "share" | "density" | "population";

export default function CrimeExplorer() {
  const { dataset } = useActiveDataset();
  const { years, year } = useYears();
  const f = useFilters();
  const { data: states } = useStates();
  const ds = dataset?.dataset_id;
  const yf = f.yearFrom && years.includes(f.yearFrom) ? f.yearFrom : years[0];
  const yt = f.yearTo && years.includes(f.yearTo) ? f.yearTo : years[years.length - 1];

  const geoLevel = f.districtId ? "district" : f.stateCode ? "state" : null;
  const geoId = f.districtId ?? f.stateCode ?? null;
  const geoName = f.districtId ? f.districtId : f.stateCode ? states?.find((s) => s.id === f.stateCode)?.name ?? f.stateCode : "India";
  const popOk = dataset ? true : true;

  const trend = useAnalysis(
    ["trends", ds, geoLevel, geoId, f.category, yf, yt],
    () => api.trends({ dataset: ds, level: geoLevel ?? "state", ids: geoId ?? "", categories: f.category ?? "", year_from: yf, year_to: yt, metric: "count" }),
    !!ds && !!yf,
  );
  const trendRate = useAnalysis(
    ["trends-rate", ds, geoLevel, geoId, f.category, yf, yt],
    () => api.trends({ dataset: ds, level: geoLevel ?? "state", ids: geoId ?? "", categories: f.category ?? "", year_from: yf, year_to: yt, metric: "rate" }),
    !!ds && !!yf && popOk,
  );
  const dist = useAnalysis(
    ["distribution", ds, geoLevel, geoId, yf, yt],
    () => api.distribution({ dataset: ds, level: geoLevel ?? undefined, id: geoId ?? undefined, year_from: yf, year_to: yt }),
    !!ds && !!yf,
  );
  const mapLevel = f.stateCode ? "district" : "state";
  const choro = useChoropleth({ dataset: ds, year: yt ?? year, category: f.category, metric: "rate", level: mapLevel, stateCode: f.stateCode });
  const colors = useChoroplethColors(choro.data?.data);
  const index = useValueIndex(choro.data?.data);

  const [sort, setSort] = useState<SortKey>("rate");
  const [order, setOrder] = useState<"asc" | "desc">("desc");
  const [page, setPage] = useState(1);
  useEffect(() => setPage(1), [f.stateCode, f.category, yt, sort, order]);
  const ranking = useAnalysis(
    ["ranking", ds, yt, f.category, f.stateCode, sort, order, page],
    () => api.ranking({ dataset: ds, year: yt, category: f.category, level: "district", state_code: f.stateCode, sort, order, page, page_size: 15 }),
    !!ds && !!yt,
  );

  const series = trend.data?.data.series[0];
  const rateSeries = trendRate.data?.data.series[0];
  const first = series?.points[0];
  const last = series?.points[series.points.length - 1];
  const lastRate = rateSeries?.points[rateSeries.points.length - 1]?.value ?? null;
  const mapRef = useRef<GeoMapHandle>(null);
  const trendNode = useRef<HTMLDivElement>(null);
  const distNode = useRef<HTMLDivElement>(null);

  const catLabel = f.category ? f.category.replace(/_/g, " ") : "All categories";
  const distRows = useMemo(() => (dist.data?.data.categories ?? []).map((c) => ({ label: c.label, value: c.share })), [dist.data]);

  async function exportPdf() {
    const shots = await Promise.all([trendNode.current, distNode.current].map((n) => (n ? nodeToPng(n) : Promise.resolve(null))));
    const mapPng = mapRef.current?.toDataURL() ?? null;
    const withSize = async (u: string | null) => (u ? { dataUrl: u, ...(await imageSize(u)) } : null);
    await buildPdfReport({
      title: `Crime-pattern profile — ${geoName}`,
      dataset: trend.data!.dataset,
      geography: String(geoName),
      crimeType: catLabel,
      timeRange: `${yf}–${yt}`,
      metric: "Reported cases and cases per 100,000 population",
      sections: [
        { heading: "Summary", body: [
          `Reported incidents ${yf}: ${fmtInt(first?.count)}; ${yt}: ${fmtInt(last?.count)} (${fmtPct(series?.pct_change_first_last, 1, true)}).`,
          `Rate per 100,000 in ${yt}: ${fmtNum(lastRate, 1)}.`,
          series?.trend.status === "ok" ? `Trend: ${series.trend.interpretation} (Theil–Sen slope ${fmtNum(series.trend.slope_per_year, 1)}/yr, Kendall τ p = ${fmtNum(series.trend.p_value, 3)}).` : "Trend test: insufficient data.",
        ] },
        { heading: "Trend", image: await withSize(shots[0]) },
        { heading: "Crime-category breakdown", image: await withSize(shots[1]) },
        { heading: `Geographic distribution (${yt}, rate per 100k)`, image: await withSize(mapPng) },
      ],
      sourceLines: [`${dataset?.name} — ${dataset?.provider ?? ""}`],
    });
  }

  const toggleSort = (k: SortKey) => {
    if (sort === k) setOrder(order === "desc" ? "asc" : "desc");
    else {
      setSort(k);
      setOrder(k === "name" ? "asc" : "desc");
    }
  };

  return (
    <div>
      <PageHeader
        eyebrow="Explore"
        title="Crime Explorer"
        description="Trends, composition and geographic distribution of recorded incidents for any geography and time window."
        actions={<ExportMenu csvUrl={ds ? api.exportUrl("csv", { dataset: ds, year: yt, category: f.category, state_code: f.stateCode }) : undefined} onPdf={trend.data ? exportPdf : undefined} />}
      />
      <div className="sticky top-0 z-10 flex flex-wrap items-end gap-3 border-b border-line bg-bg/90 px-6 py-3 backdrop-blur">
        <div className="w-56"><CategorySelect /></div>
        <div className="w-48"><StateSelect /></div>
        <div className="w-52"><DistrictSelect /></div>
        <div className="w-24">
          <Select label="From" value={yf ?? ""} onChange={(e) => f.setYearRange(Number(e.target.value), yt)}>
            {years.filter((y) => !yt || y < yt).map((y) => <option key={y}>{y}</option>)}
          </Select>
        </div>
        <div className="w-24">
          <Select label="To" value={yt ?? ""} onChange={(e) => f.setYearRange(yf, Number(e.target.value))}>
            {years.filter((y) => !yf || y > yf).map((y) => <option key={y}>{y}</option>)}
          </Select>
        </div>
        {(f.stateCode || f.districtId) && <Button size="sm" variant="ghost" onClick={() => { f.setState(null); f.setDistrict(null); }}>Reset geography</Button>}
      </div>

      <div className="grid gap-4 p-6 xl:grid-cols-3">
        <Card className="grid grid-cols-2 gap-4 px-4 py-4 md:grid-cols-4 xl:col-span-3">
          <Stat label="Geography" value={<span className="font-sans">{f.districtId ? <Link className="hover:text-accent" to={`/districts?d=${f.districtId}`}>{f.districtId}</Link> : geoName}</span>} sub={catLabel} />
          <Stat label={`Reported incidents ${yt ?? ""}`} value={fmtInt(last?.count)} sub={`${yf}: ${fmtInt(first?.count)}`} />
          <Stat label={`Change ${yf}→${yt}`} value={<span className={series?.pct_change_first_last && series.pct_change_first_last > 0 ? "text-danger" : "text-ok"}>{fmtPct(series?.pct_change_first_last, 1, true)}</span>} sub="in recorded counts" />
          <Stat label="Rate per 100k" value={fmtNum(lastRate, 1)} sub={lastRate === null ? "population denominator unavailable" : `${yt}, population-normalised`} info="Cases per 100,000 population. Only computed where every included district has a population denominator." />
        </Card>

        <Card className="xl:col-span-2">
          <CardHeader
            eyebrow={`${yf}–${yt}`}
            title={`Reported incidents — ${geoName}`}
            info="Theil–Sen slope with Kendall's τ: a robust, non-parametric test for a monotonic trend in short annual series."
            actions={series?.trend.status === "ok" && <Badge tone={series.trend.p_value! < 0.05 ? "accent" : "neutral"}>{series.trend.interpretation}</Badge>}
          />
          <div ref={trendNode} className="grid gap-2 p-3 lg:grid-cols-2">
            {trend.isLoading ? <LoadingBlock /> : trend.error ? <ErrorState error={trend.error} onRetry={trend.refetch} /> : (
              <>
                <div>
                  <div className="eyebrow px-2 pb-1">Trend line · rate per 100k</div>
                  {trendRate.error ? <ErrorState error={trendRate.error} /> : rateSeries ? <TrendLines series={[rateSeries]} metricLabel="per 100k" height={220} /> : <LoadingBlock />}
                </div>
                <div>
                  <div className="eyebrow px-2 pb-1">Recorded counts by year</div>
                  <YearBars data={(series?.points ?? []).map((p) => ({ year: p.year, value: p.count }))} height={220} />
                </div>
              </>
            )}
          </div>
          {series?.trend.status === "ok" && (
            <div className="grid grid-cols-3 gap-3 border-t border-line px-4 py-3 text-[12px]">
              <div><span className="text-muted">Slope</span> <span className="num text-ink">{fmtNum(series.trend.slope_per_year, 1)}/yr</span></div>
              <div><span className="text-muted">95% CI</span> <span className="num text-ink">[{fmtNum(series.trend.slope_ci95?.[0], 1)}, {fmtNum(series.trend.slope_ci95?.[1], 1)}]</span></div>
              <div><span className="text-muted">Kendall τ</span> <span className="num text-ink">{fmtNum(series.trend.kendall_tau, 2)} (p={fmtNum(series.trend.p_value, 3)})</span></div>
            </div>
          )}
        </Card>

        <Card>
          <CardHeader eyebrow={`${yf}–${yt} · ${fmtCompact(dist.data?.data.total)} cases`} title="Crime-category breakdown" />
          <div ref={distNode} className="px-2 py-3">
            {dist.isLoading ? <LoadingBlock /> : dist.error ? <ErrorState error={dist.error} /> : <HBar data={distRows} />}
          </div>
        </Card>

        <Card className="flex min-h-[420px] flex-col overflow-hidden xl:col-span-2">
          <CardHeader eyebrow={`${yt} · cases per 100k`} title={`Geographic distribution — ${f.stateCode ? "districts of " + geoName : "states & UTs"}`} />
          <div className="relative flex-1">
            <GeoMap
              key={`${mapLevel}-${f.stateCode}`}
              ref={mapRef}
              className="absolute inset-0"
              level={mapLevel === "district" ? "districts" : "states"}
              colors={colors}
              selectedId={f.districtId ?? (mapLevel === "state" ? f.stateCode : null)}
              renderTooltip={(id) => <ChoroplethTooltip id={id} data={choro.data?.data} index={index} />}
              onSelect={(id) => { if (!id) return; if (mapLevel === "state") f.setState(id); else f.setDistrict(id); }}
              fitBbox={null}
            >
              {choro.data && <ChoroplethLegend className="absolute bottom-3 left-3" title="Rate per 100k" breaks={choro.data.data.breaks} metric="rate" diverging={false} />}
            </GeoMap>
          </div>
          {choro.data?.warnings.length ? <div className="border-t border-line p-3"><Warnings items={choro.data.warnings} /></div> : null}
        </Card>

        <Card className="overflow-hidden">
          <CardHeader eyebrow="Per category, per year" title="Population-normalised rates" info="Mean annual rate per 100,000 population over the selected window." />
          <div className="max-h-[420px] overflow-y-auto">
            <table className="w-full text-[12.5px]">
              <thead className="sticky top-0 bg-panel text-left text-muted">
                <tr><th className="px-4 py-2 font-medium">Category</th><th className="px-2 py-2 text-right font-medium">Share</th><th className="px-4 py-2 text-right font-medium">/100k/yr</th></tr>
              </thead>
              <tbody>
                {(dist.data?.data.categories ?? []).map((c) => (
                  <tr key={c.category_id} className="border-t border-line">
                    <td className="px-4 py-1.5 text-ink-2">{c.label}</td>
                    <td className="num px-2 py-1.5 text-right">{fmtPct(c.share, 1)}</td>
                    <td className="num px-4 py-1.5 text-right">{fmtNum(c.rate_per_100k_per_year, 2)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </Card>

        <Card className="overflow-hidden xl:col-span-3">
          <CardHeader
            eyebrow={`${yt} · ${f.stateCode ? geoName : "all states"} · ${catLabel}`}
            title="District table"
            info="A descriptive, sortable table. Sorting by a column is not an overall assessment of any district: counts and rates depend on reporting practices and denominators."
            actions={<span className="text-[11.5px] text-muted">{ranking.data ? `${fmtInt(ranking.data.data.total)} districts` : ""}</span>}
          />
          <div className="overflow-x-auto">
            <table className="w-full min-w-[760px] text-[12.5px]">
              <thead className="text-left text-muted">
                <tr className="border-b border-line">
                  {([["name", "District"], ["population", "Population"], ["count", "Cases"], ["rate", "Rate /100k"], ["yoy", "YoY"], ["share", "Category share"], ["density", "Per 1,000 km²"]] as [SortKey, string][]).map(([k, label]) => (
                    <th key={k} className={`px-4 py-2 font-medium ${k === "name" ? "" : "text-right"}`}>
                      <button onClick={() => toggleSort(k)} className="inline-flex items-center gap-1 hover:text-ink" aria-label={`Sort by ${label}`}>
                        {label}
                        {sort === k ? (order === "desc" ? <ArrowDown className="size-3 text-accent" /> : <ArrowUp className="size-3 text-accent" />) : <ArrowUpDown className="size-3 opacity-40" />}
                      </button>
                    </th>
                  ))}
                </tr>
              </thead>
              <tbody>
                {ranking.isLoading && <tr><td colSpan={7}><LoadingBlock /></td></tr>}
                {ranking.error && <tr><td colSpan={7}><ErrorState error={ranking.error} /></td></tr>}
                {ranking.data?.data.rows.map((r) => (
                  <tr key={r.id} className="border-b border-line/60 hover:bg-panel-2">
                    <td className="px-4 py-1.5"><Link to={`/districts?d=${r.id}`} className="text-ink hover:text-accent">{r.name}</Link> <span className="text-muted">· {r.state_code}</span></td>
                    <td className="num px-4 py-1.5 text-right text-ink-2">{fmtPopulation(r.population)}</td>
                    <td className="num px-4 py-1.5 text-right">{fmtInt(r.count)}</td>
                    <td className="num px-4 py-1.5 text-right">{r.rate === null ? <span className="text-muted">n/a</span> : fmtNum(r.rate, 1)}</td>
                    <td className={`num px-4 py-1.5 text-right ${r.yoy !== null && r.yoy > 0 ? "text-danger" : "text-ok"}`}>{fmtPct(r.yoy, 1, true)}</td>
                    <td className="num px-4 py-1.5 text-right">{fmtPct(r.share, 1)}</td>
                    <td className="num px-4 py-1.5 text-right">{fmtNum(r.density, 1)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          <div className="flex items-center justify-between border-t border-line px-4 py-2 text-[12px] text-muted">
            <span>{ranking.data?.data.note}</span>
            <div className="flex items-center gap-2">
              <Button size="sm" variant="ghost" disabled={page <= 1} onClick={() => setPage(page - 1)}>Prev</Button>
              <span className="num">{page} / {Math.max(1, Math.ceil((ranking.data?.data.total ?? 0) / 15))}</span>
              <Button size="sm" variant="ghost" disabled={page >= Math.ceil((ranking.data?.data.total ?? 0) / 15)} onClick={() => setPage(page + 1)}>Next</Button>
            </div>
          </div>
        </Card>
      </div>
    </div>
  );
}
