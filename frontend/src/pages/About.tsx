import { useQuery } from "@tanstack/react-query";
import { Link } from "react-router-dom";
import { PageHeader } from "@/components/PageHeader";
import { Badge, Card, CardHeader } from "@/components/ui/primitives";
import { api } from "@/services/api";

const STACK = [
  ["Frontend", "React · TypeScript · Vite · Tailwind CSS · Radix/shadcn-style primitives · MapLibre GL JS · Recharts"],
  ["Backend", "FastAPI · Pydantic · SQLAlchemy · GeoAlchemy2"],
  ["Database", "PostgreSQL + PostGIS (GIST indexes, ST_AsMVT vector tiles) · file-backed GeoPandas fallback"],
  ["GIS / statistics", "GeoPandas · Shapely · PyProj · libpysal/esda · SciPy · statsmodels · NetworkX"],
  ["ML", "scikit-learn (Poisson GLM, Random Forest, DBSCAN, HDBSCAN, K-Means) · XGBoost · SHAP"],
];

const FUTURE = [
  ["Satellite imagery", "Land-use/land-cover, NDVI, VIIRS night-time lights and built-up density as zonal statistics per district (Rasterio)."],
  ["Road-network analysis", "OpenStreetMap graphs with NetworkX/OSMnx: connectivity, intersection density, accessibility to transit and services."],
  ["Spatial econometrics", "Spatial lag / error models (PySAL spreg) and geographically weighted regression."],
  ["Spatiotemporal deep learning", "CNN + temporal models, ConvLSTM, graph neural networks and temporal graph networks on district adjacency graphs — only once baselines are stable."],
];

export default function About() {
  const health = useQuery({ queryKey: ["health"], queryFn: api.health, retry: 0 });
  return (
    <div>
      <PageHeader eyebrow="Reference" title="About BharatCrime GIS" description="An open geospatial analytics platform for aggregate reported-crime statistics in India, built for teaching and research." />
      <div className="grid gap-4 p-6 xl:grid-cols-2">
        <Card>
          <CardHeader title="Purpose" />
          <div className="space-y-3 px-4 py-3 text-[13px] leading-relaxed text-ink-2">
            <p>BharatCrime GIS brings spatial statistics, temporal analysis and explainable machine learning to published aggregate crime tables, with an explicit, auditable pipeline from raw NCRB tables to district geometry.</p>
            <p>It is designed around three principles: <b>correct GIS architecture</b>, <b>statistical validity</b> and <b>explainability</b>. It analyses recorded patterns — never individuals. See <Link className="text-accent underline" to="/methodology">Methodology</Link> and <Link className="text-accent underline" to="/sources">Data Sources</Link>.</p>
          </div>
        </Card>
        <Card>
          <CardHeader title="System status" />
          <div className="flex flex-wrap items-center gap-2 px-4 py-3 text-[13px]">
            {health.data ? (<><Badge tone="ok">API {health.data.status}</Badge><Badge tone="neutral">store: {health.data.store_backend}</Badge><Badge tone="neutral">{health.data.datasets} datasets</Badge><Badge tone="neutral">v{health.data.version}</Badge></>) : health.error ? <Badge tone="danger">API unreachable</Badge> : <Badge tone="neutral">checking…</Badge>}
            <a href="/docs" target="_blank" rel="noreferrer" className="ml-auto text-accent underline">OpenAPI docs</a>
          </div>
        </Card>
        <Card>
          <CardHeader title="Technology" />
          <dl className="grid grid-cols-[130px_1fr] gap-x-4 gap-y-2 px-4 py-3 text-[12.5px]">
            {STACK.map(([k, v]) => <div key={k} className="contents"><dt className="text-muted">{k}</dt><dd className="text-ink-2">{v}</dd></div>)}
          </dl>
        </Card>
        <Card>
          <CardHeader title="Research extensions" eyebrow="architecture ready, not yet implemented" />
          <dl className="flex flex-col gap-2 px-4 py-3 text-[12.5px]">
            {FUTURE.map(([k, v]) => <div key={k}><dt className="font-medium text-ink">{k}</dt><dd className="text-ink-2">{v}</dd></div>)}
          </dl>
        </Card>
        <Card className="xl:col-span-2">
          <CardHeader title="Attribution" />
          <div className="px-4 py-3 text-[12.5px] leading-relaxed text-ink-2">
            Administrative boundaries © geoBoundaries (Runfola et al. 2020, PLoS ONE) — ADM1 from DataMeet India community & Election Commission of India (CC BY 2.5 IN); ADM2 from Pathways Data Pvt. Ltd. / lgdirectory.gov.in (ODbL 1.0). Boundaries are used for statistical aggregation and are not an authoritative depiction of India's external or internal boundaries. Optional basemap © OpenStreetMap contributors © CARTO.
          </div>
        </Card>
      </div>
    </div>
  );
}
