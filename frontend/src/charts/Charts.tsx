import {
  Area, AreaChart, Bar, BarChart, CartesianGrid, Cell, Legend, Line, LineChart, PolarAngleAxis, PolarGrid, PolarRadiusAxis, Radar, RadarChart,
  ReferenceLine, ResponsiveContainer, Tooltip, XAxis, YAxis,
} from "recharts";
import type { TrendSeries } from "@/types/api";
import { fmtCompact, fmtNum, fmtPct } from "@/utils/format";
import { axisProps, tooltipStyle, useChartTheme } from "./theme";

export function TrendLines({ series, height = 260, metricLabel, valueFormatter = (v: number) => fmtNum(v, 1) }: {
  series: TrendSeries[]; height?: number; metricLabel: string; valueFormatter?: (v: number) => string;
}) {
  const t = useChartTheme();
  const years = Array.from(new Set(series.flatMap((s) => s.points.map((p) => p.year)))).sort();
  const rows = years.map((year) => {
    const row: Record<string, number | null> = { year };
    series.forEach((s) => {
      row[s.key] = s.points.find((p) => p.year === year)?.value ?? null;
    });
    return row;
  });
  const multi = series.length > 1;
  return (
    <ResponsiveContainer width="100%" height={height}>
      <LineChart data={rows} margin={{ top: 8, right: 16, bottom: 0, left: 0 }}>
        <CartesianGrid stroke={t.grid} vertical={false} />
        <XAxis dataKey="year" {...axisProps(t)} />
        <YAxis {...axisProps(t)} width={56} tickFormatter={(v) => fmtCompact(v)} label={{ value: metricLabel, angle: -90, position: "insideLeft", fill: t.axis, fontSize: 10, dy: 40 }} />
        <Tooltip {...tooltipStyle(t)} formatter={(v, name) => [valueFormatter(Number(v)), series.find((s) => s.key === name)?.name + (multi ? ` · ${series.find((s) => s.key === name)?.category_label}` : "")]} />
        {multi && <Legend formatter={(key) => { const s = series.find((x) => x.key === key); return <span style={{ color: t.text, fontSize: 12 }}>{s?.name}{new Set(series.map((x) => x.category)).size > 1 ? ` · ${s?.category_label}` : ""}</span>; }} />}
        {series.map((s, i) => (
          <Line key={s.key} dataKey={s.key} stroke={t.series[i % t.series.length]} strokeWidth={2} dot={{ r: 2.5, strokeWidth: 0, fill: t.series[i % t.series.length] }} activeDot={{ r: 4 }} connectNulls={false} isAnimationActive={false} />
        ))}
      </LineChart>
    </ResponsiveContainer>
  );
}

export function YearBars({ data, height = 220, color, label = "Reported cases" }: { data: { year: number; value: number | null }[]; height?: number; color?: string; label?: string }) {
  const t = useChartTheme();
  return (
    <ResponsiveContainer width="100%" height={height}>
      <BarChart data={data} margin={{ top: 8, right: 8, bottom: 0, left: 0 }}>
        <CartesianGrid stroke={t.grid} vertical={false} />
        <XAxis dataKey="year" {...axisProps(t)} />
        <YAxis {...axisProps(t)} width={52} tickFormatter={(v) => fmtCompact(v)} />
        <Tooltip {...tooltipStyle(t)} formatter={(v) => [fmtNum(Number(v), 0), label]} />
        <Bar dataKey="value" fill={color ?? t.accent} radius={[3, 3, 0, 0]} maxBarSize={36} isAnimationActive={false} />
      </BarChart>
    </ResponsiveContainer>
  );
}

export function Sparkline({ data, height = 48 }: { data: { year: number; count: number }[]; height?: number }) {
  const t = useChartTheme();
  return (
    <ResponsiveContainer width="100%" height={height}>
      <AreaChart data={data} margin={{ top: 4, right: 0, bottom: 0, left: 0 }}>
        <defs>
          <linearGradient id="spark" x1="0" x2="0" y1="0" y2="1">
            <stop offset="0%" stopColor={t.accent} stopOpacity={0.35} />
            <stop offset="100%" stopColor={t.accent} stopOpacity={0} />
          </linearGradient>
        </defs>
        <Tooltip {...tooltipStyle(t)} formatter={(v) => [fmtNum(Number(v), 0), "cases"]} labelFormatter={(_, p) => String(p?.[0]?.payload?.year ?? "")} />
        <Area dataKey="count" stroke={t.accent} fill="url(#spark)" strokeWidth={1.6} isAnimationActive={false} />
      </AreaChart>
    </ResponsiveContainer>
  );
}

export function HBar({ data, height, valueKey = "value", labelKey = "label", formatter = (v: number) => fmtPct(v, 1), color, colors }: {
  data: Record<string, string | number | null>[]; height?: number; valueKey?: string; labelKey?: string; formatter?: (v: number) => string; color?: string; colors?: string[];
}) {
  const t = useChartTheme();
  const h = height ?? Math.max(120, data.length * 24 + 20);
  return (
    <ResponsiveContainer width="100%" height={h}>
      <BarChart data={data} layout="vertical" margin={{ top: 0, right: 48, bottom: 0, left: 0 }}>
        <XAxis type="number" hide />
        <YAxis type="category" dataKey={labelKey} width={150} {...axisProps(t)} tick={{ fill: t.text, fontSize: 11.5 }} axisLine={false} />
        <Tooltip {...tooltipStyle(t)} formatter={(v) => [formatter(Number(v)), ""]} />
        <Bar dataKey={valueKey} radius={[0, 3, 3, 0]} maxBarSize={16} isAnimationActive={false}
             label={{ position: "right", fill: t.axis, fontSize: 10.5, fontFamily: "IBM Plex Mono", formatter: (v: unknown) => formatter(Number(v)) }}>
          {data.map((_, i) => (
            <Cell key={i} fill={colors?.[i] ?? color ?? t.accent} />
          ))}
        </Bar>
      </BarChart>
    </ResponsiveContainer>
  );
}

export function SignedBars({ data, height, labelKey = "feature", valueKey = "value", formatter = (v: number) => fmtNum(v, 2) }: {
  data: Record<string, string | number>[]; height?: number; labelKey?: string; valueKey?: string; formatter?: (v: number) => string;
}) {
  const t = useChartTheme();
  const h = height ?? Math.max(120, data.length * 24 + 20);
  return (
    <ResponsiveContainer width="100%" height={h}>
      <BarChart data={data} layout="vertical" margin={{ top: 0, right: 16, bottom: 0, left: 0 }}>
        <CartesianGrid stroke={t.grid} horizontal={false} />
        <XAxis type="number" {...axisProps(t)} tickFormatter={(v) => fmtNum(v, 1)} />
        <YAxis type="category" dataKey={labelKey} width={170} {...axisProps(t)} tick={{ fill: t.text, fontSize: 11 }} axisLine={false} />
        <ReferenceLine x={0} stroke={t.axis} />
        <Tooltip {...tooltipStyle(t)} formatter={(v) => [formatter(Number(v)), ""]} />
        <Bar dataKey={valueKey} maxBarSize={14} isAnimationActive={false}>
          {data.map((d, i) => (
            <Cell key={i} fill={Number(d[valueKey]) >= 0 ? t.pos : t.neg} />
          ))}
        </Bar>
      </BarChart>
    </ResponsiveContainer>
  );
}

export function CompositionRadar({ data, height = 300, keys }: { data: Record<string, string | number | null>[]; height?: number; keys: { key: string; label: string }[] }) {
  const t = useChartTheme();
  return (
    <ResponsiveContainer width="100%" height={height}>
      <RadarChart data={data} outerRadius="72%">
        <PolarGrid stroke={t.grid} />
        <PolarAngleAxis dataKey="label" tick={{ fill: t.text, fontSize: 10.5 }} />
        <PolarRadiusAxis tick={{ fill: t.axis, fontSize: 9 }} axisLine={false} tickFormatter={(v) => `${v}%`} />
        {keys.map((k, i) => (
          <Radar key={k.key} name={k.label} dataKey={k.key} stroke={t.series[i]} fill={t.series[i]} fillOpacity={i === 0 ? 0.28 : 0.06} strokeWidth={i === 0 ? 2 : 1.4} isAnimationActive={false} />
        ))}
        <Legend formatter={(v) => <span style={{ color: t.text, fontSize: 12 }}>{v}</span>} />
        <Tooltip {...tooltipStyle(t)} formatter={(v) => fmtPct(Number(v), 1)} />
      </RadarChart>
    </ResponsiveContainer>
  );
}
