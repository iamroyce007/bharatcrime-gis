import {
  Activity, BarChart3, Gavel, BookOpen, BrainCircuit, CalendarClock, Database, FileSearch, Flame, GitCompareArrows, Info, LayoutDashboard,
  Library, Map as MapIcon, Menu, Moon, Network, ScatterChart, Sun, Users, X,
} from "lucide-react";
import { useState, type ReactNode } from "react";
import { NavLink, Link, useLocation } from "react-router-dom";
import { useActiveDataset } from "@/hooks/queries";
import { useFilters } from "@/store/filters";
import { useTheme } from "@/store/theme";
import { cn } from "@/utils/cn";
import { Badge, Tip } from "@/components/ui/primitives";
import { SearchBox } from "./SearchBox";

export const NAV: { group: string; items: { to: string; label: string; icon: typeof MapIcon }[] }[] = [
  { group: "Overview", items: [{ to: "/", label: "Dashboard", icon: LayoutDashboard }] },
  {
    group: "Explore",
    items: [
      { to: "/explorer", label: "Crime Explorer", icon: BarChart3 },
      { to: "/map", label: "India Map", icon: MapIcon },
      { to: "/districts", label: "District Comparison", icon: GitCompareArrows },
      { to: "/population", label: "Population & Density", icon: Users },
      { to: "/data", label: "Data Explorer", icon: Database },
    ],
  },
  {
    group: "Analyse",
    items: [
      { to: "/hotspots", label: "Hotspots", icon: Flame },
      { to: "/temporal", label: "Temporal Analysis", icon: CalendarClock },
      { to: "/clusters", label: "Spatial Clusters", icon: Network },
      { to: "/relationships", label: "Spatial Relationships", icon: ScatterChart },
      { to: "/justice", label: "Arrests & Convictions", icon: Gavel },
      { to: "/ml", label: "ML Analysis", icon: BrainCircuit },
    ],
  },
  {
    group: "Reference",
    items: [
      { to: "/sources", label: "Data Sources", icon: Library },
      { to: "/methodology", label: "Methodology", icon: BookOpen },
      { to: "/about", label: "About", icon: Info },
    ],
  },
];

const KIND_TONE = { official: "ok", uploaded: "teal", demo: "accent" } as const;

function DatasetSelect() {
  const { dataset, datasets } = useActiveDataset();
  const setDataset = useFilters((s) => s.setDataset);
  if (!datasets) return <div className="skeleton h-8 w-56 rounded-md" />;
  if (!datasets.length) return <Badge tone="danger">No datasets</Badge>;
  return (
    <div className="flex min-w-0 items-center gap-2">
      <select
        aria-label="Active dataset"
        value={dataset?.dataset_id}
        onChange={(e) => setDataset(e.target.value)}
        className="h-8 max-w-64 min-w-0 truncate rounded-md border border-line bg-elevated px-2 text-[13px] text-ink hover:border-line-strong"
      >
        {datasets.map((d) => (
          <option key={d.dataset_id} value={d.dataset_id}>
            [{d.kind.toUpperCase()}] {d.name}
          </option>
        ))}
      </select>
      {dataset && (
        <Tip content={dataset.kind === "demo" ? dataset.notice : dataset.kind === "official" ? `Official import — ${dataset.provider}` : "User-uploaded data, provenance not verified"}>
          <span>
            <Badge tone={KIND_TONE[dataset.kind]}>{dataset.kind}</Badge>
          </span>
        </Tip>
      )}
    </div>
  );
}

function DemoBanner() {
  const { dataset } = useActiveDataset();
  if (!dataset) return null;
  if (dataset.kind === "demo")
    return (
      <div role="note" className="demo-stripe flex items-center justify-center gap-2 border-b border-accent/30 px-4 py-1 text-center font-mono text-[11px] font-semibold tracking-wide text-accent">
        DEMO DATA — NOT OFFICIAL NCRB DATA · Synthetic values for software demonstration only. Real boundaries, synthetic numbers.
      </div>
    );
  if (dataset.kind === "uploaded")
    return (
      <div role="note" className="border-b border-teal/30 bg-teal/10 px-4 py-1 text-center font-mono text-[11px] text-teal">
        USER-UPLOADED DATA · provenance as stated by the uploader; not verified against official sources.
      </div>
    );
  return null;
}

function Sidebar({ onNavigate }: { onNavigate?: () => void }) {
  return (
    <nav aria-label="Main" className="flex h-full flex-col gap-5 overflow-y-auto px-3 py-4">
      {NAV.map((g) => (
        <div key={g.group}>
          <div className="eyebrow mb-1.5 px-2">{g.group}</div>
          <ul className="flex flex-col gap-0.5">
            {g.items.map((it) => (
              <li key={it.to}>
                <NavLink
                  to={it.to}
                  end={it.to === "/"}
                  onClick={onNavigate}
                  className={({ isActive }) =>
                    cn(
                      "group flex items-center gap-2.5 rounded-md px-2 py-1.5 text-[13px] transition-colors",
                      isActive ? "bg-elevated text-ink ring-1 ring-line" : "text-ink-2 hover:bg-panel-2 hover:text-ink",
                    )
                  }
                >
                  {({ isActive }) => (
                    <>
                      <it.icon className={cn("size-4", isActive ? "text-accent" : "text-muted group-hover:text-ink-2")} />
                      {it.label}
                    </>
                  )}
                </NavLink>
              </li>
            ))}
          </ul>
        </div>
      ))}
      <div className="mt-auto rounded-md border border-line bg-panel-2 p-2.5 text-[11px] leading-relaxed text-muted">
        Aggregate reported-crime statistics only. No individual-level prediction or profiling.{" "}
        <Link to="/methodology#ethics" onClick={onNavigate} className="text-ink-2 underline decoration-line-strong underline-offset-2 hover:text-accent">
          Ethics & limitations
        </Link>
      </div>
    </nav>
  );
}

export function AppShell({ children }: { children: ReactNode }) {
  const theme = useTheme();
  const [mobileOpen, setMobileOpen] = useState(false);
  const location = useLocation();
  const fullBleed = location.pathname === "/map";

  return (
    <div className="flex h-full flex-col">
      <header className="z-30 flex h-13 shrink-0 items-center gap-3 border-b border-line bg-panel px-3 md:px-4">
        <button className="rounded-md p-1.5 text-ink-2 hover:bg-panel-2 lg:hidden" aria-label="Open navigation" onClick={() => setMobileOpen(true)}>
          <Menu className="size-5" />
        </button>
        <Link to="/" className="flex shrink-0 items-center gap-2">
          <svg viewBox="0 0 32 32" className="size-7" aria-hidden>
            <rect width="32" height="32" rx="7" className="fill-bg" stroke="var(--border)" />
            <path d="M8 22l5-12 4 8 2-4 4 8" fill="none" stroke="var(--accent)" strokeWidth="2.4" strokeLinecap="round" strokeLinejoin="round" />
            <circle cx="17" cy="18" r="1.9" fill="var(--teal)" />
          </svg>
          <div className="hidden leading-none sm:block">
            <div className="text-[14px] font-semibold tracking-tight text-ink">BharatCrime GIS</div>
            <div className="font-mono text-[9.5px] uppercase tracking-[0.14em] text-muted">Crime-pattern analysis · India</div>
          </div>
        </Link>
        <div className="mx-2 hidden h-6 w-px bg-line md:block" />
        <div className="hidden min-w-0 md:block">
          <DatasetSelect />
        </div>
        <div className="ml-auto flex items-center gap-2">
          <SearchBox />
          <Tip content={theme.theme === "dark" ? "Switch to light mode" : "Switch to dark mode"}>
            <button onClick={theme.toggle} aria-label="Toggle colour theme" className="rounded-md border border-line p-1.5 text-ink-2 hover:border-line-strong hover:text-ink">
              {theme.theme === "dark" ? <Sun className="size-4" /> : <Moon className="size-4" />}
            </button>
          </Tip>
          <Tip content="API status & OpenAPI docs">
            <a href="/docs" target="_blank" rel="noreferrer" className="hidden rounded-md border border-line p-1.5 text-ink-2 hover:border-line-strong hover:text-ink sm:inline-flex" aria-label="API documentation">
              <Activity className="size-4" />
            </a>
          </Tip>
        </div>
      </header>
      <DemoBanner />
      <div className="flex min-h-0 flex-1">
        <aside className="hidden w-56 shrink-0 border-r border-line bg-panel lg:block">
          <Sidebar />
        </aside>
        {mobileOpen && (
          <div className="fixed inset-0 z-50 lg:hidden">
            <div className="absolute inset-0 bg-black/50" onClick={() => setMobileOpen(false)} />
            <aside className="fade-in absolute inset-y-0 left-0 w-64 border-r border-line bg-panel">
              <div className="flex items-center justify-between border-b border-line px-3 py-2">
                <DatasetSelect />
                <button onClick={() => setMobileOpen(false)} aria-label="Close navigation" className="p-1 text-muted">
                  <X className="size-5" />
                </button>
              </div>
              <Sidebar onNavigate={() => setMobileOpen(false)} />
            </aside>
          </div>
        )}
        <main className={cn("min-w-0 flex-1", fullBleed ? "relative overflow-hidden" : "overflow-y-auto")}>
          {children}
          {!fullBleed && (
            <footer className="border-t border-line px-6 py-4 text-[11.5px] leading-relaxed text-muted">
              <FileSearch className="mr-1 inline size-3.5 align-[-2px]" />
              This system analyzes reported and recorded crime data at aggregate geographic and temporal levels. It does not determine whether an individual is likely to commit a crime,
              does not profile individuals or communities, and should not be used as the sole basis for policing or resource-allocation decisions.
            </footer>
          )}
        </main>
      </div>
    </div>
  );
}
