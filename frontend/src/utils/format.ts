const inCompact = new Intl.NumberFormat("en-IN", { notation: "compact", maximumFractionDigits: 1 });
const inFull = new Intl.NumberFormat("en-IN", { maximumFractionDigits: 0 });

export function fmtInt(v: number | null | undefined): string {
  return v === null || v === undefined || Number.isNaN(v) ? "—" : inFull.format(v);
}

export function fmtCompact(v: number | null | undefined): string {
  return v === null || v === undefined || Number.isNaN(v) ? "—" : inCompact.format(v);
}

export function fmtNum(v: number | null | undefined, digits = 1): string {
  if (v === null || v === undefined || Number.isNaN(v)) return "—";
  return v.toLocaleString("en-IN", { minimumFractionDigits: digits, maximumFractionDigits: digits });
}

export function fmtPct(v: number | null | undefined, digits = 1, signed = false): string {
  if (v === null || v === undefined || Number.isNaN(v)) return "—";
  const s = `${v.toFixed(digits)}%`;
  return signed && v > 0 ? `+${s}` : s;
}

export function fmtP(p: number | null | undefined): string {
  if (p === null || p === undefined || Number.isNaN(p)) return "—";
  if (p < 0.001) return "< 0.001";
  return p.toFixed(3);
}

/** Indian population convention: lakhs / crores alongside the plain figure. */
export function fmtPopulation(v: number | null | undefined): string {
  if (v === null || v === undefined || Number.isNaN(v)) return "—";
  if (v >= 1e7) return `${(v / 1e7).toFixed(2)} crore`;
  if (v >= 1e5) return `${(v / 1e5).toFixed(2)} lakh`;
  return inFull.format(v);
}

/** Plain lakh figure: 1 lakh = 100,000. Used beside exact counts so both conventions are readable. */
export function fmtLakh(v: number | null | undefined): string {
  if (v === null || v === undefined || Number.isNaN(v)) return "—";
  return `${(v / 1e5).toLocaleString("en-IN", { maximumFractionDigits: 2 })} lakh`;
}

export function fmtMetric(metric: string, v: number | null | undefined): string {
  switch (metric) {
    case "count":
      return fmtInt(v);
    case "rate":
      return fmtNum(v, 1);
    case "yoy":
      return fmtPct(v, 1, true);
    case "share":
      return fmtPct(v, 1);
    case "density":
      return fmtNum(v, 1);
    default:
      return fmtNum(v, 2);
  }
}

export function humanize(id: string): string {
  return id
    .replace(/_/g, " ")
    .replace(/\bkm per km2\b/, "(km/km²)")
    .replace(/\bper 10km2\b/, "(per 10 km²)")
    .replace(/^\w/, (c) => c.toUpperCase());
}
