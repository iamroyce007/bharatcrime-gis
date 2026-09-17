import type { DatasetRef } from "@/types/api";

export function downloadDataUrl(dataUrl: string, filename: string) {
  const a = document.createElement("a");
  a.href = dataUrl;
  a.download = filename;
  document.body.appendChild(a);
  a.click();
  a.remove();
}

export async function nodeToPng(node: HTMLElement): Promise<string> {
  const { toPng } = await import("html-to-image");
  const bg = getComputedStyle(document.documentElement).getPropertyValue("--panel").trim() || "#ffffff";
  return toPng(node, { backgroundColor: bg, pixelRatio: 2, cacheBust: true });
}

export interface ReportSection {
  heading: string;
  body?: string[];
  image?: { dataUrl: string; width: number; height: number } | null;
  table?: { head: string[]; rows: (string | number)[][] };
}

export interface ReportSpec {
  title: string;
  dataset: DatasetRef;
  geography: string;
  crimeType: string;
  timeRange: string;
  metric: string;
  sections: ReportSection[];
  sourceLines: string[];
}

export const REPORT_METHODOLOGY = [
  "Counts are recorded (reported) incidents aggregated to districts/states. Rates are cases per 100,000 population and are only computed where a population denominator exists; nothing is imputed.",
  "Hotspots use Getis–Ord Gi* with queen-contiguity neighbours and Benjamini–Hochberg FDR control. Results describe spatial clustering of recorded values, not causes.",
  "Boundaries: geoBoundaries (LGD-based districts), used for statistical aggregation only and not an authoritative depiction of India's borders.",
];

export const REPORT_LIMITATIONS = [
  "Under-reporting varies across places, crime types and time; recorded crime reflects reporting and recording practices as well as incidence.",
  "Changes in reporting practices, police-unit and district boundary changes affect comparability over time.",
  "Population denominators may be projections or outdated census figures.",
  "Aggregate patterns cannot be applied to individuals or communities (ecological fallacy). Correlation is not causation.",
  "This report must not be used as the sole basis for policing or resource-allocation decisions.",
];

export async function buildPdfReport(spec: ReportSpec): Promise<void> {
  const { jsPDF } = await import("jspdf");
  const doc = new jsPDF({ unit: "pt", format: "a4" });
  const W = doc.internal.pageSize.getWidth();
  const H = doc.internal.pageSize.getHeight();
  const M = 42;
  let y = M;

  const ensure = (h: number) => {
    if (y + h > H - M) {
      doc.addPage();
      y = M;
    }
  };
  const para = (text: string, size = 9.5, color: [number, number, number] = [55, 60, 70]) => {
    doc.setFont("helvetica", "normal");
    doc.setFontSize(size);
    doc.setTextColor(...color);
    const lines = doc.splitTextToSize(text, W - 2 * M);
    ensure(lines.length * size * 1.35);
    doc.text(lines, M, y);
    y += lines.length * size * 1.35 + 4;
  };
  const heading = (text: string) => {
    ensure(28);
    y += 6;
    doc.setFont("helvetica", "bold");
    doc.setFontSize(12);
    doc.setTextColor(20, 22, 28);
    doc.text(text, M, y);
    y += 6;
    doc.setDrawColor(196, 122, 12);
    doc.setLineWidth(1);
    doc.line(M, y, M + 36, y);
    y += 12;
  };

  // header band
  doc.setFillColor(11, 15, 20);
  doc.rect(0, 0, W, 70, "F");
  doc.setTextColor(242, 169, 59);
  doc.setFont("helvetica", "bold");
  doc.setFontSize(9);
  doc.text("BHARATCRIME GIS · ANALYTICAL REPORT", M, 28);
  doc.setTextColor(231, 235, 241);
  doc.setFontSize(16);
  doc.text(spec.title, M, 50);
  y = 92;

  if (spec.dataset.kind === "demo") {
    doc.setFillColor(253, 236, 206);
    doc.rect(M, y - 12, W - 2 * M, 30, "F");
    doc.setTextColor(140, 80, 0);
    doc.setFont("helvetica", "bold");
    doc.setFontSize(9.5);
    doc.text("DEMO DATA — NOT OFFICIAL NCRB DATA. Synthetic values for software demonstration only.", M + 8, y + 6);
    y += 30;
  }

  const meta: [string, string][] = [
    ["Dataset", `${spec.dataset.name} (${spec.dataset.kind})`],
    ["Selected geography", spec.geography],
    ["Crime type", spec.crimeType],
    ["Time range", spec.timeRange],
    ["Metric", spec.metric],
    ["Generated", new Date().toLocaleString("en-IN")],
  ];
  doc.setFontSize(9.5);
  for (const [k, v] of meta) {
    doc.setFont("helvetica", "bold");
    doc.setTextColor(110, 115, 125);
    doc.text(k.toUpperCase(), M, y);
    doc.setFont("helvetica", "normal");
    doc.setTextColor(20, 22, 28);
    doc.text(doc.splitTextToSize(v, W - 2 * M - 130), M + 130, y);
    y += 15;
  }

  for (const s of spec.sections) {
    heading(s.heading);
    s.body?.forEach((b) => para(b));
    if (s.image) {
      const maxW = W - 2 * M;
      const ratio = s.image.height / s.image.width;
      const w = maxW;
      const h = Math.min(w * ratio, H - 2 * M - 30);
      ensure(h + 8);
      doc.addImage(s.image.dataUrl, "PNG", M, y, h / ratio, h);
      y += h + 10;
    }
    if (s.table) {
      const colW = (W - 2 * M) / s.table.head.length;
      ensure(18);
      doc.setFont("helvetica", "bold");
      doc.setFontSize(8.5);
      doc.setTextColor(110, 115, 125);
      s.table.head.forEach((h, i) => doc.text(h, M + i * colW, y));
      y += 12;
      doc.setFont("helvetica", "normal");
      doc.setTextColor(20, 22, 28);
      for (const row of s.table.rows) {
        ensure(13);
        row.forEach((c, i) => doc.text(String(c).slice(0, 34), M + i * colW, y));
        y += 12;
      }
    }
  }

  heading("Methodology");
  REPORT_METHODOLOGY.forEach((m) => para(`• ${m}`));
  heading("Data source");
  spec.sourceLines.forEach((m) => para(m));
  heading("Limitations & ethics");
  REPORT_LIMITATIONS.forEach((m) => para(`• ${m}`));
  para(
    "This system analyzes reported and recorded crime data at aggregate geographic and temporal levels. It does not determine whether an individual is likely to commit a crime, does not profile individuals or communities, and should not be used as the sole basis for policing or resource-allocation decisions. Reported crime data may reflect reporting, recording, and data-collection practices in addition to underlying crime incidence.",
    8.5,
    [90, 95, 105],
  );

  const pages = doc.getNumberOfPages();
  for (let i = 1; i <= pages; i++) {
    doc.setPage(i);
    doc.setFontSize(7.5);
    doc.setTextColor(140, 145, 155);
    doc.text(`BharatCrime GIS · ${spec.dataset.kind === "demo" ? "DEMO DATA — NOT OFFICIAL" : spec.dataset.name} · page ${i}/${pages}`, M, H - 20);
  }
  doc.save(`bharatcrime-report-${Date.now()}.pdf`);
}

export async function imageSize(dataUrl: string): Promise<{ width: number; height: number }> {
  return new Promise((resolve) => {
    const img = new Image();
    img.onload = () => resolve({ width: img.width, height: img.height });
    img.onerror = () => resolve({ width: 1200, height: 800 });
    img.src = dataUrl;
  });
}
