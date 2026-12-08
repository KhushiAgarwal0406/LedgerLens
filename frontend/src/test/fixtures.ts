// Small hand-written API responses used only by the frontend unit tests.
import type { Dashboard, Dataset, Explanation, Model, Tx } from "../api/client";

const report = (p: number) => ({ n: 1000, positives: 10, prevalence: 0.01, threshold: 0.3, precision: p, recall: 0.5, f1: 0.4,
  roc_auc: 0.9, pr_auc: 0.5, confusion_matrix: { tn: 980, fp: 10, fn: 5, tp: 5 } });

export const models: Model[] = [
  { id: 1, dataset_id: "synthetic", algorithm: "logistic_regression", label: "Logistic Regression", version: "synthetic", is_active: false,
    decision_threshold: 0.9, trained_at: null, feature_count: 24, validation: report(0.2), test: report(0.2), class_weighting: "balanced", fit_seconds: 0.1 },
  { id: 2, dataset_id: "synthetic", algorithm: "random_forest", label: "Random Forest", version: "synthetic", is_active: true,
    decision_threshold: 0.28, trained_at: null, feature_count: 24, validation: report(0.6), test: report(0.6), class_weighting: "balanced", fit_seconds: 4 },
];

export const datasets: Dataset[] = [
  { id: "synthetic", kind: "synthetic", name: "Synthetic AML (account graph)", disclaimer: "SYNTHETIC DATA.", node_count: 10,
    edge_count: 20, loaded_at: "2026-01-01T00:00:00Z", is_real: false, graph_kind: "account" },
];

export const tx = (i: number, extra: Partial<Tx> = {}): Tx => ({
  tx_id: `TX${String(i).padStart(9, "0")}`, sender: "AC1", receiver: "AC2", amount: 1000 + i, timestamp: "2025-02-01T10:00:00Z",
  time_step: 32, tx_type: "transfer", label: i % 2, pattern_id: null, pattern_type: i % 2 ? "fan_in" : null, score: 0.1 * (i % 10),
  flagged: i % 2 === 1, split: "test", ...extra,
});

export const dashboard: Dashboard = {
  dataset: "synthetic", model: models[1],
  kpis: { transactions: 53316, volume: 60_620_000, flagged: 992, labelled_illicit: 933, flagged_volume: 4_410_000, periods: 3,
    unknown_labels: 0, accounts: 1620, open_cases: 2, alert_rate: 0.0186 },
  daily: [1, 2, 3].map((d) => ({ time_step: d, count: 100 * d, volume: 1000 * d, flagged: d, illicit: d, mean_risk: 0.1 })),
  risk_histogram: Array.from({ length: 20 }, (_, i) => ({ from: i / 20, to: (i + 1) / 20, count: 100 - i })),
  by_type: [{ tx_type: "transfer", count: 10, volume: 100, flagged: 2 }],
  patterns: [{ pattern_type: "layering", transactions: 23, flagged: 20, detection_rate: 20 / 23 }],
  top_accounts: [{ account_id: "AC9132497749", flagged_tx: 18, max_risk: 0.93, account_type: "personal" }],
  recent_alerts: [tx(1)],
};

export const explanation: Explanation = {
  tx_id: "TX000000001", model: models[1], score: 0.75, flagged: true, split: "test", in_sample: false, label: 1,
  method: "TreeExplainer", output_space: "probability", base_value: 0.5,
  contributions: [
    { feature: "near_threshold", description: "amount is just below the 10,000 reporting threshold", value: 1, display_value: "yes", shap: 0.2 },
    { feature: "is_night", description: "made between midnight and 6 a.m.", value: 1, display_value: "yes", shap: 0.1 },
    { feature: "sender_history_log", description: "sender's total previous transactions", value: 3, display_value: "19", shap: -0.05 },
  ],
  summary: "Risk score 75.0% is above the model's alert threshold (28.0%). Raised mainly by: amount is just below the 10,000 reporting threshold (yes).",
  additivity_check: 0.75,
};

export const fixtures = { models, datasets, dashboard };
