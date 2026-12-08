import type { Contribution } from "../api/client";

const sigmoid = (x: number) => 1 / (1 + Math.exp(-x));

/**
 * SHAP waterfall: starts at the model's base value, adds each feature's
 * contribution (largest first), and ends at the model output. Features beyond
 * `top` are merged into one row so the total still adds up exactly.
 */
export function ShapWaterfall({ base, contributions, space, top = 10 }: {
  base: number; contributions: Contribution[]; space: "log_odds" | "probability"; top?: number;
}) {
  const shown = contributions.slice(0, top);
  const rest = contributions.slice(top);
  const restSum = rest.reduce((s, c) => s + c.shap, 0);
  const rows = [...shown.map((c) => ({ key: c.feature, name: c.description, value: c.display_value, shap: c.shap })),
    ...(rest.length ? [{ key: "_rest", name: `${rest.length} other features`, value: "", shap: restSum }] : [])];
  let acc = base;
  const steps = rows.map((r) => { const from = acc; acc += r.shap; return { ...r, from, to: acc }; });
  const end = acc;
  const xs = [base, end, ...steps.flatMap((s) => [s.from, s.to])];
  const lo = Math.min(...xs), hi = Math.max(...xs);
  const pad = (hi - lo) * 0.04 || 1;
  const L = lo - pad, R = hi + pad;
  const pos = (v: number) => ((v - L) / (R - L)) * 100;
  const out = (v: number) => (space === "log_odds" ? `${(sigmoid(v) * 100).toFixed(1)}%` : `${(v * 100).toFixed(1)}%`);
  const fmt = (v: number) => (space === "log_odds" ? v.toFixed(2) : (v * 100).toFixed(2));
  const unit = space === "log_odds" ? "log-odds" : "percentage points";

  return (
    <div className="text-[12.5px]" role="table" aria-label="SHAP contributions">
      <div className="grid grid-cols-[minmax(160px,1.1fr)_90px_minmax(200px,1.6fr)_64px] gap-x-3 text-xs text-mist pb-2 border-b border-seam" role="row">
        <span role="columnheader">Feature</span><span role="columnheader" className="text-right">Value</span>
        <span role="columnheader">Effect on score ({unit})</span><span role="columnheader" className="text-right">SHAP</span>
      </div>
      <Row label="Base value (average model output)" value="" bar={null} pos={pos(base)} shap="" strong={out(base)} />
      {steps.map((s) => (
        <div key={s.key} role="row" className="grid grid-cols-[minmax(160px,1.1fr)_90px_minmax(200px,1.6fr)_64px] gap-x-3 items-center py-1.5 border-b border-seam/50">
          <span role="cell" className={s.key === "_rest" ? "text-dim" : "text-paper/90"}>{s.name}</span>
          <span role="cell" className="text-right tabular-nums text-mist">{s.value}</span>
          <span role="cell" className="relative h-4">
            <span className="absolute inset-y-0 w-px bg-seam-2" style={{ left: `${pos(base)}%` }} />
            <span className="absolute top-0.5 bottom-0.5 rounded-[3px]"
              style={{ left: `${pos(Math.min(s.from, s.to))}%`, width: `${Math.max(0.6, Math.abs(pos(s.to) - pos(s.from)))}%`,
                background: s.shap >= 0 ? "#ee4d6b" : "#3fb98a", opacity: s.key === "_rest" ? 0.45 : 0.9 }} />
          </span>
          <span role="cell" className={`text-right tabular-nums ${s.shap >= 0 ? "text-critical" : "text-low"}`}>{s.shap >= 0 ? "+" : ""}{fmt(s.shap)}</span>
        </div>
      ))}
      <Row label="Model output" value="" bar={null} pos={pos(end)} shap="" strong={out(end)} />
      <p className="text-xs text-dim mt-2">Red raises the risk score, green lowers it. Base value plus all contributions equals the model output exactly{space === "log_odds" ? " in log-odds; the percentage is its logistic transform" : ""}.</p>
    </div>
  );
}

function Row({ label, pos, strong }: { label: string; value: string; bar: null; pos: number; shap: string; strong: string }) {
  return (
    <div role="row" className="grid grid-cols-[minmax(160px,1.1fr)_90px_minmax(200px,1.6fr)_64px] gap-x-3 items-center py-1.5 border-b border-seam/50">
      <span role="cell" className="text-mist">{label}</span><span role="cell" />
      <span role="cell" className="relative h-4"><span className="absolute top-0 bottom-0 w-[3px] -ml-px rounded bg-signal" style={{ left: `${pos}%` }} /></span>
      <span role="cell" className="text-right tabular-nums text-signal font-medium">{strong}</span>
    </div>
  );
}
