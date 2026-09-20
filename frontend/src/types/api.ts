export type DatasetKind = "official" | "uploaded" | "demo";
export type Metric = "count" | "rate" | "yoy" | "share" | "density";
export type Level = "state" | "district";

export interface DatasetRef {
  id: string;
  name: string;
  kind: DatasetKind;
  notice: string | null;
}

export interface Envelope<T> {
  dataset: DatasetRef;
  data: T;
  warnings: string[];
}

export interface Page<T> {
  total: number;
  page: number;
  page_size: number;
  items: T[];
}

export interface Dataset {
  dataset_id: string;
  name: string;
  kind: DatasetKind;
  provider: string | null;
  source_url: string | null;
  license: string | null;
  description: string | null;
  geographic_level: string | null;
  limitations: string[];
  notice: string | null;
  imported_at: string | null;
  coverage: { years?: number[]; states_covered?: number; districts_covered?: number; categories?: string[]; records_accepted?: number };
  files: string[];
}

export interface StateInfo {
  id: string;
  name: string;
  type: string;
  area_km2: number;
  label_lon: number;
  label_lat: number;
}

export interface DistrictInfo {
  id: string;
  name: string;
  state_code: string;
  state_name: string;
  area_km2: number;
  label_lon: number;
  label_lat: number;
  geography_version?: string;
  effective_year?: number;
}

export interface Category {
  id: string;
  label: string;
  group: string;
  ipc: string | null;
}

export interface SearchHit {
  id: string;
  name: string;
  level: Level;
  state_code: string;
  state_name?: string;
  bbox?: [number, number, number, number];
}

export interface Summary {
  total_reported_cases: number;
  latest_year: number;
  latest_year_cases: number;
  states_covered: number;
  districts_covered: number;
  crime_categories: number;
  years_available: number[];
  population_available: boolean;
  has_points: boolean;
  has_monthly: boolean;
  national_series: { year: number; count: number }[];
  latest_year_by_category: { category_id: string; label: string; count: number }[];
}

export interface MetricInfo {
  label: string;
  unit: string;
  requires_population: boolean;
}

export interface ChoroplethValue {
  id: string;
  name: string;
  value: number | null;
  count: number;
  rate: number | null;
  population: number | null;
}

export interface Choropleth {
  level: Level;
  year: number;
  category: string;
  metric: Metric;
  metric_info: MetricInfo;
  values: ChoroplethValue[];
  breaks: number[];
  diverging: boolean;
  warnings: string[];
  national_rate: number | null;
}

export interface TrendTest {
  status: "ok" | "insufficient_data";
  n: number;
  method?: string;
  slope_per_year?: number;
  slope_ci95?: [number, number];
  slope_pct_of_mean?: number | null;
  kendall_tau?: number;
  p_value?: number;
  interpretation?: string;
  message?: string;
}

export interface TrendSeries {
  key: string;
  id: string;
  name: string;
  category: string;
  category_label: string;
  points: { year: number; value: number | null; count: number }[];
  pct_change_first_last: number | null;
  trend: TrendTest;
}

export interface Trends {
  metric: string;
  metric_info: MetricInfo;
  series: TrendSeries[];
}

export interface Distribution {
  years: [number, number];
  level: string;
  id: string | null;
  total: number;
  mean_population: number | null;
  categories: { category_id: string; label: string; group: string; count: number; share: number; rate_per_100k_per_year: number | null }[];
}

export interface RankingRow {
  id: string;
  name: string;
  state_code: string;
  state_name: string;
  year: number;
  count: number;
  population: number | null;
  rate: number | null;
  yoy: number | null;
  share: number | null;
  density: number | null;
}

export interface Ranking {
  total: number;
  page: number;
  page_size: number;
  rows: RankingRow[];
  note: string;
}

export interface CompositionRow {
  category_id: string;
  label: string;
  count: number;
  share: number | null;
  state_share: number | null;
  national_share: number | null;
}

export interface DistrictProfile {
  district_id: string;
  name: string;
  state_code: string;
  state_name: string;
  area_km2: number;
  geography_version: string | null;
  year: number;
  population: number | null;
  reported_cases: number;
  rate_per_100k: number | null;
  state_rate_per_100k: number | null;
  national_rate_per_100k: number | null;
  population_note: string | null;
  composition: CompositionRow[];
  history: { year: number; count: number; population: number | null; rate: number | null }[];
  trend: TrendTest;
  neighbours: { district_id: string; name: string }[];
  similar_districts: { district_id: string; name: string; state_code: string; cosine_similarity: number; jensen_shannon_distance: number }[];
  similarity_method: string;
}

export interface GlobalMoran {
  I: number;
  expected_I: number;
  variance_normal: number;
  z_normal: number;
  p_normal: number;
  p_permutation: number | null;
  permutations: number;
  n: number;
}

export interface HotspotResult {
  district_id: string;
  name?: string;
  value: number | null;
  z?: number | null;
  p?: number | null;
  q?: number | null;
  local_i?: number | null;
  p_sim?: number | null;
  quadrant?: string | null;
  classification: string;
}

export interface Hotspots {
  method: string;
  year: number;
  metric: string;
  classes: Record<string, string>;
  class_counts: Record<string, number>;
  results: HotspotResult[];
  global_morans_i?: GlobalMoran;
  weights?: { type: string; islands_connected: string[] };
  multiple_testing?: string;
  tooltip?: string;
  alpha?: number;
  permutations?: number;
}

export interface MoranSeries {
  metric: string;
  series: (GlobalMoran & { year: number })[];
  interpretation: string;
}

export interface KdeResult {
  status: "ok" | "insufficient_data";
  message?: string;
  n_points?: number;
  bandwidth_m?: number;
  bandwidth_rule?: string;
  cell_size_m?: number;
  peak_density_per_km2?: number;
  type: "FeatureCollection";
  features: GeoJSON.Feature[];
}

export interface PointCoverage {
  available: boolean;
  total?: number;
  years?: number[];
  districts: { district_id: string; name: string; n: number; bbox: [number, number, number, number] }[];
}

export interface ClusterProfile {
  label: number;
  name: string;
  size: number;
  feature_means: Record<string, number>;
  feature_z_means: Record<string, number>;
  distinguishing_features: { feature: string; z_mean: number; direction: string }[];
  summary: string;
}

export interface Clusters {
  status: "ok" | "insufficient_data";
  message?: string;
  method: string;
  k?: number;
  k_selection?: string;
  silhouette?: number;
  silhouette_non_noise?: number | null;
  n_clusters?: number;
  noise?: number;
  eps?: number;
  min_samples?: number;
  min_cluster_size?: number;
  diagnostics?: { k: number; silhouette: number }[];
  profiles: ClusterProfile[];
  year: number;
  features: string[];
  preprocessing: string;
  assignments: { district_id: string; name: string; label: number; cluster: string; pc1: number; pc2: number }[];
  excluded_districts: string[];
  pca: { explained_variance: number[]; loadings: Record<string, [number, number]> };
  note: string;
}

export interface PointClusters {
  status: "ok" | "insufficient_data";
  message?: string;
  method?: string;
  eps_m?: number;
  min_samples?: number;
  n_clusters?: number;
  noise?: number;
  clusters?: { label: number; name: string; size: number; centroid: [number, number]; bbox: number[] }[];
  points?: { lon: number; lat: number; label: number }[];
}

export interface SeasonalProfile {
  status: "ok" | "insufficient_data";
  message?: string;
  n_months?: number;
  monthly_index?: { month: string; index: number | null }[];
  series?: { date: string; count: number | null }[];
  stl?: { method: string; seasonal_strength: number; components: { date: string; trend: number; seasonal: number; resid: number }[] } | null;
  month_effect_test?: { method: string; H: number; p_value: number };
  note?: string;
}

export interface WeekdayProfile {
  status: "ok" | "insufficient_data";
  message?: string;
  n?: number;
  counts?: { day: string; count: number; share: number }[];
  test?: { method: string; chi2: number; p_value: number; interpretation: string };
}

export interface RelationshipVariable {
  id: string;
  label: string;
  source: string;
}

export interface Relationship {
  status: "ok" | "insufficient_data";
  message?: string;
  n: number;
  transform: { x: string; y: string };
  pearson: { r: number; p_value: number; ci95: [number, number] };
  spearman: { rho: number; p_value: number };
  ols: { formula: string; coef: number; intercept: number; std_err_hc3: number; p_value: number; ci95: [number, number]; r_squared: number; aic: number; interpretation: string | null };
  scatter: { district_id: string; name: string; x: number; y: number }[];
  fit_line: { x: number; y: number }[];
  residual_morans_i?: { I: number; z: number; p_permutation: number | null; interpretation: string };
  causation_note: string;
  year: number;
  variable: string;
  response: string;
}

export interface ModelMetrics {
  mae: number;
  rmse: number;
  r2: number | null;
  poisson_deviance: number;
  wape_pct: number | null;
  n: number;
}

export interface ModelResult {
  model: string;
  label: string;
  family: string;
  status: "ok" | "error";
  message?: string;
  validation?: ModelMetrics;
  test?: ModelMetrics;
  cross_validation?: { folds: (ModelMetrics & { train_years: [number, number]; validation_year: number })[]; mean_mae: number | null; mean_rmse: number | null };
}

export interface MLRun {
  run_id: string;
  kind: "ml";
  dataset_id: string;
  created_at: string;
  status: "complete" | "unavailable";
  message?: string;
  params: { category: string; models: string[]; target: string };
  disclaimer: string;
  xgboost: { available: boolean; message: string | null };
  split?: { training_period: [number, number]; train_years: number[]; validation_period: number; test_period: number };
  features?: string[];
  unit_counts?: { districts: number; rows: number };
  models?: ModelResult[];
  selected_model?: { model: string; criterion: string };
  feature_importance?: Record<string, { feature: string; importance: number }[]>;
  shap?: {
    status: string;
    message?: string;
    model?: string;
    n_explained?: number;
    output_space?: string;
    expected_value?: number;
    global?: { feature: string; mean_abs_shap: number }[];
    beeswarm?: { feature: string; points: { shap: number; value: number | null }[] }[];
    per_unit?: { district_id: string; year: number; contributions: { feature: string; value: number | null; shap: number }[] }[];
  };
  test_predictions?: { district_id: string; name?: string; year: number; count: number; predicted: number; residual: number; model: string }[];
  warnings?: string[];
}

export interface MLStatus {
  years_available: number[];
  xgboost: { available: boolean; message: string | null };
  min_years_required: number;
  available: boolean;
  message: string | null;
}

export interface DataQuality {
  dataset: DatasetRef;
  rows_imported: number | null;
  records_accepted: number;
  detected_layout: string | null;
  missing_geographic_values: number | null;
  non_territorial_units: string[];
  missing_population_values: number;
  districts_missing_population: { district_id: string; name: string }[];
  duplicate_records: number | null;
  invalid_year_rows: number | null;
  missing_count_values: number | null;
  invalid_count_values: number | null;
  invalid_coordinates: number | null;
  unknown_districts: { district: string; state_code: string; years: number[] }[];
  unknown_states: string[];
  matches_for_review: { input: string; state_code: string; year: number; matched_id: string; method: string; score: number; notes: string[] }[];
  district_match_methods: Record<string, number>;
  unmapped_columns: string[];
  year_coverage: number[];
  state_year_matrix: { state_code: string; year: number; count: number }[];
  crime_categories: string[];
  boundary_districts_without_records: number;
  warnings: string[];
  errors: string[];
}

export interface CrimeRecord {
  state_code: string;
  district_id: string | null;
  unit_name: string;
  year: number;
  category_id: string;
  count: number;
  match_method: string;
}

export interface LayerCatalog {
  district_variables: RelationshipVariable[];
  vector: { id: string; label: string; geometry: string; available: boolean; source: string; how_to_import: string }[];
  raster: { id: string; label: string; geometry: string; available: boolean; how_to_import: string }[];
  note: string;
}

export interface JusticeRateInfo {
  id: string;
  label: string;
  unit: string;
  stage?: string;
  definition: string;
  caveat: string;
  available?: boolean;
  reason?: string | null;
}

export interface JusticeCatalog {
  dataset: DatasetRef;
  years: number[];
  levels: Level[];
  categories: { id: string; label: string }[];
  measures: { id: string; label: string }[];
  rates: JusticeRateInfo[];
  sources: { source: string | null; stage: string | null; years: number[] | null; records_accepted: number | null; rate_validation: { checked: number; mismatches: number; examples: { rate: string; state_code: string; year: number; published: number; recomputed: number }[] } | null; warnings: string[] | null }[];
  provenance: { provider: string | null; source_url: string | null; license: string | null; imported_at: string | null; kind: DatasetKind; notice: string | null };
  ethics_note: string;
}

export interface JusticeRateValue {
  id: string;
  name: string;
  value: number | null;
  numerator: number | null;
  denominator: number | null;
  published: number | null;
}

export interface JusticeRates {
  rate: JusticeRateInfo;
  year: number;
  level: Level;
  category: string;
  years_available: number[];
  values: JusticeRateValue[];
  breaks: number[];
  national: { value: number; numerator: number; denominator: number } | null;
  warnings: string[];
  ethics_note: string;
  aggregation: string;
}

export interface JusticeTrends {
  rate: JusticeRateInfo;
  category: string;
  level: Level;
  series: { id: string; name: string; points: { year: number; value: number | null; numerator: number | null; denominator: number | null }[] }[];
}

export interface JusticeDataset {
  dataset_id: string;
  name: string;
  kind: DatasetKind;
  provider: string | null;
  notice: string | null;
  justice_coverage: { records: number; years: number[]; states_covered: number; measures: string[] } | null;
}

export interface PopulationIndicatorInfo {
  id: string;
  label: string;
  unit: string;
  levels: string[];
  decimals: number;
  description: string;
  estimated: boolean;
}

export interface PopulationSource {
  id: string;
  title: string;
  publisher: string;
  url: string;
  reference_date: string;
  tables?: string[];
  note?: string;
}

export interface PopulationCatalog {
  years: number[];
  current_year: number;
  indicators: PopulationIndicatorInfo[];
  levels: {
    state: { count: number; years: number[]; source: string };
    district: { count: number; with_census_2011: number; without_census_2011: number; year: number; source: string };
  };
  sources: PopulationSource[];
  caveats: string[];
  ethics_note: string;
  built_at: string;
  license: string;
}

export interface PopulationValue {
  id: string;
  name: string;
  state_code: string;
  value: number | null;
}

export interface PopulationIndicator {
  indicator: PopulationIndicatorInfo;
  level: Level;
  year: number;
  as_of: string;
  basis: string;
  values: PopulationValue[];
  breaks: number[];
  summary: { areas: number; with_data: number; min: number | null; max: number | null; median: number | null; total: number | null };
  ethics_note: string;
  warnings: string[];
}

export interface PopulationProfile {
  id: string;
  name: string;
  level: Level;
  as_of: string;
  state_code: string;
  indicators: (PopulationIndicatorInfo & { value: number | null; rank: number | null; of: number })[];
  ethics_note: string;
}
