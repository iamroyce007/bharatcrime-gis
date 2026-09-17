import { useMutation, useQueryClient } from "@tanstack/react-query";
import { CheckCircle2, FileUp, TriangleAlert } from "lucide-react";
import { useMemo, useState } from "react";
import { PageHeader } from "@/components/PageHeader";
import { CategorySelect, StateSelect } from "@/components/filters/Filters";
import { Badge, Button, Callout, Card, CardHeader, EmptyState, ErrorState, LoadingBlock, Select, Stat, Tabs, TabsContent, TabsList, TabsTrigger, Warnings } from "@/components/ui/primitives";
import { useActiveDataset, useAnalysis, useYears } from "@/hooks/queries";
import { api } from "@/services/api";
import { useFilters } from "@/store/filters";
import type { DataQuality } from "@/types/api";
import { fmtInt } from "@/utils/format";

export default function DataExplorer() {
  return (
    <div>
      <PageHeader eyebrow="Explore" title="Data Explorer" description="Inspect imported records, audit data quality and geographic matching, and upload aggregate tables for validation." />
      <Tabs defaultValue="quality">
        <div className="border-b border-line px-6">
          <TabsList className="border-b-0">
            <TabsTrigger value="quality">Data quality</TabsTrigger>
            <TabsTrigger value="records">Records</TabsTrigger>
            <TabsTrigger value="upload">Upload</TabsTrigger>
          </TabsList>
        </div>
        <TabsContent value="quality" className="outline-none"><QualityPanel /></TabsContent>
        <TabsContent value="records" className="outline-none"><RecordsPanel /></TabsContent>
        <TabsContent value="upload" className="outline-none"><UploadPanel /></TabsContent>
      </Tabs>
    </div>
  );
}

function QualityPanel() {
  const { dataset } = useActiveDataset();
  const q = useAnalysis(["quality", dataset?.dataset_id], () => api.quality(dataset!.dataset_id), !!dataset);
  if (q.isLoading) return <LoadingBlock className="h-96" />;
  if (q.error) return <ErrorState error={q.error} className="h-96" onRetry={q.refetch} />;
  const d = q.data!.data;
  const tile = (label: string, value: number | null | undefined, good = 0, info?: string) => (
    <Card className="px-4 py-3">
      <Stat label={label} info={info} value={<span className={value !== null && value !== undefined && value > good ? "text-warn" : "text-ink"}>{value === null || value === undefined ? "—" : fmtInt(value)}</span>} />
    </Card>
  );
  return (
    <div className="flex flex-col gap-4 p-6">
      <Warnings items={[...d.errors, ...d.warnings]} />
      <div className="grid grid-cols-2 gap-3 md:grid-cols-3 xl:grid-cols-6">
        {tile("Rows imported", d.rows_imported, Infinity, `Source rows read (${d.detected_layout} layout)`)}
        {tile("Records accepted", d.records_accepted, Infinity, "Unit × year × category records after validation")}
        {tile("Missing geographic values", d.missing_geographic_values, 0, "Records without a district boundary (e.g. GRP/railway police). Kept in state totals only.")}
        {tile("Missing population values", d.missing_population_values, 0, "Districts with records but no population denominator: rates are not computed for them.")}
        {tile("Duplicate records", d.duplicate_records, 0, "Exact duplicates of (state, unit, year, category): first kept, never summed.")}
        {tile("Invalid coordinates", d.invalid_coordinates, 0, "Point records outside India's bounding box or missing coordinates.")}
        {tile("Unknown districts", d.unknown_districts.length, 0)}
        {tile("Unknown states", d.unknown_states.length, 0)}
        {tile("Invalid year rows", d.invalid_year_rows, 0)}
        {tile("Invalid counts", (d.invalid_count_values ?? 0) + (d.missing_count_values ?? 0), 0, "Negative, fractional or non-numeric counts (excluded, not zero-filled).")}
        {tile("Boundary districts w/o records", d.boundary_districts_without_records, 0)}
        {tile("Crime categories", d.crime_categories.length, Infinity)}
      </div>

      <div className="grid gap-4 xl:grid-cols-2">
        <Card>
          <CardHeader title="Geographic matching" eyebrow="crime dataset → state normalisation → district normalisation → boundary matching → validation" />
          <div className="flex flex-wrap gap-2 px-4 py-3">
            {Object.entries(d.district_match_methods).map(([m, n]) => <Badge key={m} tone={m === "unmatched" ? "danger" : m === "exact" ? "ok" : m === "non_territorial" ? "neutral" : "accent"}>{m.replace("_", " ")} · {fmtInt(n)}</Badge>)}
          </div>
          <div className="border-t border-line px-4 py-2 text-[12px] font-semibold">Unknown districts (not imported)</div>
          {d.unknown_districts.length === 0 ? <div className="px-4 pb-3 text-[12px] text-muted">None.</div> : (
            <ul className="max-h-40 overflow-y-auto px-4 pb-3 text-[12px]">
              {d.unknown_districts.map((u) => <li key={u.state_code + u.district} className="flex justify-between py-0.5"><span className="text-ink-2">{u.district}</span><span className="num text-muted">{u.state_code} · {u.years.join(", ")}</span></li>)}
            </ul>
          )}
          <div className="border-t border-line px-4 py-2 text-[12px] font-semibold">Matches flagged for review</div>
          {d.matches_for_review.length === 0 ? <div className="px-4 pb-3 text-[12px] text-muted">None.</div> : (
            <ul className="max-h-48 overflow-y-auto px-4 pb-3 text-[12px]">
              {d.matches_for_review.map((m, i) => (
                <li key={i} className="border-b border-line/50 py-1">
                  <div className="flex justify-between"><span className="text-ink-2">"{m.input}" → <span className="text-ink">{m.matched_id}</span></span><Badge tone="accent">{m.method}</Badge></div>
                  <div className="text-muted">{m.notes.join(" ")}</div>
                </li>
              ))}
            </ul>
          )}
          {d.non_territorial_units.length > 0 && <div className="border-t border-line px-4 py-2 text-[12px] text-muted">Non-territorial police units: {d.non_territorial_units.join(", ")}</div>}
        </Card>
        <Card>
          <CardHeader title="Population denominators" eyebrow="rates disabled where missing" />
          <div className="px-4 py-3 text-[12.5px]">
            {d.districts_missing_population.length === 0 ? <div className="flex items-center gap-2 text-ok"><CheckCircle2 className="size-4" /> Every district with records has a population value.</div> : (
              <>
                <div className="mb-2 flex items-center gap-2 text-warn"><TriangleAlert className="size-4" /> ⚠ Population denominator unavailable for {d.districts_missing_population.length} districts. Rate calculation disabled for them — shown as "no data", never zero.</div>
                <div className="flex flex-wrap gap-1.5">{d.districts_missing_population.map((x) => <Badge key={x.district_id} tone="neutral">{x.name}</Badge>)}</div>
              </>
            )}
          </div>
          <CardHeader title="Year coverage" eyebrow="recorded cases by state × year" className="border-t" />
          <CoverageMatrix d={d} />
        </Card>
      </div>
    </div>
  );
}

function CoverageMatrix({ d }: { d: DataQuality }) {
  const states = Array.from(new Set(d.state_year_matrix.map((r) => r.state_code))).sort();
  const years = d.year_coverage;
  const lookup = useMemo(() => new Map(d.state_year_matrix.map((r) => [`${r.state_code}-${r.year}`, r.count])), [d]);
  return (
    <div className="max-h-80 overflow-auto px-4 py-3">
      <table className="text-[10.5px]">
        <thead><tr><th />{years.map((y) => <th key={y} className="num px-0.5 font-normal text-muted">{String(y).slice(2)}</th>)}</tr></thead>
        <tbody>
          {states.map((s) => (
            <tr key={s}>
              <td className="num pr-2 text-muted">{s}</td>
              {years.map((y) => {
                const v = lookup.get(`${s}-${y}`);
                return <td key={y} className="p-0.5"><div title={`${s} ${y}: ${v ?? "no records"}`} className={`h-3 w-5 rounded-[2px] ${v ? "bg-teal/70" : "bg-danger/40"}`} /></td>;
              })}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

function RecordsPanel() {
  const { dataset } = useActiveDataset();
  const { years } = useYears();
  const [year, setYear] = useState<number | null>(null);
  const [state, setState] = useState<string | null>(null);
  const [cat, setCat] = useState<string | null>(null);
  const [q, setQ] = useState("");
  const [page, setPage] = useState(1);
  const size = 50;
  const rec = useAnalysis(["records", dataset?.dataset_id, year, state, cat, q, page], () => api.records({ dataset: dataset?.dataset_id, year, state_code: state, category: cat, q, page, page_size: size }), !!dataset);
  const pages = Math.max(1, Math.ceil((rec.data?.total ?? 0) / size));
  return (
    <div className="p-6">
      <Card className="overflow-hidden">
        <div className="flex flex-wrap items-end gap-3 border-b border-line px-4 py-3">
          <div className="w-24"><Select label="Year" value={year ?? ""} onChange={(e) => { setYear(e.target.value ? Number(e.target.value) : null); setPage(1); }}><option value="">All</option>{years.map((y) => <option key={y}>{y}</option>)}</Select></div>
          <div className="w-48"><StateSelect value={state} onChange={(v) => { setState(v); setPage(1); }} /></div>
          <div className="w-56"><CategorySelect value={cat} onChange={(v) => { setCat(v); setPage(1); }} /></div>
          <label className="flex flex-col gap-1"><span className="eyebrow">Reporting unit</span><input value={q} onChange={(e) => { setQ(e.target.value); setPage(1); }} placeholder="e.g. Pune" className="h-8 rounded-md border border-line bg-elevated px-2.5 text-[13px] outline-none focus:border-accent" /></label>
          <div className="ml-auto text-[12px] text-muted">{rec.data ? `${fmtInt(rec.data.total)} records` : ""}</div>
        </div>
        <div className="overflow-x-auto">
          <table className="w-full min-w-[760px] text-[12.5px]">
            <thead className="text-left text-muted"><tr className="border-b border-line">{["State", "Reporting unit (as published)", "Matched district", "Match", "Year", "Category", "Count"].map((h) => <th key={h} className="px-4 py-2 font-medium">{h}</th>)}</tr></thead>
            <tbody>
              {rec.isLoading && <tr><td colSpan={7}><LoadingBlock /></td></tr>}
              {rec.error && <tr><td colSpan={7}><ErrorState error={rec.error} /></td></tr>}
              {rec.data?.items.length === 0 && <tr><td colSpan={7}><EmptyState title="No records match these filters" /></td></tr>}
              {rec.data?.items.map((r, i) => (
                <tr key={i} className="border-b border-line/60 hover:bg-panel-2">
                  <td className="num px-4 py-1.5">{r.state_code}</td>
                  <td className="px-4 py-1.5 text-ink-2">{r.unit_name}</td>
                  <td className="num px-4 py-1.5 text-muted">{r.district_id ?? "— (state total only)"}</td>
                  <td className="px-4 py-1.5"><Badge tone={r.match_method === "exact" ? "ok" : r.match_method === "non_territorial" ? "neutral" : "accent"}>{r.match_method}</Badge></td>
                  <td className="num px-4 py-1.5">{r.year}</td>
                  <td className="px-4 py-1.5 text-ink-2">{r.category_id.replace(/_/g, " ")}</td>
                  <td className="num px-4 py-1.5 text-right">{fmtInt(r.count)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
        <div className="flex items-center justify-end gap-2 border-t border-line px-4 py-2 text-[12px] text-muted">
          <Button size="sm" variant="ghost" disabled={page <= 1} onClick={() => setPage(page - 1)}>Prev</Button>
          <span className="num">{page} / {pages}</span>
          <Button size="sm" variant="ghost" disabled={page >= pages} onClick={() => setPage(page + 1)}>Next</Button>
        </div>
      </Card>
    </div>
  );
}

function UploadPanel() {
  const [file, setFile] = useState<File | null>(null);
  const [name, setName] = useState("");
  const [provider, setProvider] = useState("");
  const [source, setSource] = useState("");
  const setDataset = useFilters((s) => s.setDataset);
  const qc = useQueryClient();
  const upload = useMutation({
    mutationFn: () => {
      const form = new FormData();
      form.append("file", file!);
      form.append("name", name);
      if (provider) form.append("provider", provider);
      if (source) form.append("source_url", source);
      return api.upload(form);
    },
    onSuccess: (r) => { if (r.dataset_id) { qc.invalidateQueries({ queryKey: ["datasets"] }); } },
  });
  const report = upload.data?.report as Record<string, unknown> | undefined;
  return (
    <div className="grid gap-4 p-6 xl:grid-cols-2">
      <Card>
        <CardHeader title="Upload an aggregate table" eyebrow="CSV / XLSX · validated with the same importer as the CLI" />
        <form className="flex flex-col gap-3 px-4 py-4" onSubmit={(e) => { e.preventDefault(); upload.mutate(); }}>
          <label className="flex cursor-pointer flex-col items-center justify-center gap-2 rounded-md border border-dashed border-line-strong bg-panel-2 px-4 py-8 text-center text-[13px] text-ink-2 hover:border-accent">
            <FileUp className="size-5 text-accent" />
            {file ? <span className="num">{file.name} ({(file.size / 1024).toFixed(0)} KB)</span> : <span>Choose a file — wide NCRB layout (STATE/UT, DISTRICT, YEAR, MURDER, THEFT…) or long layout (state, district, year, category, count)</span>}
            <input type="file" accept=".csv,.xlsx,.xls" className="hidden" onChange={(e) => setFile(e.target.files?.[0] ?? null)} />
          </label>
          <label className="flex flex-col gap-1"><span className="eyebrow">Dataset name *</span><input required value={name} onChange={(e) => setName(e.target.value)} className="h-8 rounded-md border border-line bg-elevated px-2.5 text-[13px] outline-none focus:border-accent" /></label>
          <label className="flex flex-col gap-1"><span className="eyebrow">Provider (as stated)</span><input value={provider} onChange={(e) => setProvider(e.target.value)} className="h-8 rounded-md border border-line bg-elevated px-2.5 text-[13px] outline-none focus:border-accent" /></label>
          <label className="flex flex-col gap-1"><span className="eyebrow">Source URL</span><input value={source} onChange={(e) => setSource(e.target.value)} className="h-8 rounded-md border border-line bg-elevated px-2.5 text-[13px] outline-none focus:border-accent" /></label>
          <Callout>Only aggregate statistics are accepted. Columns that look like personal data (names of accused/victims, addresses, Aadhaar, caste, religion) cause the upload to be rejected. Uploads are stored as a separate <b>uploaded</b> dataset and never merged with official or demo data.</Callout>
          <Button type="submit" variant="primary" disabled={!file || !name} loading={upload.isPending}>Validate & import</Button>
        </form>
      </Card>
      <Card>
        <CardHeader title="Import report" eyebrow={upload.data ? upload.data.status : "awaiting upload"} />
        <div className="px-4 py-3 text-[12.5px]">
          {upload.error && <ErrorState error={upload.error} />}
          {!upload.data && !upload.error && <EmptyState title="No upload yet" />}
          {upload.data && (
            <div className="flex flex-col gap-3">
              {upload.data.status === "imported" ? <Callout tone="accent" title="Imported as a separate 'uploaded' dataset">{upload.data.dataset_id} <Button size="sm" variant="outline" className="ml-2" onClick={() => setDataset(upload.data!.dataset_id!)}>Switch to it</Button></Callout> : <Callout tone="warn" title="Rejected">The file could not be imported. See errors below.</Callout>}
              <Warnings items={[...((report?.errors as string[]) ?? []), ...((report?.warnings as string[]) ?? [])]} />
              <pre className="num max-h-96 overflow-auto rounded-md border border-line bg-panel-2 p-3 text-[11px] leading-relaxed text-ink-2">{JSON.stringify(report, null, 2)}</pre>
            </div>
          )}
        </div>
      </Card>
    </div>
  );
}
