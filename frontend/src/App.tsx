import { lazy, Suspense } from "react";
import { Route, Routes } from "react-router-dom";
import { AppShell } from "@/components/layout/AppShell";
import { EmptyState, LoadingBlock } from "@/components/ui/primitives";
import { ErrorBoundary } from "@/components/ErrorBoundary";

const Dashboard = lazy(() => import("@/pages/Dashboard"));
const IndiaMap = lazy(() => import("@/pages/IndiaMap"));
const CrimeExplorer = lazy(() => import("@/pages/CrimeExplorer"));
const Hotspots = lazy(() => import("@/pages/Hotspots"));
const Temporal = lazy(() => import("@/pages/Temporal"));
const DistrictComparison = lazy(() => import("@/pages/DistrictComparison"));
const Clusters = lazy(() => import("@/pages/Clusters"));
const Relationships = lazy(() => import("@/pages/Relationships"));
const MLAnalysis = lazy(() => import("@/pages/MLAnalysis"));
const JusticeOutcomes = lazy(() => import("@/pages/JusticeOutcomes"));
const Population = lazy(() => import("@/pages/Population"));
const DataExplorer = lazy(() => import("@/pages/DataExplorer"));
const DataSources = lazy(() => import("@/pages/DataSources"));
const Methodology = lazy(() => import("@/pages/Methodology"));
const About = lazy(() => import("@/pages/About"));

export default function App() {
  return (
    <AppShell>
      <ErrorBoundary>
        <Suspense fallback={<LoadingBlock className="h-96" />}>
          <Routes>
            <Route path="/" element={<Dashboard />} />
            <Route path="/map" element={<IndiaMap />} />
            <Route path="/explorer" element={<CrimeExplorer />} />
            <Route path="/hotspots" element={<Hotspots />} />
            <Route path="/temporal" element={<Temporal />} />
            <Route path="/districts" element={<DistrictComparison />} />
            <Route path="/clusters" element={<Clusters />} />
            <Route path="/relationships" element={<Relationships />} />
            <Route path="/ml" element={<MLAnalysis />} />
            <Route path="/justice" element={<JusticeOutcomes />} />
            <Route path="/population" element={<Population />} />
            <Route path="/data" element={<DataExplorer />} />
            <Route path="/sources" element={<DataSources />} />
            <Route path="/methodology" element={<Methodology />} />
            <Route path="/about" element={<About />} />
            <Route path="*" element={<EmptyState className="h-96" title="Page not found" />} />
          </Routes>
        </Suspense>
      </ErrorBoundary>
    </AppShell>
  );
}
