// Typed client for the LedgerLens API. All requests go through `api()` so errors
// arrive as ApiError with the server's {error: {code, message, details}} envelope.

export class ApiError extends Error {
  constructor(public status: number, public code: string, message: string, public details?: unknown) {
    super(message);
  }
}

const BASE = (import.meta.env.VITE_API_BASE as string | undefined) ?? "";

export type Params = Record<string, string | number | boolean | null | undefined>;

export function qs(params: Params = {}): string {
  const u = new URLSearchParams();
  for (const [k, v] of Object.entries(params)) if (v !== undefined && v !== null && v !== "") u.set(k, String(v));
  const s = u.toString();
  return s ? `?${s}` : "";
}

export async function api<T>(path: string, params?: Params, init?: RequestInit): Promise<T> {
  let res: Response;
  try {
    res = await fetch(`${BASE}/api${path}${qs(params)}`, {
      ...init,
      headers: { "Content-Type": "application/json", ...(init?.headers ?? {}) },
    });
  } catch {
    throw new ApiError(0, "network_error", "Cannot reach the LedgerLens API. Is the backend running on port 8000?");
  }
  if (res.status === 204) return undefined as T;
  const body = await res.json().catch(() => null);
  if (!res.ok) {
    const e = body?.error;
    throw new ApiError(res.status, e?.code ?? "http_error", e?.message ?? `Request failed (${res.status})`, e?.details);
  }
  return body as T;
}

// ------------------------------------------------------------------ types
export type DatasetId = "synthetic" | "elliptic";

export interface Dataset {
  id: DatasetId; kind: string; name: string; disclaimer: string | null; node_count: number; edge_count: number;
  loaded_at: string; is_real: boolean; graph_kind: string;
}

export interface Report {
  n: number; positives: number; prevalence: number; threshold: number; precision: number; recall: number; f1: number;
  roc_auc: number | null; pr_auc: number | null; confusion_matrix: { tn: number; fp: number; fn: number; tp: number };
}

export interface Model {
  id: number; dataset_id: string; algorithm: string; label: string; version: string; is_active: boolean;
  decision_threshold: number; trained_at: string | null; feature_count: number; validation: Report; test: Report;
  class_weighting: string | null; fit_seconds: number | null;
}

export interface Tx {
  tx_id: string; sender: string | null; receiver: string | null; amount: number | null; timestamp: string | null;
  time_step: number; tx_type: string | null; label: number; pattern_id: string | null; pattern_type: string | null;
  score: number | null; flagged: boolean | null; split: string | null;
}

export interface Page<T> { items: T[]; total: number; page: number; page_size: number }

export interface Dashboard {
  dataset: string; model: Model | null;
  kpis: { transactions: number; volume: number; flagged: number; labelled_illicit: number; flagged_volume: number;
    periods: number; unknown_labels: number; accounts: number; open_cases: number; alert_rate: number };
  daily: { time_step: number; count: number; volume: number; flagged: number; illicit: number; mean_risk: number | null }[];
  risk_histogram: { from: number; to: number; count: number }[];
  by_type: { tx_type: string; count: number; volume: number; flagged: number }[];
  patterns: { pattern_type: string; transactions: number; flagged: number; detection_rate: number | null }[];
  top_accounts: { account_id: string; flagged_tx: number; max_risk: number; account_type: string | null }[];
  recent_alerts: Tx[];
}

export interface GraphNode { id: string; risk: number; kind: string | null; label: number | null; is_center: boolean;
  degree: number; flagged_tx: number; illicit_tx: number }
export interface GraphEdge { id: string; source: string; target: string; count: number; total_amount: number;
  max_risk: number; flagged: number; illicit: number; first_time: number; last_time: number; tx_ids: string[] }
export interface Network { center: string; depth: number; nodes: GraphNode[]; edges: GraphEdge[]; truncated: boolean;
  total_reachable: number }
export interface Hop { tx_id: string; source: string; target: string; amount: number; timestamp: number;
  risk: number | null; label: number | null }

export interface Contribution { feature: string; description: string; value: number; display_value: string; shap: number }
export interface Explanation {
  tx_id: string; model: Model; score: number; flagged: boolean; split: string; in_sample: boolean; label: number;
  method: string; output_space: "log_odds" | "probability"; base_value: number; contributions: Contribution[];
  summary: string; additivity_check: number;
}

export interface CaseNote { id: number; dataset_id: string; subject_type: "account" | "transaction"; subject_id: string;
  status: "open" | "escalated" | "closed"; author: string; body: string; created_at: string }
