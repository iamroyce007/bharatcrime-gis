import { useMemo } from "react";
import { useAnalysis } from "@/hooks/queries";
import { api } from "@/services/api";
import { useTheme } from "@/store/theme";
import type { Choropleth, Level, Metric } from "@/types/api";
import { makeColorScale } from "@/utils/colors";
import { fmtInt, fmtMetric, fmtNum, fmtPopulation } from "@/utils/format";

export function useChoropleth(params: { dataset?: string; year: number | null; category: string | null; metric: Metric; level: Level; stateCode?: string | null }) {
  const { dataset, year, category, metric, level, stateCode } = params;
  return useAnalysis(
    ["choropleth", dataset, year, category, metric, level, stateCode ?? null],
    () => api.choropleth({ dataset, year, category, metric, level, state_code: level === "district" ? stateCode : undefined }),
    !!dataset && !!year,
  );
}

export function useChoroplethColors(data: Choropleth | undefined) {
  const theme = useTheme((s) => s.theme);
  return useMemo(() => {
    if (!data) return undefined;
    const scale = makeColorScale(data.breaks, theme, data.diverging);
    const out: Record<string, string | null> = {};
    for (const v of data.values) out[v.id] = v.value === null ? null : scale(v.value);
    return out;
  }, [data, theme]);
}

export function useValueIndex(data: Choropleth | undefined) {
  return useMemo(() => new Map((data?.values ?? []).map((v) => [v.id, v])), [data]);
}

export function ChoroplethTooltip({ id, data, index, names }: { id: string; data?: Choropleth; index: Map<string, Choropleth["values"][number]>; names?: Map<string, string> }) {
  const v = index.get(id);
  const name = v?.name ?? names?.get(id) ?? id;
  return (
    <div className="flex flex-col gap-1">
      <div className="font-semibold text-ink">{name}</div>
      {!v ? (
        <div className="text-muted">No records in this selection</div>
      ) : (
        <>
          <Row label={data?.metric_info.label ?? "Value"} value={v.value === null ? "no data" : fmtMetric(data?.metric ?? "", v.value)} strong />
          <Row label="Reported cases" value={fmtInt(v.count)} />
          <Row label="Rate / 100k" value={v.rate === null ? "denominator n/a" : fmtNum(v.rate, 1)} />
          <Row label="Population" value={fmtPopulation(v.population)} />
        </>
      )}
      <div className="mt-0.5 text-[10.5px] text-muted">Click for district profile</div>
    </div>
  );
}

function Row({ label, value, strong }: { label: string; value: string; strong?: boolean }) {
  return (
    <div className="flex items-baseline justify-between gap-3">
      <span className="text-muted">{label}</span>
      <span className={`num ${strong ? "font-semibold text-accent" : "text-ink-2"}`}>{value}</span>
    </div>
  );
}
