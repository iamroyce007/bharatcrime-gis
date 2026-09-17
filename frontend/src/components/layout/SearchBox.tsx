import { useQuery } from "@tanstack/react-query";
import { Loader2, MapPin, Search } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { useNavigate } from "react-router-dom";
import { api } from "@/services/api";
import { useFilters } from "@/store/filters";
import type { SearchHit } from "@/types/api";
import { cn } from "@/utils/cn";

export const searchBus = new EventTarget();

function useDebounced<T>(value: T, ms = 200) {
  const [v, setV] = useState(value);
  useEffect(() => {
    const t = setTimeout(() => setV(value), ms);
    return () => clearTimeout(t);
  }, [value, ms]);
  return v;
}

export function SearchBox() {
  const [q, setQ] = useState("");
  const [open, setOpen] = useState(false);
  const [active, setActive] = useState(0);
  const input = useRef<HTMLInputElement>(null);
  const navigate = useNavigate();
  const setDistrict = useFilters((s) => s.setDistrict);
  const setState = useFilters((s) => s.setState);
  const setLevel = useFilters((s) => s.setLevel);
  const dq = useDebounced(q.trim());
  const { data, isFetching } = useQuery({ queryKey: ["search", dq], queryFn: () => api.search(dq), enabled: dq.length >= 2, staleTime: 60_000 });

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if ((e.key === "k" && (e.metaKey || e.ctrlKey)) || (e.key === "/" && document.activeElement?.tagName !== "INPUT")) {
        e.preventDefault();
        input.current?.focus();
        setOpen(true);
      }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, []);

  function choose(hit: SearchHit) {
    if (hit.level === "district") {
      setLevel("district");
      setDistrict(hit.id, hit.state_code);
    } else {
      setState(hit.id);
      setDistrict(null);
    }
    searchBus.dispatchEvent(new CustomEvent("select", { detail: hit }));
    if (!["/map", "/explorer", "/districts"].includes(window.location.pathname)) navigate("/map");
    setQ("");
    setOpen(false);
    input.current?.blur();
  }

  const hits = data ?? [];
  return (
    <div className="relative">
      <div className="flex h-8 items-center gap-2 rounded-md border border-line bg-elevated px-2.5 focus-within:border-accent sm:w-72">
        <Search className="size-3.5 text-muted" />
        <input
          ref={input}
          value={q}
          onChange={(e) => {
            setQ(e.target.value);
            setOpen(true);
            setActive(0);
          }}
          onFocus={() => setOpen(true)}
          onBlur={() => setTimeout(() => setOpen(false), 150)}
          onKeyDown={(e) => {
            if (e.key === "ArrowDown") setActive((a) => Math.min(a + 1, hits.length - 1));
            if (e.key === "ArrowUp") setActive((a) => Math.max(a - 1, 0));
            if (e.key === "Enter" && hits[active]) choose(hits[active]);
            if (e.key === "Escape") input.current?.blur();
          }}
          placeholder="⌕ Search district / state"
          aria-label="Search district or state"
          role="combobox"
          aria-expanded={open && hits.length > 0}
          className="w-full min-w-0 bg-transparent text-[13px] text-ink outline-none placeholder:text-muted"
        />
        {isFetching ? <Loader2 className="size-3.5 animate-spin text-muted" /> : <kbd className="hidden rounded border border-line px-1 font-mono text-[10px] text-muted sm:block">⌘K</kbd>}
      </div>
      {open && dq.length >= 2 && (
        <ul role="listbox" className="glass fade-in absolute right-0 top-10 z-50 max-h-80 w-80 overflow-y-auto p-1">
          {hits.length === 0 && !isFetching && <li className="px-3 py-2 text-[13px] text-muted">No matching state or district.</li>}
          {hits.map((h, i) => (
            <li key={`${h.level}-${h.id}`} role="option" aria-selected={i === active}>
              <button
                onMouseDown={(e) => e.preventDefault()}
                onClick={() => choose(h)}
                onMouseEnter={() => setActive(i)}
                className={cn("flex w-full items-center gap-2 rounded px-2.5 py-1.5 text-left text-[13px]", i === active ? "bg-elevated text-ink" : "text-ink-2")}
              >
                <MapPin className={cn("size-3.5", h.level === "state" ? "text-teal" : "text-accent")} />
                <span className="flex-1 truncate">{h.name}</span>
                <span className="font-mono text-[10.5px] uppercase text-muted">{h.level === "state" ? "state" : h.state_code}</span>
              </button>
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}
