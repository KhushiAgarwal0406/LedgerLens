import clsx from "clsx";
import {
  Activity, BarChart3, BrainCircuit, Gauge, Menu, Network, Route as RouteIcon, ScanSearch, UserSearch, X,
} from "lucide-react";
import { useState, type ReactNode } from "react";
import { NavLink, useLocation } from "react-router-dom";
import type { DatasetId } from "../api/client";
import { useWorkspace } from "../lib/workspace";
import { ErrorState } from "./ui";

const NAV = [
  { to: "/", label: "Dashboard", icon: Gauge, end: true },
  { to: "/transactions", label: "Transaction monitoring", icon: Activity },
  { to: "/network", label: "Network explorer", icon: Network },
  { to: "/detection", label: "Fraud detection engine", icon: ScanSearch },
  { to: "/explain", label: "Explainable AI", icon: BrainCircuit },
  { to: "/tracing", label: "Transaction tracing", icon: RouteIcon },
  { to: "/accounts", label: "Account investigation", icon: UserSearch },
  { to: "/analytics", label: "Model analytics", icon: BarChart3 },
];

function Logo() {
  return (
    <div className="flex items-center gap-2.5 px-2">
      <svg viewBox="0 0 32 32" className="size-7" aria-hidden>
        <rect width="32" height="32" rx="7" fill="#11223b" />
        <circle cx="14" cy="14" r="7" fill="none" stroke="#3fd0e0" strokeWidth="2.5" />
        <path d="M19 19l6 6" stroke="#3fd0e0" strokeWidth="2.5" strokeLinecap="round" />
        <path d="M10 16l3-3 2 2 3-4" fill="none" stroke="#f0b54a" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" />
      </svg>
      <div className="leading-tight">
        <div className="font-semibold text-[15px] tracking-[-0.01em]">LedgerLens</div>
        <div className="text-[11px] text-dim">Transaction intelligence</div>
      </div>
    </div>
  );
}

function DatasetSwitch() {
  const { dataset, setDataset, datasets, current } = useWorkspace();
  const options: { id: DatasetId; name: string }[] = [
    { id: "synthetic", name: "Synthetic AML" },
    { id: "elliptic", name: "Elliptic (real)" },
  ];
  return (
    <div className="flex items-center gap-2">
      <label htmlFor="ds" className="text-xs text-mist hidden sm:block">Dataset</label>
      <select id="ds" className="input pr-7" value={dataset} onChange={(e) => setDataset(e.target.value as DatasetId)}>
        {options.map((o) => {
          const loaded = datasets.some((d) => d.id === o.id);
          return <option key={o.id} value={o.id} disabled={!loaded}>{o.name}{loaded ? "" : " — not loaded"}</option>;
        })}
      </select>
      {current && (current.is_real
        ? <span className="chip border-signal/50 text-signal bg-signal/10" title="Public Elliptic benchmark">Real data</span>
        : <span className="chip border-elevated/50 text-elevated bg-elevated/10" title={current.disclaimer ?? ""}>Synthetic</span>)}
    </div>
  );
}

function ModelSwitch() {
  const { models, model, setModelId, modelId } = useWorkspace();
  if (!models.length) return null;
  return (
    <div className="flex items-center gap-2">
      <label htmlFor="mdl" className="text-xs text-mist hidden sm:block">Scores from</label>
      <select id="mdl" className="input" value={modelId ?? ""} onChange={(e) => setModelId(e.target.value ? Number(e.target.value) : undefined)}>
        <option value="">Active model{model && !modelId ? ` (${model.label})` : ""}</option>
        {models.map((m) => (
          <option key={m.id} value={m.id}>{m.label}{m.version.startsWith("elliptic") ? ` · ${m.version.replace("elliptic_", "")} features` : ""}</option>
        ))}
      </select>
    </div>
  );
}

export function Shell({ children }: { children: ReactNode }) {
  const [open, setOpen] = useState(false);
  const { error, datasets, loading } = useWorkspace();
  const loc = useLocation();
  return (
    <div className="min-h-screen lg:grid lg:grid-cols-[232px_1fr]">
      <aside className={clsx(
        "fixed inset-y-0 left-0 z-40 w-[232px] bg-[#0a1526] border-r border-seam flex flex-col py-4 transition-transform lg:sticky lg:top-0 lg:h-screen lg:translate-x-0",
        open ? "translate-x-0" : "-translate-x-full")}>
        <div className="flex items-center justify-between pr-3">
          <Logo />
          <button className="lg:hidden text-mist" onClick={() => setOpen(false)} aria-label="Close menu"><X className="size-5" /></button>
        </div>
        <nav className="mt-6 flex flex-col gap-0.5 px-2" aria-label="Modules">
          {NAV.map(({ to, label, icon: Icon, end }) => (
            <NavLink key={to} to={to} end={end} onClick={() => setOpen(false)}
              className={({ isActive }) => clsx(
                "group relative flex items-center gap-2.5 rounded-lg px-2.5 h-9 text-[13px] transition-colors",
                isActive ? "bg-ledger-2 text-paper" : "text-mist hover:text-paper hover:bg-ledger")}>
              {({ isActive }) => (<>
                {isActive && <span className="absolute left-0 top-2 bottom-2 w-[3px] rounded-r bg-signal" />}
                <Icon className={clsx("size-4", isActive ? "text-signal" : "text-dim group-hover:text-mist")} />
                {label}
              </>)}
            </NavLink>
          ))}
        </nav>
        <div className="mt-auto px-4 text-[11px] text-dim leading-relaxed">
          Risk scores are indicators for review. They are not findings that fraud occurred.
        </div>
      </aside>
      {open && <div className="fixed inset-0 z-30 bg-black/50 lg:hidden" onClick={() => setOpen(false)} />}

      <div className="min-w-0">
        <header className="sticky top-0 z-20 flex flex-wrap items-center gap-3 border-b border-seam bg-abyss/85 backdrop-blur px-4 lg:px-7 py-2.5">
          <button className="lg:hidden text-mist" onClick={() => setOpen(true)} aria-label="Open menu"><Menu className="size-5" /></button>
          <div className="flex flex-wrap items-center gap-4 ml-auto">
            <DatasetSwitch />
            <ModelSwitch />
          </div>
        </header>
        <main key={loc.pathname} className="px-4 lg:px-7 py-6 max-w-[1500px]">
          {error ? <ErrorState error={error} /> : !loading && datasets.length === 0
            ? <ErrorState error={new Error("No dataset is loaded. Run `python -m scripts.bootstrap` in backend/.")} />
            : children}
        </main>
      </div>
    </div>
  );
}
