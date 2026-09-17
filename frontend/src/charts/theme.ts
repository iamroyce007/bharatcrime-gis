import { useTheme } from "@/store/theme";

export const SERIES_COLORS = {
  dark: ["#f2a93b", "#3bc9b0", "#8c9cfb", "#e5677b", "#9fd672", "#d08bf2", "#5fb4f0", "#e0c35a"],
  light: ["#b8680a", "#0f8f7c", "#4a5bd4", "#c23a55", "#4f8f2a", "#9a4fc2", "#1f7cc0", "#8a7417"],
};

export function useChartTheme() {
  const theme = useTheme((s) => s.theme);
  const dark = theme === "dark";
  return {
    theme,
    series: SERIES_COLORS[theme],
    grid: dark ? "#1c242e" : "#e7e4dc",
    axis: dark ? "#7d8898" : "#6b7280",
    text: dark ? "#b7c0cc" : "#3d4350",
    tooltipBg: dark ? "#151b24" : "#ffffff",
    tooltipBorder: dark ? "#2d3845" : "#cbc7bb",
    accent: dark ? "#f2a93b" : "#b8680a",
    teal: dark ? "#3bc9b0" : "#0f8f7c",
    muted: dark ? "#3a4552" : "#cfcbc0",
    neg: "#5b9ccf",
    pos: "#e8704f",
  };
}

export function tooltipStyle(t: ReturnType<typeof useChartTheme>) {
  return {
    contentStyle: { background: t.tooltipBg, border: `1px solid ${t.tooltipBorder}`, borderRadius: 8, fontSize: 12, color: t.text, boxShadow: "0 8px 24px -12px rgba(0,0,0,.4)" },
    labelStyle: { color: t.text, fontWeight: 600, marginBottom: 2 },
    itemStyle: { color: t.text, padding: 0 },
    cursor: { fill: t.grid, opacity: 0.5 },
  };
}

export const axisProps = (t: ReturnType<typeof useChartTheme>) => ({
  stroke: t.axis,
  tick: { fill: t.axis, fontSize: 11, fontFamily: "IBM Plex Mono" },
  tickLine: false,
  axisLine: { stroke: t.grid },
});
