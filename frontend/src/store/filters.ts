import { create } from "zustand";
import type { Level, Metric } from "@/types/api";

export interface FilterState {
  dataset: string | null;
  year: number | null;
  category: string | null; // null = all categories
  metric: Metric;
  level: Level;
  stateCode: string | null;
  districtId: string | null;
  yearFrom: number | null;
  yearTo: number | null;
  setDataset: (id: string) => void;
  setYear: (y: number | null) => void;
  setCategory: (c: string | null) => void;
  setMetric: (m: Metric) => void;
  setLevel: (l: Level) => void;
  setState: (s: string | null) => void;
  setDistrict: (d: string | null, stateCode?: string | null) => void;
  setYearRange: (from: number | null, to: number | null) => void;
  reset: () => void;
}

const STORAGE_KEY = "bcg-filters";

function load(): Partial<FilterState> {
  try {
    const raw = localStorage.getItem(STORAGE_KEY);
    return raw ? (JSON.parse(raw) as Partial<FilterState>) : {};
  } catch {
    return {};
  }
}

const defaults = {
  dataset: null,
  year: null,
  category: null,
  metric: "rate" as Metric,
  level: "district" as Level,
  stateCode: null,
  districtId: null,
  yearFrom: null,
  yearTo: null,
};

const saved = load();

export const useFilters = create<FilterState>((set) => ({
  ...defaults,
  dataset: saved.dataset ?? null,
  metric: saved.metric ?? defaults.metric,
  level: saved.level ?? defaults.level,
  category: saved.category ?? null,
  // switching dataset resets geography/time selections so values from one dataset never leak into another
  setDataset: (dataset) => set({ dataset, year: null, yearFrom: null, yearTo: null, districtId: null }),
  setYear: (year) => set({ year }),
  setCategory: (category) => set({ category }),
  setMetric: (metric) => set({ metric }),
  setLevel: (level) => set((s) => ({ level, districtId: level === "state" ? null : s.districtId })),
  setState: (stateCode) => set((s) => ({ stateCode, districtId: s.districtId && stateCode && !s.districtId.startsWith(`${stateCode}-`) ? null : s.districtId })),
  setDistrict: (districtId, stateCode) => set((s) => ({ districtId, stateCode: stateCode === undefined ? s.stateCode : stateCode })),
  setYearRange: (yearFrom, yearTo) => set({ yearFrom, yearTo }),
  reset: () => set({ ...defaults }),
}));

useFilters.subscribe((s) => {
  try {
    localStorage.setItem(STORAGE_KEY, JSON.stringify({ dataset: s.dataset, metric: s.metric, level: s.level, category: s.category }));
  } catch {
    /* storage unavailable */
  }
});
