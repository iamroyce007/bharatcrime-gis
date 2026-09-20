import type {
  Category, Choropleth, JusticeCatalog, JusticeDataset, JusticeRates, JusticeTrends, Clusters, CrimeRecord, DataQuality, Dataset, DistrictInfo, DistrictProfile, Distribution, Envelope, Hotspots,
  KdeResult, LayerCatalog, MLRun, MLStatus, MoranSeries, Page, PointClusters, PointCoverage, Ranking, Relationship,
  PopulationCatalog, PopulationIndicator, PopulationProfile,
  RelationshipVariable, SearchHit, SeasonalProfile, StateInfo, Summary, Trends, WeekdayProfile,
} from "@/types/api";

export const API_BASE: string = (import.meta.env.VITE_API_URL as string | undefined) ?? "";

export class ApiError extends Error {
  status: number;
  constructor(status: number, message: string) {
    super(message);
    this.status = status;
    this.name = "ApiError";
  }
}

type Params = Record<string, string | number | boolean | null | undefined>;

export function buildUrl(path: string, params: Params = {}): string {
  const qs = new URLSearchParams();
  for (const [k, v] of Object.entries(params)) {
    if (v === undefined || v === null || v === "") continue;
    qs.set(k, String(v));
  }
  const q = qs.toString();
  return `${API_BASE}${path}${q ? `?${q}` : ""}`;
}

async function parseError(res: Response): Promise<ApiError> {
  let message = `${res.status} ${res.statusText}`;
  try {
    const body = await res.json();
    if (typeof body?.detail === "string") message = body.detail;
    else if (Array.isArray(body?.detail)) message = body.detail.map((d: { msg: string }) => d.msg).join("; ");
  } catch {
    /* non-JSON error body */
  }
  return new ApiError(res.status, message);
}

export async function getJson<T>(path: string, params: Params = {}, init?: RequestInit): Promise<T> {
  let res: Response;
  try {
    res = await fetch(buildUrl(path, params), init);
  } catch {
    throw new ApiError(0, "Cannot reach the BharatCrime GIS API. Is the backend running on port 8000?");
  }
  if (!res.ok) throw await parseError(res);
  return (await res.json()) as T;
}

export async function postJson<T>(path: string, body: unknown): Promise<T> {
  return getJson<T>(path, {}, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) });
}

export const api = {
  health: () => getJson<{ status: string; store_backend: string; datasets: number; version: string }>("/api/health"),
  datasets: () => getJson<Dataset[]>("/api/datasets"),
  categories: () => getJson<Category[]>("/api/categories"),
  states: () => getJson<StateInfo[]>("/api/states"),
  districts: (p: Params) => getJson<Page<DistrictInfo>>("/api/districts", p),
  search: (q: string) => getJson<SearchHit[]>("/api/search", { q }),
  boundaries: (level: "states" | "districts") => getJson<GeoJSON.FeatureCollection>(`/api/geo/${level}.geojson`),
  geographyManifest: () => getJson<Record<string, unknown>>("/api/geo/manifest"),
  summary: (dataset: string) => getJson<Envelope<Summary>>("/api/summary", { dataset }),
  choropleth: (p: Params) => getJson<Envelope<Choropleth>>("/api/crimes/choropleth", p),
  trends: (p: Params) => getJson<Envelope<Trends>>("/api/crimes/trends", p),
  distribution: (p: Params) => getJson<Envelope<Distribution>>("/api/crimes/distribution", p),
  ranking: (p: Params) => getJson<Envelope<Ranking>>("/api/crimes/ranking", p),
  records: (p: Params) => getJson<Page<CrimeRecord>>("/api/crimes", p),
  district: (id: string, p: Params) => getJson<Envelope<DistrictProfile>>(`/api/district/${encodeURIComponent(id)}`, p),
  hotspots: (p: Params) => getJson<Envelope<Hotspots>>("/api/hotspots", p),
  kde: (p: Params) => getJson<Envelope<KdeResult>>("/api/hotspots/kde", p),
  pointCoverage: (dataset: string) => getJson<Envelope<PointCoverage>>("/api/points/coverage", { dataset }),
  moransSeries: (p: Params) => getJson<Envelope<MoranSeries>>("/api/spatial/morans-i", p),
  clusters: (p: Params) => getJson<Envelope<Clusters>>("/api/clusters", p),
  pointClusters: (p: Params) => getJson<Envelope<PointClusters>>("/api/clusters/points", p),
  monthly: (p: Params) => getJson<Envelope<SeasonalProfile>>("/api/temporal/monthly", p),
  weekday: (p: Params) => getJson<Envelope<WeekdayProfile>>("/api/temporal/weekday", p),
  relationshipVariables: (dataset: string) => getJson<Envelope<RelationshipVariable[]>>("/api/spatial-analysis/variables", { dataset }),
  relationship: (p: Params) => getJson<Envelope<Relationship>>("/api/spatial-analysis", p),
  quality: (dataset: string) => getJson<Envelope<DataQuality>>("/api/data-quality", { dataset }),
  layers: (dataset: string) => getJson<Envelope<LayerCatalog>>("/api/layers", { dataset }),
  mlStatus: (dataset: string) => getJson<Envelope<MLStatus>>("/api/ml/status", { dataset }),
  mlTrain: (body: { dataset: string; category: string | null; models: string[]; compute_shap: boolean }) => postJson<Envelope<MLRun>>("/api/ml/train", body),
  mlRun: (run_id: string) => getJson<Envelope<MLRun>>("/api/ml/results", { run_id }),
  mlRuns: (dataset: string) => getJson<{ runs: { run_id: string; created_at: string; params: { category: string } }[] }>("/api/ml/results", { dataset }),
  upload: async (form: FormData) => {
    const res = await fetch(buildUrl("/api/datasets/upload"), { method: "POST", body: form });
    if (!res.ok) throw await parseError(res);
    return res.json() as Promise<{ status: string; dataset_id?: string; report: Record<string, unknown> }>;
  },
  exportUrl: (kind: "csv" | "geojson", p: Params) => buildUrl(`/api/export/${kind}`, p),
  justiceDatasets: () => getJson<JusticeDataset[]>("/api/justice/datasets"),
  justiceCatalog: (dataset?: string) => getJson<Envelope<JusticeCatalog>>("/api/justice/catalog", { dataset }),
  justiceRates: (p: Params) => getJson<Envelope<JusticeRates>>("/api/justice/rates", p),
  justiceTrends: (p: Params) => getJson<Envelope<JusticeTrends>>("/api/justice/trends", p),
  justiceExportUrl: (p: Params) => buildUrl("/api/justice/export.csv", p),
  populationCatalog: () => getJson<PopulationCatalog>("/api/population/catalog"),
  populationIndicator: (p: Params) => getJson<PopulationIndicator>("/api/population/indicator", p),
  populationProfile: (id: string, p: Params) => getJson<PopulationProfile>(`/api/population/profile/${encodeURIComponent(id)}`, p),
  populationExportUrl: (p: Params) => buildUrl("/api/population/export.csv", p),
};
