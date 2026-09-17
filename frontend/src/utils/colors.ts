import { interpolateRgbBasis } from "d3-interpolate";
import { scaleThreshold } from "d3-scale";

/** Sequential ramp tuned to read on both the dark "night ops" and light "paper" basemaps. */
export const SEQUENTIAL = {
  dark: ["#2b4a5c", "#2a6b78", "#2f8f86", "#72ab6d", "#d5b44a", "#f2a93b", "#f06a3c"],
  light: ["#f3ecd9", "#e9d49a", "#e3b35d", "#d98a3a", "#c0592b", "#973827", "#5e2120"],
};

/** Diverging (decrease ← neutral → increase) for year-over-year change. */
export const DIVERGING = ["#2166ac", "#67a9cf", "#d1e5f0", "#e8e4dc", "#fddbc7", "#ef8a62", "#b2182b"];

export const GI_COLORS: Record<string, string> = {
  hot_99: "#c1272d",
  hot_95: "#e8704f",
  hot_90: "#f4b39a",
  not_significant: "var(--ns)",
  cold_90: "#a9cbe3",
  cold_95: "#5b9ccf",
  cold_99: "#1f5fa8",
  insufficient_data: "nodata",
};

export const LISA_COLORS: Record<string, string> = {
  HH: "#c1272d",
  HL: "#f4a582",
  LH: "#92c5de",
  LL: "#1f5fa8",
  not_significant: "var(--ns)",
  insufficient_data: "nodata",
};

export const CLUSTER_COLORS = ["#f2a93b", "#3bc9b0", "#7c8cf8", "#e5677b", "#8fd16a", "#d08bf2", "#5fb4f0", "#e0c35a", "#a3927b", "#6ee7d4", "#f59eaf", "#9aa7b8"];
export const NOISE_COLOR = "#6b7280";

export function clusterColor(label: number): string {
  return label < 0 ? NOISE_COLOR : CLUSTER_COLORS[label % CLUSTER_COLORS.length];
}

export function rampFor(theme: "dark" | "light", diverging: boolean): string[] {
  return diverging ? DIVERGING : SEQUENTIAL[theme];
}

/**
 * Threshold scale from server-provided class breaks (quantile by default).
 * Diverging scales are centred on zero so decreases and increases are never confused.
 */
export function makeColorScale(breaks: number[], theme: "dark" | "light", diverging = false) {
  if (diverging) {
    const maxAbs = Math.max(...breaks.map((b) => Math.abs(b)), 1);
    const steps = [-0.6, -0.3, -0.1, 0.1, 0.3, 0.6].map((s) => s * maxAbs);
    return scaleThreshold<number, string>().domain(steps).range(DIVERGING);
  }
  const inner = breaks.slice(1, -1);
  const n = inner.length + 1;
  const ramp = SEQUENTIAL[theme];
  const colors = n <= 1 ? [ramp[ramp.length - 2]] : Array.from({ length: n }, (_, i) => interpolateRgbBasis(ramp)(i / (n - 1)));
  return scaleThreshold<number, string>().domain(inner).range(colors);
}

export function legendItems(breaks: number[], theme: "dark" | "light", diverging: boolean) {
  const scale = makeColorScale(breaks, theme, diverging);
  const domain = scale.domain();
  const range = scale.range();
  return range.map((color, i) => ({
    color,
    from: i === 0 ? (diverging ? null : breaks[0]) : domain[i - 1],
    to: i === range.length - 1 ? (diverging ? null : breaks[breaks.length - 1]) : domain[i],
  }));
}

export function cssVar(name: string): string {
  if (typeof window === "undefined") return "";
  return getComputedStyle(document.documentElement).getPropertyValue(name).trim();
}
