import clsx from "clsx";
import { AlertTriangle, Loader2, SearchX } from "lucide-react";
import type { ReactNode } from "react";
import { Link } from "react-router-dom";
import { ApiError } from "../api/client";
import { fmtPct, labelText, PATTERN_LABEL, RISK_COLOR, riskBand } from "../lib/format";

export function Panel({ title, sub, actions, children, className, bodyClass }: {
  title?: ReactNode; sub?: ReactNode; actions?: ReactNode; children: ReactNode; className?: string; bodyClass?: string;
}) {
  return (
    <section className={clsx("panel flex flex-col min-w-0", className)}>
      {(title || actions) && (
        <header className="panel-head">
          <div className="min-w-0">
            {title && <h2 className="panel-title">{title}</h2>}
            {sub && <p className="panel-sub mt-0.5">{sub}</p>}
          </div>
          {actions && <div className="flex items-center gap-2 shrink-0">{actions}</div>}
        </header>
      )}
      <div className={clsx("flex-1 min-h-0", bodyClass ?? "px-4 pb-4")}>{children}</div>
    </section>
  );
}

export function PageHeader({ title, description, children }: { title: string; description: ReactNode; children?: ReactNode }) {
  return (
    <div className="flex flex-wrap items-end justify-between gap-4 mb-5">
      <div className="max-w-3xl">
        <h1 className="text-[22px] font-semibold tracking-[-0.01em] text-paper">{title}</h1>
        <p className="text-mist mt-1 text-[13.5px] leading-relaxed">{description}</p>
      </div>
      {children && <div className="flex flex-wrap items-center gap-2">{children}</div>}
    </div>
  );
}

export function Stat({ label, value, hint, tone }: { label: string; value: ReactNode; hint?: ReactNode; tone?: "risk" | "signal" }) {
  return (
    <div className="panel px-4 py-3.5">
      <div className="text-xs text-mist">{label}</div>
      <div className={clsx("text-[24px] font-semibold tracking-[-0.02em] mt-1 tabular-nums",
        tone === "risk" && "text-high", tone === "signal" && "text-signal")}>{value}</div>
      {hint && <div className="text-xs text-dim mt-0.5">{hint}</div>}
    </div>
  );
}

export function RiskBadge({ score, threshold }: { score: number | null | undefined; threshold?: number }) {
  if (score == null) return <span className="text-dim">—</span>;
  const band = riskBand(score, threshold);
  const c = RISK_COLOR[band];
  return (
    <span className="inline-flex items-center gap-2 tabular-nums" title={`Risk score ${fmtPct(score, 2)} (${band})`}>
      <span className="relative h-1.5 w-12 rounded-full bg-seam overflow-hidden">
        <span className="absolute inset-y-0 left-0 rounded-full" style={{ width: `${Math.max(3, score * 100)}%`, background: c }} />
      </span>
      <span style={{ color: c }} className="text-[12.5px] font-medium w-11 text-right">{fmtPct(score, 1)}</span>
    </span>
  );
}

export function LabelChip({ label }: { label: number }) {
  const cls = label === 1 ? "border-critical/40 text-critical bg-critical/10"
    : label === 0 ? "border-seam-2 text-mist" : "border-dim/40 text-dim border-dashed";
  return <span className={clsx("chip", cls)} title="Ground-truth label (not a model output)">{labelText(label)}</span>;
}

export function FlagChip({ flagged }: { flagged: boolean | null | undefined }) {
  if (flagged == null) return <span className="text-dim">—</span>;
  return flagged
    ? <span className="chip border-high/40 text-high bg-high/10">Alert</span>
    : <span className="chip border-seam-2 text-dim">Clear</span>;
}

export function PatternChip({ type }: { type: string | null }) {
  if (!type) return <span className="text-dim">—</span>;
  return <span className="chip border-cobalt/40 text-[#9dbcff] bg-cobalt/10">{PATTERN_LABEL[type] ?? type}</span>;
}

export function AccountLink({ id, isNode = false }: { id: string | null; isNode?: boolean }) {
  if (!id) return <span className="text-dim">—</span>;
  return (
    <Link to={isNode ? `/network?center=${id}` : `/accounts/${id}`} className="id text-signal hover:underline"
      onClick={(e) => e.stopPropagation()}>{id}</Link>
  );
}

export function Loading({ label = "Loading" }: { label?: string }) {
  return (
    <div className="flex items-center gap-2 text-mist text-[13px] py-10 justify-center" role="status">
      <Loader2 className="size-4 animate-spin text-signal" /> {label}…
    </div>
  );
}

export function ErrorState({ error, compact }: { error: unknown; compact?: boolean }) {
  const e = error instanceof ApiError ? error : null;
  const hint = (e?.details as { hint?: string } | undefined)?.hint;
  return (
    <div className={clsx("flex gap-3 rounded-lg border border-critical/30 bg-critical/5 text-[13px]", compact ? "p-3" : "p-4 my-4")} role="alert">
      <AlertTriangle className="size-4 text-critical shrink-0 mt-0.5" />
      <div>
        <div className="text-paper">{e?.message ?? (error as Error)?.message ?? "Something went wrong"}</div>
        {hint && <div className="text-mist mt-1">Run <code className="id text-paper">{hint}</code> on the server.</div>}
      </div>
    </div>
  );
}

export function Empty({ children }: { children: ReactNode }) {
  return (
    <div className="flex flex-col items-center gap-2 text-mist text-[13px] py-10 text-center">
      <SearchX className="size-5 text-dim" />
      <div className="max-w-md">{children}</div>
    </div>
  );
}

export function Pager({ page, pageSize, total, onPage }: { page: number; pageSize: number; total: number; onPage: (p: number) => void }) {
  const pages = Math.max(1, Math.ceil(total / pageSize));
  return (
    <div className="flex items-center justify-between gap-3 px-4 py-2.5 text-xs text-mist">
      <span className="tabular-nums">
        {total === 0 ? "No rows" : `${((page - 1) * pageSize + 1).toLocaleString()}–${Math.min(page * pageSize, total).toLocaleString()} of ${total.toLocaleString()}`}
      </span>
      <div className="flex items-center gap-2">
        <button className="btn-ghost h-7" disabled={page <= 1} onClick={() => onPage(page - 1)}>Previous</button>
        <span className="tabular-nums">Page {page} of {pages.toLocaleString()}</span>
        <button className="btn-ghost h-7" disabled={page >= pages} onClick={() => onPage(page + 1)}>Next</button>
      </div>
    </div>
  );
}

export function Segmented<T extends string>({ value, options, onChange, label }: {
  value: T; options: { value: T; label: string }[]; onChange: (v: T) => void; label: string;
}) {
  return (
    <div role="radiogroup" aria-label={label} className="inline-flex rounded-lg border border-seam-2 p-0.5 bg-abyss">
      {options.map((o) => (
        <button key={o.value} role="radio" aria-checked={value === o.value} onClick={() => onChange(o.value)}
          className={clsx("px-2.5 h-7 rounded-md text-[12.5px] transition-colors",
            value === o.value ? "bg-ledger-2 text-paper shadow-[inset_0_0_0_1px_var(--color-seam-2)]" : "text-mist hover:text-paper")}>
          {o.label}
        </button>
      ))}
    </div>
  );
}

export function SyntheticNote() {
  return (
    <p className="text-xs text-elevated/90">
      Synthetic data. These scores show that the pipeline works; they are not real-world fraud-detection performance.
    </p>
  );
}
