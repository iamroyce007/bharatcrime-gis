import type { ReactNode } from "react";
import { InfoTip } from "@/components/ui/primitives";
import { useTheme } from "@/store/theme";
import { legendItems } from "@/utils/colors";
import { fmtMetric } from "@/utils/format";
import { cn } from "@/utils/cn";

const NS = { dark: "#2a323d", light: "#d9d6cd" };

export function Swatch({ color, hatch }: { color?: string; hatch?: boolean }) {
  const theme = useTheme((s) => s.theme);
  const c = color === "var(--ns)" ? NS[theme] : color;
  return (
    <span
      className={cn("inline-block size-3 shrink-0 rounded-[3px] border border-line", hatch && "bg-panel-2")}
      style={hatch ? { backgroundImage: "repeating-linear-gradient(-45deg, var(--muted) 0 1px, transparent 1px 4px)" } : { background: c }}
    />
  );
}

export function ChoroplethLegend({ title, unit, breaks, metric, diverging, info, className, noDataLabel = "No data / denominator unavailable" }: {
  title: string; unit?: string; breaks: number[]; metric: string; diverging: boolean; info?: ReactNode; className?: string;
  /** what the hatched swatch means on this map — not every layer has a denominator */
  noDataLabel?: string;
}) {
  const theme = useTheme((s) => s.theme);
  const items = legendItems(breaks, theme, diverging);
  return (
    <div className={cn("glass w-56 px-3 py-2.5", className)}>
      <div className="mb-1.5 flex items-center justify-between gap-2">
        <div className="text-[12px] font-semibold text-ink">{title}</div>
        {info && <InfoTip>{info}</InfoTip>}
      </div>
      {unit && <div className="eyebrow mb-1.5 normal-case tracking-normal">{unit}</div>}
      <div className="flex flex-col gap-1">
        {items.map((it, i) => (
          <div key={i} className="flex items-center gap-2 text-[11.5px] text-ink-2">
            <Swatch color={it.color} />
            <span className="num">
              {it.from === null ? `< ${fmtMetric(metric, it.to)}` : it.to === null ? `≥ ${fmtMetric(metric, it.from)}` : `${fmtMetric(metric, it.from)} – ${fmtMetric(metric, it.to)}`}
            </span>
          </div>
        ))}
        <div className="flex items-center gap-2 text-[11.5px] text-muted">
          <Swatch hatch /> {noDataLabel}
        </div>
      </div>
    </div>
  );
}

export function CategoricalLegend({ title, items, info, className }: {
  title: string; items: { key: string; label: string; color: string; count?: number; hatch?: boolean }[]; info?: ReactNode; className?: string;
}) {
  return (
    <div className={cn("glass w-72 px-3 py-2.5", className)}>
      <div className="mb-1.5 flex items-center justify-between gap-2">
        <div className="text-[12px] font-semibold text-ink">{title}</div>
        {info && <InfoTip>{info}</InfoTip>}
      </div>
      <div className="flex flex-col gap-1">
        {items.map((it) => (
          <div key={it.key} className="flex items-center gap-2 text-[11.5px] text-ink-2">
            <Swatch color={it.color} hatch={it.hatch} />
            <span className="flex-1 leading-tight">{it.label}</span>
            {it.count !== undefined && <span className="num text-muted">{it.count}</span>}
          </div>
        ))}
      </div>
    </div>
  );
}
