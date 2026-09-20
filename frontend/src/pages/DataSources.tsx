import { ExternalLink } from "lucide-react";
import { PageHeader } from "@/components/PageHeader";
import { Badge, Card, CardHeader, ErrorState, LoadingBlock } from "@/components/ui/primitives";
import { useDatasets } from "@/hooks/queries";

export const REFERENCE_SOURCES = [
  { dataset: "Crime in India (annual)", provider: "National Crime Records Bureau (NCRB), Ministry of Home Affairs", coverage: "All States/UTs, 53 metropolitan cities, districts (selected tables)", level: "State, city, district / police district", period: "1953–present (district tables from 2001)", license: "Government of India publication", url: "https://www.ncrb.gov.in/crime-in-india.html", limitations: "Counts registered FIRs under the 'principal offence rule'; subject to under-reporting and varying registration practices." },
  { dataset: "District-wise crimes under IPC / SLL", provider: "NCRB via Open Government Data Platform India", coverage: "District / police district", level: "District", period: "2001–2014 and later releases", license: "Government Open Data License – India (GODL)", url: "https://www.data.gov.in/", limitations: "Commissionerates and railway police reported as separate units; boundary changes over time." },
  { dataset: "Crime in India — police & court disposal, persons arrested (Tables 17A.2, 18A.2, 19A.6)", provider: "National Crime Records Bureau (NCRB), Ministry of Home Affairs", coverage: "All 36 States/UTs, IPC crimes", level: "State/UT", period: "2023 edition (earlier years published as PDF)", license: "Government of India publication", url: "https://www.ncrb.gov.in/crime-in-india-table-content.html", limitations: "Disposals include backlog from earlier years; persons counted per case. Published directly by NCRB as .xlsx — no API key needed (scripts/ingestion/fetch_ncrb_tables.py)." },
  { dataset: "Crime in India — district-wise IPC crimes", provider: "National Crime Records Bureau (NCRB), Ministry of Home Affairs", coverage: "959 police districts across 36 States/UTs", level: "District / police district", period: "2023 edition", license: "Government of India publication", url: "https://www.ncrb.gov.in/crime-in-india-additional-table.html", limitations: "NCRB reports by police district, not revenue district: commissionerates and rural/city units are folded into their revenue district and summed. 725 of 735 districts matched; districts created after the 2021 boundary vintage are reported and left unmatched rather than estimated." },
  { dataset: "Census of India — Primary Census Abstract", provider: "Office of the Registrar General & Census Commissioner", coverage: "640 districts (638 matched to current boundaries)", level: "State, district, sub-district, village/town", period: "2011 (latest completed census)", license: "Government of India", url: "https://censusindia.gov.in/census.website/data/census-tables", limitations: "Enumerated counts, so district detail is fixed at 2011: districts created since have no Census figure. Population denominators after 2011 come from the projections below. SC/ST columns are deliberately not imported." },
  { dataset: "Population Projections for India and States 2011–2036", provider: "Report of the Technical Group on Population Projections, National Commission on Population, Ministry of Health & Family Welfare", coverage: "36 States/UTs, every year 2011–2036", level: "State/UT", period: "Published July 2020; reference date 1 March of each year", license: "Government of India", url: "https://main.mohfw.gov.in/sites/default/files/Population%20Projection%20Report%202011-2036%20-%20upload_compressed_0.pdf", limitations: "Projections, not an enumeration — the same series the Registrar General and NCRB use as a rate denominator between censuses. No district detail; district figures here are Census 2011 or a clearly-labelled scaled estimate." },
  { dataset: "Local Government Directory (LGD)", provider: "Ministry of Panchayati Raj", coverage: "Administrative units and codes", level: "State, district, sub-district", period: "Continuously updated", license: "Government of India", url: "https://lgdirectory.gov.in/", limitations: "Codes and names change with reorganisations." },
  { dataset: "geoBoundaries India ADM1 / ADM2", provider: "William & Mary geoLab (DataMeet, ECI, Pathways/LGD derived)", coverage: "36 States/UTs, 735 districts", level: "State, district", period: "ADM1 ≈2020 · ADM2 2021", license: "CC BY 2.5 IN (ADM1) · ODbL 1.0 (ADM2)", url: "https://www.geoboundaries.org/", limitations: "Open boundaries for statistical aggregation — not an authoritative depiction of India's borders. Use Survey of India maps for official purposes." },
  { dataset: "Survey of India administrative boundaries", provider: "Survey of India, Department of Science & Technology", coverage: "National", level: "State, district", period: "Current", license: "National Geospatial Policy 2022 terms", url: "https://onlinemaps.surveyofindia.gov.in/", limitations: "Access/licence terms apply; recommended for authoritative external boundaries." },
  { dataset: "OpenStreetMap", provider: "OpenStreetMap contributors", coverage: "Roads, transit, POIs", level: "Feature-level", period: "Continuously updated", license: "ODbL 1.0", url: "https://www.openstreetmap.org/", limitations: "Completeness varies strongly between urban and rural areas." },
  { dataset: "VIIRS Night-time Lights", provider: "Earth Observation Group, Colorado School of Mines", coverage: "Global rasters", level: "~500 m grid", period: "2012–present", license: "CC BY 4.0", url: "https://eogdata.mines.edu/products/vnl/", limitations: "Proxy for economic activity/urbanisation; blooming and saturation in cities." },
  { dataset: "Bhuvan Land Use / Land Cover", provider: "ISRO – National Remote Sensing Centre", coverage: "India", level: "1:50,000 / 1:250,000", period: "2005–06, 2011–12, 2015–16", license: "NRSC data policy", url: "https://bhuvan.nrsc.gov.in/", limitations: "Classification schemes and years differ between releases." },
];

const TONE = { official: "ok", uploaded: "teal", demo: "accent" } as const;

export default function DataSources() {
  const { data, isLoading, error, refetch } = useDatasets();
  return (
    <div>
      <PageHeader eyebrow="Reference" title="Data Sources" description="Every dataset loaded in this instance, and the official sources the ingestion pipeline is designed for. Official, uploaded and demonstration data are always kept separate." />
      <div className="flex flex-col gap-6 p-6">
        <section>
          <h2 className="mb-3 text-[15px] font-semibold">Loaded datasets</h2>
          {isLoading ? <LoadingBlock /> : error ? <ErrorState error={error} onRetry={refetch} /> : (
            <div className="grid gap-4 xl:grid-cols-2">
              {data?.map((d) => (
                <Card key={d.dataset_id}>
                  <CardHeader title={d.name} eyebrow={d.dataset_id} actions={<Badge tone={TONE[d.kind]}>{d.kind}</Badge>} />
                  <dl className="grid grid-cols-[140px_1fr] gap-x-4 gap-y-1.5 px-4 py-3 text-[12.5px]">
                    {d.notice && <><dt className="text-muted">Notice</dt><dd className="font-semibold text-accent">{d.notice}</dd></>}
                    <dt className="text-muted">Provider</dt><dd>{d.provider ?? "—"}</dd>
                    <dt className="text-muted">Coverage</dt><dd>{d.coverage.states_covered} States/UTs · {d.coverage.districts_covered} districts · {d.coverage.records_accepted?.toLocaleString("en-IN")} records</dd>
                    <dt className="text-muted">Geographic level</dt><dd>{d.geographic_level}</dd>
                    <dt className="text-muted">Time period</dt><dd>{d.coverage.years?.[0]}–{d.coverage.years?.[d.coverage.years.length - 1]}</dd>
                    <dt className="text-muted">Licence / source</dt><dd>{d.license ?? "—"} {d.source_url && <a className="text-accent underline" href={d.source_url} target="_blank" rel="noreferrer">link</a>}</dd>
                    <dt className="text-muted">Last imported</dt><dd className="num">{d.imported_at ? new Date(d.imported_at).toLocaleString("en-IN") : "—"}</dd>
                    <dt className="text-muted">Limitations</dt><dd><ul className="list-disc pl-4 text-ink-2">{d.limitations.map((l) => <li key={l}>{l}</li>)}</ul></dd>
                  </dl>
                </Card>
              ))}
            </div>
          )}
        </section>
        <section>
          <h2 className="mb-1 text-[15px] font-semibold">Source registry</h2>
          <p className="mb-3 text-[13px] text-muted">Government of India sources are prioritised. Import them with <code className="num text-ink-2">scripts/ingestion/import_ncrb.py</code>; nothing below is bundled except geoBoundaries geometry.</p>
          <Card className="overflow-x-auto">
            <table className="w-full min-w-[1000px] text-[12.5px]">
              <thead className="text-left text-muted"><tr className="border-b border-line">{["Dataset", "Provider", "Coverage", "Geographic level", "Time period", "Licence", "Limitations"].map((h) => <th key={h} className="px-4 py-2 font-medium">{h}</th>)}</tr></thead>
              <tbody>
                {REFERENCE_SOURCES.map((s) => (
                  <tr key={s.dataset} className="border-b border-line/60 align-top">
                    <td className="px-4 py-2"><a href={s.url} target="_blank" rel="noreferrer" className="inline-flex items-center gap-1 font-medium text-ink hover:text-accent">{s.dataset}<ExternalLink className="size-3" /></a></td>
                    <td className="px-4 py-2 text-ink-2">{s.provider}</td>
                    <td className="px-4 py-2 text-ink-2">{s.coverage}</td>
                    <td className="px-4 py-2 text-ink-2">{s.level}</td>
                    <td className="px-4 py-2 text-ink-2">{s.period}</td>
                    <td className="px-4 py-2 text-ink-2">{s.license}</td>
                    <td className="px-4 py-2 text-muted">{s.limitations}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </Card>
        </section>
      </div>
    </div>
  );
}
