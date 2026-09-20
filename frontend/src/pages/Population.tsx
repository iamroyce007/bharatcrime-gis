import { useQuery } from "@tanstack/react-query";
import { Users } from "lucide-react";
import { useMemo, useState } from "react";
import { ExportMenu } from "@/components/ExportMenu";
import { PageHeader } from "@/components/PageHeader";
import { Badge, Callout, Card, CardHeader, EmptyState, ErrorState, InfoTip, LoadingBlock, Segmented, Select, Stat, Warnings } from "@/components/ui/primitives";
import { GeoMap } from "@/maps/GeoMap";
import { ChoroplethLegend } from "@/maps/Legend";
import { api } from "@/services/api";
import { useTheme } from "@/store/theme";
import type { Level, PopulationIndicatorInfo } from "@/types/api";
import { makeColorScale, SEQUENTIAL } from "@/utils/colors";
import { cn } from "@/utils/cn";
import { fmtInt, fmtLakh, fmtNum, fmtPopulation } from "@/utils/format";

function fmtValue(ind: PopulationIndicatorInfo | undefined, v: number | null | undefined): string {
  if (v === null || v === undefined || Number.isNaN(v)) return "—";
  if (!ind) return fmtNum(v, 1);
  if (ind.unit === "people" && v >= 1e5) return fmtPopulation(v);
  if (ind.unit === "%") return `${fmtNum(v, ind.decimals)}%`;
  return fmtNum(v, ind.decimals);
}

export default function Population() {
  const theme = useTheme((s) => s.theme);
  const catalog = useQuery({ queryKey: ["population-catalog"], queryFn: api.populationCatalog, staleTime: 300_000, retry: false });
  const cat = catalog.data;
  const [level, setLevel] = useState<Level>("state");
  const [indicatorId, setIndicatorId] = useState("persons");
  const [year, setYear] = useState<number | null>(null);
  const [selected, setSelected] = useState<string | null>(null);

  const forLevel = useMemo(
    () => (cat?.indicators ?? []).filter((i) => i.levels.includes(level === "state" ? "s" : "d")),
    [cat, level],
  );
  const current = forLevel.some((i) => i.id === indicatorId) ? indicatorId : forLevel[0]?.id ?? "persons";
  const activeYear = year ?? cat?.current_year ?? null;

  const data = useQuery({
    queryKey: ["population-indicator", current, level, activeYear],
    queryFn: () => api.populationIndicator({ indicator: current, level, year: activeYear }),
    enabled: !!cat,
  });
  const d = data.data;
  const ind = d?.indicator ?? forLevel.find((i) => i.id === current);

  const profile = useQuery({
    queryKey: ["population-profile", selected, activeYear],
    queryFn: () => api.populationProfile(selected!, { year: activeYear }),
    enabled: !!selected,
  });

  const colors = useMemo(() => {
    if (!d) return undefined;
    const scale = d.breaks.length >= 2 ? makeColorScale(d.breaks, theme, false) : () => SEQUENTIAL[theme][4];
    return Object.fromEntries(d.values.map((v) => [v.id, v.value === null ? null : scale(v.value)]));
  }, [d, theme]);
  const byId = useMemo(() => new Map((d?.values ?? []).map((v) => [v.id, v])), [d]);

  if (catalog.isLoading) return <LoadingBlock className="h-96" />;
  if (catalog.error) return <NotBuilt />;

  const sel = selected ? byId.get(selected) : undefined;
  const ranked = [...(d?.values ?? [])].filter((v) => v.value !== null).sort((a, b) => b.value! - a.value!);
  // a total only means something for counts; for a rate or a share the median is the honest headline
  const hasTotal = d?.summary.total !== null && d?.summary.total !== undefined;
  const headline = sel ? sel.value : hasTotal ? d!.summary.total : d?.summary.median ?? null;
  const headlineKind = hasTotal ? "total" : "median";

  return (
    <div>
      <PageHeader
        eyebrow="Explore · population"
        title="Population & Density"
        description="How many people live where, from the official projections the Registrar General and NCRB use between censuses, with Census 2011 district detail. Population is context and a rate denominator — not a crime measure."
        actions={<ExportMenu csvUrl={api.populationExportUrl({ level, year: activeYear })} />}
      />

      <div className="flex flex-wrap items-end gap-3 border-b border-line px-6 py-3">
        <Segmented
          label="Level"
          value={level}
          onChange={(v) => { setLevel(v); setSelected(null); }}
          options={[{ value: "state", label: "States/UTs" }, { value: "district", label: "Districts" }]}
        />
        <div className="w-28">
          <Select label="Year" value={activeYear ?? ""} onChange={(e) => setYear(Number(e.target.value))} disabled={level === "district" && !ind?.estimated}>
            {[...(cat?.years ?? [])].reverse().map((y) => <option key={y}>{y}</option>)}
          </Select>
        </div>
        {d && <Badge tone={d.as_of === "2011" ? "teal" : "accent"}>{d.basis}</Badge>}
        {ind?.estimated && <Badge tone="warn">estimated</Badge>}
        {level === "district" && !ind?.estimated && (
          <span className="text-[11.5px] text-muted">District detail is enumerated: it is fixed at Census 2011.</span>
        )}
      </div>

      <div className="grid gap-4 p-6 xl:grid-cols-[286px_minmax(0,1fr)_330px]">
        <Card className="self-start">
          <CardHeader title="Indicator" eyebrow={level === "state" ? "official projection" : ind?.estimated ? "derived from Census 2011" : "Census of India 2011"} />
          <div className="flex flex-col py-1">
            {forLevel.map((i) => (
              <button
                key={i.id}
                onClick={() => setIndicatorId(i.id)}
                title={i.description}
                className={cn("flex items-start justify-between gap-2 px-4 py-2 text-left text-[13px]",
                  current === i.id ? "bg-panel-2 text-ink" : "text-ink-2 hover:bg-panel-2/60")}
              >
                <span>{i.label}<span className="block text-[11px] text-muted">{i.unit}</span></span>
                {i.estimated && <Badge tone={current === i.id ? "warn" : "neutral"}>est.</Badge>}
              </button>
            ))}
          </div>
        </Card>

        <Card className="relative h-[620px] self-start overflow-hidden">
          {data.error ? <ErrorState error={data.error} className="h-full" /> : (
            <GeoMap
              className="absolute inset-0"
              level={level === "state" ? "states" : "districts"}
              colors={colors}
              selectedId={selected}
              onSelect={setSelected}
              renderTooltip={(id) => {
                const v = byId.get(id);
                if (!v) return <div className="text-muted">No Census 2011 figure for this area</div>;
                return (
                  <div className="flex flex-col gap-0.5">
                    <div className="font-semibold text-ink">{v.name}</div>
                    <div className="flex justify-between gap-4"><span className="text-muted">{ind?.label}</span><span className="num text-accent">{fmtValue(ind, v.value)}</span></div>
                    {ind?.unit === "people" && v.value !== null && (
                      <div className="flex justify-between gap-4"><span className="text-muted">Exactly</span><span className="num">{fmtInt(v.value)} · {fmtLakh(v.value)}</span></div>
                    )}
                  </div>
                );
              }}
            >
              {d && d.breaks.length >= 2 && (
                <ChoroplethLegend
                  className="absolute bottom-8 left-3"
                  title={ind?.label ?? ""}
                  unit={`${d.as_of} · ${ind?.unit ?? ""}`}
                  breaks={d.breaks}
                  metric={ind?.unit === "people" ? "count" : ind?.unit === "%" ? "share" : "rate"}
                  diverging={false}
                  info={ind?.description}
                  noDataLabel={level === "district" ? "No Census 2011 figure" : "Not published"}
                />
              )}
              {data.isFetching && <div className="glass absolute right-14 top-3 px-2 py-1 text-[11px] text-muted">updating…</div>}
            </GeoMap>
          )}
        </Card>

        <div className="flex flex-col gap-4">
          <Card>
            <CardHeader title={sel ? sel.name : "India"} eyebrow={`${d?.as_of ?? ""} · ${ind?.label ?? ""}`} info={ind?.description} />
            {data.isLoading ? <LoadingBlock /> : (
              <div className="grid grid-cols-2 gap-3 px-4 py-3">
                <Stat
                  className="col-span-2"
                  label={sel ? ind?.label ?? "Value" : `${ind?.label ?? "Value"} — ${headlineKind}`}
                  value={fmtValue(ind, headline)}
                  sub={ind?.unit === "people" ? `${fmtLakh(headline)} · ${fmtInt(headline)} people` : ind?.unit}
                />
                <Stat label="Highest" value={fmtValue(ind, d?.summary.max)} sub={ranked[0]?.name} />
                <Stat label="Lowest" value={fmtValue(ind, d?.summary.min)} sub={ranked[ranked.length - 1]?.name} />
              </div>
            )}
          </Card>

          <Card>
            <CardHeader title={sel ? "Area profile" : "Profile"} eyebrow={sel ? `rank among ${level === "state" ? "36 States/UTs" : "districts"}` : "click an area on the map"} />
            {!selected ? <EmptyState title="No area selected" /> : profile.isLoading ? <LoadingBlock /> : profile.error ? <ErrorState error={profile.error} /> : (
              <div className="flex flex-col">
                {(profile.data?.indicators ?? []).map((i) => (
                  <div key={i.id} className="flex items-baseline justify-between gap-3 border-b border-line/60 px-4 py-1.5 text-[12.5px] last:border-0">
                    <span className="text-muted">{i.label}{i.estimated && <span className="ml-1 text-[10px] uppercase text-warn">est</span>}</span>
                    <span className="flex items-baseline gap-2">
                      <span className="num text-ink">{fmtValue(i, i.value)}</span>
                      {i.rank !== null && <span className="num text-[11px] text-muted">#{i.rank}/{i.of}</span>}
                    </span>
                  </div>
                ))}
              </div>
            )}
          </Card>

          {d && <Warnings items={d.warnings} />}
        </div>

        <Card className="overflow-hidden xl:col-span-2">
          <CardHeader
            title={level === "state" ? "State/UT table" : "District table"}
            eyebrow={`${d?.as_of ?? ""} · ${d?.summary.with_data ?? 0} of ${d?.summary.areas ?? 0} areas with a figure`}
            info="A larger or denser population is not a higher crime risk. These figures are denominators and context."
          />
          <div className="max-h-[420px] overflow-auto">
            <table className="w-full min-w-[620px] text-[12.5px]">
              <thead className="sticky top-0 bg-panel text-left text-muted">
                <tr className="border-b border-line">
                  <th className="px-4 py-2 font-medium">#</th>
                  <th className="px-3 py-2 font-medium">{level === "state" ? "State/UT" : "District"}</th>
                  <th className="px-3 py-2 text-right font-medium">{ind?.label}</th>
                  <th className="px-4 py-2 text-right font-medium">
                    In lakh <InfoTip>1 lakh = 100,000 and 1 crore = 100 lakh = 10,000,000 — the Indian numbering convention used throughout this app.</InfoTip>
                  </th>
                </tr>
              </thead>
              <tbody>
                {ranked.map((v, i) => (
                  <tr key={v.id} onClick={() => setSelected(v.id)} className={cn("cursor-pointer border-b border-line/60 hover:bg-panel-2", selected === v.id && "bg-panel-2")}>
                    <td className="num px-4 py-1.5 text-muted">{i + 1}</td>
                    <td className="px-3 py-1.5 text-ink">{v.name}</td>
                    <td className="num px-3 py-1.5 text-right text-accent">{fmtValue(ind, v.value)}</td>
                    <td className="num px-4 py-1.5 text-right text-muted">{ind?.unit === "people" ? fmtLakh(v.value) : "—"}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </Card>

        <div className="flex flex-col gap-4">
          <Callout tone="accent" title="Reading these figures">{cat?.ethics_note}</Callout>
          <Card>
            <CardHeader title="Sources" eyebrow={`licence: ${cat?.license ?? "—"}`} />
            <div className="flex flex-col gap-3 px-4 py-3 text-[12px] text-ink-2">
              {(cat?.sources ?? []).map((s) => (
                <div key={s.id} className="border-b border-line/50 pb-2 last:border-0 last:pb-0">
                  <a className="text-accent underline" href={s.url} target="_blank" rel="noreferrer">{s.title}</a>
                  <div className="text-muted">{s.publisher}</div>
                  <div className="text-muted">Reference date: {s.reference_date}</div>
                  {s.note && <div className="mt-1 leading-relaxed text-muted">{s.note}</div>}
                </div>
              ))}
            </div>
          </Card>
          <Card>
            <CardHeader title="Caveats" eyebrow="carried with every export" />
            <ul className="flex list-disc flex-col gap-1.5 px-8 py-3 text-[12px] leading-relaxed text-ink-2">
              {(cat?.caveats ?? []).map((c, i) => <li key={i}>{c}</li>)}
            </ul>
          </Card>
        </div>
      </div>
    </div>
  );
}

function NotBuilt() {
  return (
    <div>
      <PageHeader eyebrow="Explore · population" title="Population & Density" description="Official population projections and Census 2011 district detail." />
      <div className="mx-auto max-w-3xl p-6">
        <Card>
          <EmptyState icon={<Users className="size-6" />} title="The population layer has not been built yet">
            This page only shows official figures — no synthetic values. Build it in three steps:
          </EmptyState>
          <ol className="flex list-decimal flex-col gap-2 px-10 pb-6 text-[13px] text-ink-2">
            <li><code className="num">python scripts/ingestion/extract_population_projections.py</code> — reads the National Commission on Population projections report.</li>
            <li><code className="num">python scripts/ingestion/extract_census2011_pca.py</code> — reads the Census 2011 Primary Census Abstract.</li>
            <li><code className="num">python scripts/processing/build_population.py</code> — joins them to the boundaries. Restart the API.</li>
          </ol>
          <div className="border-t border-line px-6 py-3 text-[12px] text-muted">
            Both source documents are public downloads; see <code className="num">data/README.md</code> for the URLs and file names.
          </div>
        </Card>
      </div>
    </div>
  );
}
