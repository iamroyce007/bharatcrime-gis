import { keepPreviousData, useQuery } from "@tanstack/react-query";
import { useEffect, useMemo } from "react";
import { api } from "@/services/api";
import { useFilters } from "@/store/filters";

const STATIC = { staleTime: Infinity, gcTime: Infinity } as const;

export function useDatasets() {
  return useQuery({ queryKey: ["datasets"], queryFn: api.datasets, staleTime: 60_000 });
}

/** Resolves the active dataset: the persisted choice if it still exists, otherwise official > uploaded > demo. */
export function useActiveDataset() {
  const { data: datasets, ...rest } = useDatasets();
  const dataset = useFilters((s) => s.dataset);
  const setDataset = useFilters((s) => s.setDataset);
  const active = useMemo(() => datasets?.find((d) => d.dataset_id === dataset) ?? datasets?.[0] ?? null, [datasets, dataset]);
  useEffect(() => {
    if (active && active.dataset_id !== dataset) setDataset(active.dataset_id);
  }, [active, dataset, setDataset]);
  return { dataset: active, datasets, ...rest };
}

export function useCategories() {
  return useQuery({ queryKey: ["categories"], queryFn: api.categories, ...STATIC });
}

export function useStates() {
  return useQuery({ queryKey: ["states"], queryFn: api.states, ...STATIC });
}

export function useDistrictList(stateCode: string | null) {
  return useQuery({
    queryKey: ["districts", stateCode],
    queryFn: () => api.districts({ state_code: stateCode, page_size: 1000 }),
    ...STATIC,
  });
}

export function useBoundaries(level: "states" | "districts") {
  return useQuery({ queryKey: ["boundaries", level], queryFn: () => api.boundaries(level), ...STATIC });
}

export function useSummary(dataset: string | undefined) {
  return useQuery({ queryKey: ["summary", dataset], queryFn: () => api.summary(dataset!), enabled: !!dataset, staleTime: 300_000 });
}

/** Year selection falls back to the latest available year for the active dataset. */
export function useYears() {
  const { dataset } = useActiveDataset();
  const summary = useSummary(dataset?.dataset_id);
  const years = summary.data?.data.years_available ?? [];
  const year = useFilters((s) => s.year);
  const effectiveYear = year && years.includes(year) ? year : years[years.length - 1] ?? null;
  return { years, year: effectiveYear, summary };
}

export function useAnalysis<T>(key: unknown[], fn: () => Promise<T>, enabled = true) {
  return useQuery({ queryKey: key, queryFn: fn, enabled, placeholderData: keepPreviousData, staleTime: 300_000, retry: 1 });
}
