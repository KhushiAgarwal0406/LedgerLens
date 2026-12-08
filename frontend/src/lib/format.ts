export const fmtInt = (n: number | null | undefined) => (n == null ? "—" : Math.round(n).toLocaleString("en-US"));

export function fmtMoney(n: number | null | undefined, compact = false): string {
  if (n == null) return "—";
  if (compact) {
    const a = Math.abs(n);
    if (a >= 1e9) return `$${(n / 1e9).toFixed(2)}B`;
    if (a >= 1e6) return `$${(n / 1e6).toFixed(2)}M`;
    if (a >= 1e4) return `$${(n / 1e3).toFixed(1)}k`;
  }
  return `$${n.toLocaleString("en-US", { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`;
}

export const fmtPct = (n: number | null | undefined, digits = 1) =>
  n == null || Number.isNaN(n) ? "—" : `${(n * 100).toFixed(digits)}%`;

export const fmtNum = (n: number | null | undefined, digits = 3) => (n == null ? "—" : n.toFixed(digits));

export function fmtTime(v: string | number | null | undefined, isStep = false): string {
  if (v == null) return "—";
  if (isStep) return `step ${v}`;
  const d = typeof v === "number" ? new Date(v * 1000) : new Date(v);
  return d.toLocaleString("en-GB", { day: "2-digit", month: "short", hour: "2-digit", minute: "2-digit", timeZone: "UTC" });
}

export function fmtDuration(seconds: number | null | undefined): string {
  if (seconds == null) return "—";
  const h = seconds / 3600;
  if (h < 1) return `${Math.round(seconds / 60)} min`;
  if (h < 48) return `${h.toFixed(1)} h`;
  return `${(h / 24).toFixed(1)} days`;
}

export type RiskBand = "low" | "elevated" | "high" | "critical";

/** Bands are relative to the model's alert threshold, not fixed cut-offs. */
export function riskBand(score: number | null | undefined, threshold = 0.5): RiskBand {
  if (score == null) return "low";
  if (score >= Math.max(threshold, 0.8)) return "critical";
  if (score >= threshold) return "high";
  if (score >= threshold * 0.5) return "elevated";
  return "low";
}

export const RISK_COLOR: Record<RiskBand, string> = {
  low: "#3fb98a",
  elevated: "#f0b54a",
  high: "#f2774e",
  critical: "#ee4d6b",
};

/** Continuous colour for graph nodes / heat strips (green -> amber -> crimson). */
export function riskColor(score: number): string {
  const s = Math.max(0, Math.min(1, score));
  const stops = [
    [0, [52, 92, 130]],
    [0.15, [63, 185, 138]],
    [0.45, [240, 181, 74]],
    [0.7, [242, 119, 78]],
    [1, [238, 77, 107]],
  ] as const;
  for (let i = 1; i < stops.length; i++) {
    const [p1, c1] = stops[i];
    const [p0, c0] = stops[i - 1];
    if (s <= p1) {
      const t = (s - p0) / (p1 - p0);
      const c = c0.map((v, k) => Math.round(v + (c1[k] - v) * t));
      return `rgb(${c[0]},${c[1]},${c[2]})`;
    }
  }
  return "rgb(238,77,107)";
}

export const ALGO_COLOR: Record<string, string> = {
  logistic_regression: "#8fa3bf",
  random_forest: "#3fd0e0",
  xgboost: "#4c86f5",
};

export const PATTERN_LABEL: Record<string, string> = {
  fan_in: "Fan-in",
  fan_out: "Fan-out",
  cycle: "Round-trip cycle",
  layering: "Layering chain",
  pass_through: "Pass-through mule",
};

export const labelText = (l: number) => (l === 1 ? "Illicit" : l === 0 ? "Licit" : "Unknown");
