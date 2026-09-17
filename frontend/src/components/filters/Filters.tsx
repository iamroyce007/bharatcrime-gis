import { useMemo } from "react";
import { Segmented, Select, Tip } from "@/components/ui/primitives";
import { useActiveDataset, useCategories, useDistrictList, useStates, useSummary, useYears } from "@/hooks/queries";
import { useFilters } from "@/store/filters";
import type { Level, Metric } from "@/types/api";

export const METRIC_OPTIONS: { value: Metric; label: string; short: string; needsPopulation?: boolean }[] = [
  { value: "rate", label: "Cases per 100,000 population", short: "Rate /100k", needsPopulation: true },
  { value: "count", label: "Absolute cases", short: "Count" },
  { value: "yoy", label: "Year-over-year change", short: "YoY Δ" },
  { value: "share", label: "Crime-category share", short: "Share" },
  { value: "density", label: "Spatial density (per 1,000 km²)", short: "Density" },
];

export function YearSelect({ label = "Year" }: { label?: string }) {
  const { years, year } = useYears();
  const setYear = useFilters((s) => s.setYear);
  return (
    <Select label={label} aria-label="Year" value={year ?? ""} onChange={(e) => setYear(Number(e.target.value))} disabled={!years.length}>
      {[...years].reverse().map((y) => (
        <option key={y} value={y}>
          {y}
        </option>
      ))}
    </Select>
  );
}

export function CategorySelect({ label = "Crime category", value, onChange, allowAll = true }: {
  label?: string; value?: string | null; onChange?: (v: string | null) => void; allowAll?: boolean;
}) {
  const { data: categories } = useCategories();
  const { dataset } = useActiveDataset();
  const summary = useSummary(dataset?.dataset_id);
  const storeCat = useFilters((s) => s.category);
  const setCategory = useFilters((s) => s.setCategory);
  const current = value === undefined ? storeCat : value;
  const available = new Set(summary.data?.data.latest_year_by_category.map((c) => c.category_id) ?? dataset?.coverage.categories ?? []);
  const grouped = useMemo(() => {
    const g: Record<string, { id: string; label: string }[]> = {};
    (categories ?? []).filter((c) => available.size === 0 || available.has(c.id)).forEach((c) => (g[c.group] ??= []).push(c));
    return g;
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [categories, available.size]);
  return (
    <Select label={label} aria-label="Crime category" value={current ?? ""} onChange={(e) => (onChange ?? setCategory)(e.target.value || null)}>
      {allowAll && <option value="">All categories</option>}
      {Object.entries(grouped).map(([group, items]) => (
        <optgroup key={group} label={group}>
          {items.map((c) => (
            <option key={c.id} value={c.id}>
              {c.label}
            </option>
          ))}
        </optgroup>
      ))}
    </Select>
  );
}

export function StateSelect({ label = "State / UT", value, onChange }: { label?: string; value?: string | null; onChange?: (v: string | null) => void }) {
  const { data: states } = useStates();
  const storeState = useFilters((s) => s.stateCode);
  const setState = useFilters((s) => s.setState);
  const current = value === undefined ? storeState : value;
  return (
    <Select label={label} aria-label="State" value={current ?? ""} onChange={(e) => (onChange ?? setState)(e.target.value || null)}>
      <option value="">All India</option>
      {(states ?? []).map((s) => (
        <option key={s.id} value={s.id}>
          {s.name}
        </option>
      ))}
    </Select>
  );
}

export function DistrictSelect({ label = "District", stateCode, value, onChange, allowNone = true }: {
  label?: string; stateCode?: string | null; value?: string | null; onChange?: (v: string | null) => void; allowNone?: boolean;
}) {
  const storeState = useFilters((s) => s.stateCode);
  const storeDistrict = useFilters((s) => s.districtId);
  const setDistrict = useFilters((s) => s.setDistrict);
  const sc = stateCode === undefined ? storeState : stateCode;
  const { data } = useDistrictList(sc ?? null);
  const current = value === undefined ? storeDistrict : value;
  const items = data?.items ?? [];
  return (
    <Select label={label} aria-label="District" value={current ?? ""} onChange={(e) => (onChange ?? ((v) => setDistrict(v)))(e.target.value || null)}>
      {allowNone && <option value="">{sc ? "All districts" : "— select —"}</option>}
      {items.map((d) => (
        <option key={d.id} value={d.id}>
          {d.name}
          {sc ? "" : ` (${d.state_code})`}
        </option>
      ))}
    </Select>
  );
}

export function MetricToggle({ compact = false, allowed }: { compact?: boolean; allowed?: Metric[] }) {
  const metric = useFilters((s) => s.metric);
  const setMetric = useFilters((s) => s.setMetric);
  const { dataset } = useActiveDataset();
  const summary = useSummary(dataset?.dataset_id);
  const popOk = summary.data?.data.population_available ?? true;
  const options = METRIC_OPTIONS.filter((m) => !allowed || allowed.includes(m.value)).map((m) => ({
    value: m.value,
    label: compact ? m.short : m.short,
    disabled: m.needsPopulation && !popOk,
    title: m.needsPopulation && !popOk ? "⚠ Population denominator unavailable. Rate calculation disabled." : m.label,
  }));
  return <Segmented label="Metric" value={metric} onChange={setMetric} options={options} size="sm" />;
}

export function LevelToggle() {
  const level = useFilters((s) => s.level);
  const setLevel = useFilters((s) => s.setLevel);
  return (
    <Segmented<Level>
      label="Geography"
      value={level}
      onChange={setLevel}
      size="sm"
      options={[
        { value: "state", label: "States" },
        { value: "district", label: "Districts" },
      ]}
    />
  );
}

export function RawCountNotice() {
  const metric = useFilters((s) => s.metric);
  const setMetric = useFilters((s) => s.setMetric);
  if (metric !== "count" && metric !== "density") return null;
  return (
    <Tip content="Raw counts largely reflect population size. Compare areas using the population-normalised rate.">
      <button onClick={() => setMetric("rate")} className="rounded border border-warn/40 bg-warn/10 px-2 py-1 text-left text-[11px] leading-snug text-warn">
        Raw counts scale with population — switch to rate per 100k →
      </button>
    </Tip>
  );
}
