/* Page-level tests: each of the seven modules renders real API responses (mocked
   fetch) and sends the right requests. Cytoscape needs a real canvas, so the graph
   component is replaced by a stub that lists its nodes and edges. */
import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";
import AccountDetail from "../pages/AccountDetail";
import Analytics from "../pages/Analytics";
import Dashboard from "../pages/Dashboard";
import Detection from "../pages/Detection";
import Explain from "../pages/Explain";
import Network from "../pages/Network";
import Tracing from "../pages/Tracing";
import Transactions from "../pages/Transactions";
import { dashboard, explanation, models, tx } from "./fixtures";
import { mockApi, renderPage } from "./utils";

vi.mock("../components/CytoGraph", async () => {
  const { forwardRef } = await import("react");
  return {
    CytoGraph: forwardRef(function Stub(p: { nodes: { id: string }[]; edges: { id: string; highlight?: boolean }[]; ariaLabel: string; onNode?: (id: string) => void }, _r) {
      return (
        <div data-testid="graph" aria-label={p.ariaLabel}>
          {p.nodes.map((n) => <button key={n.id} onClick={() => p.onNode?.(n.id)}>node:{n.id}</button>)}
          {p.edges.map((e) => <span key={e.id} data-highlight={e.highlight ? "1" : "0"}>edge:{e.id}</span>)}
        </div>
      );
    }),
  };
});

const page = (items = [tx(1), tx(2)], total = 2) => ({ items, total, page: 1, page_size: 50, model_id: 2 });

beforeEach(() => { localStorage.clear(); });

describe("1. Dashboard", () => {
  it("renders KPIs, tape, patterns and alerts from the API", async () => {
    mockApi({ "/dashboard": () => dashboard });
    renderPage(<Dashboard />);
    expect(await screen.findByText("53,316")).toBeInTheDocument();
    expect(screen.getByText("$60.62M")).toBeInTheDocument();
    expect(screen.getByRole("region", { name: "Daily risk tape" })).toBeInTheDocument();
    expect(screen.getAllByRole("button", { name: /Day \d+: \d+ alerts/ })).toHaveLength(3);
    expect(screen.getByText("Layering chain")).toBeInTheDocument();
    expect(screen.getByText("AC9132497749")).toBeInTheDocument();
    expect(screen.getByText(/not real-world fraud-detection performance/)).toBeInTheDocument();
  });
  it("shows the server's error and hint", async () => {
    mockApi({ "/dashboard": () => new Response(JSON.stringify({ error: { code: "no_model", message: "No trained model registered", details: { hint: "python -m scripts.bootstrap" } } }), { status: 409 }) });
    renderPage(<Dashboard />);
    expect(await screen.findByRole("alert")).toHaveTextContent("No trained model registered");
  });
});

describe("2. Transaction monitoring", () => {
  it("lists transactions, sorts and filters through the API", async () => {
    const calls = mockApi({ "/transactions": () => page(), "/transactions/facets": () => ({ tx_types: ["transfer"], pattern_types: ["fan_in"], time_steps: [1, 90] }) });
    renderPage(<Transactions />, { route: "/transactions?flagged=true" });
    expect(await screen.findByText("TX000000001")).toBeInTheDocument();
    expect(calls.find((c) => c.path === "/transactions")!.params.get("flagged")).toBe("true");
    await userEvent.click(screen.getByRole("button", { name: "Risk" }));
    await waitFor(() => expect(calls.some((c) => c.path === "/transactions" && c.params.get("sort") === "score")).toBe(true));
    await userEvent.selectOptions(screen.getByLabelText("Ground truth"), "1");
    await waitFor(() => expect(calls.some((c) => c.params.get("label") === "1")).toBe(true));
    expect(screen.getByRole("button", { name: /Clear 2 filters/ })).toBeInTheDocument();
  });
  it("opens the detail drawer with all model scores", async () => {
    mockApi({
      "/transactions": () => page(),
      "/transactions/facets": () => ({ tx_types: [], pattern_types: [], time_steps: [1, 90] }),
      "/transactions/TX000000001": () => ({ transaction: tx(1), in_sample: false, features: [{ feature: "is_night", description: "made between midnight and 6 a.m.", value: 1, display_value: "yes" }],
        scores: models.map((m) => ({ model_id: m.id, algorithm: m.algorithm, label: m.label, score: 0.5, flagged: true, split: "test", threshold: m.decision_threshold, is_active: m.is_active })) }),
      "/cases": () => [],
    });
    renderPage(<Transactions />, { route: "/transactions" });
    await userEvent.click(await screen.findByText("TX000000001"));
    const dlg = await screen.findByRole("dialog");
    expect(await within(dlg).findByText("Logistic Regression")).toBeInTheDocument();
    expect(within(dlg).getByText("made between midnight and 6 a.m.")).toBeInTheDocument();
    expect(within(dlg).getByRole("link", { name: /Explain score/ })).toHaveAttribute("href", "/explain?tx=TX000000001");
  });
});

describe("3. Network explorer", () => {
  it("loads the ego network and the node inspector", async () => {
    const net = { center: "AC1", depth: 2, truncated: false, total_reachable: 2,
      nodes: [{ id: "AC1", risk: 0.9, kind: "personal", label: null, is_center: true, degree: 1, flagged_tx: 1, illicit_tx: 1 },
        { id: "AC2", risk: 0.2, kind: "merchant", label: null, is_center: false, degree: 1, flagged_tx: 0, illicit_tx: 0 }],
      edges: [{ id: "AC1->AC2", source: "AC1", target: "AC2", count: 3, total_amount: 300, max_risk: 0.9, flagged: 1, illicit: 1, first_time: 0, last_time: 10, tx_ids: ["TX1"] }] };
    const calls = mockApi({
      "/graph/network": () => net, "/accounts": () => ({ items: [{ account_id: "AC1", flagged_tx: 3 }], total: 1 }),
      "/graph/stats": () => ({ nodes: 2, edges: 1, wcc: { count: 1, largest: 2 }, scc: { count: 2, largest: 1, nontrivial: 0 }, has_cycle: false, timings_ms: { wcc: 1, scc: 1 } }),
      "/graph/components": () => ({ graph_nodes: 2, graph_edges: 1, total_components: 1, elapsed_ms: 1, components: [{ size: 3, edges: 2, volume: 1, max_risk: 0.9, mean_risk: 0.5, illicit_edges: 2, has_cycle: true, ground_truth_patterns: { cycle: 2 }, nodes: ["AC1", "AC2", "AC3"] }] }),
    });
    renderPage(<Network />, { route: "/network?center=AC1" });
    expect(await screen.findByText("node:AC2")).toBeInTheDocument();
    expect(screen.getByText("edge:AC1->AC2")).toBeInTheDocument();
    expect(calls.find((c) => c.path === "/graph/network")!.params.get("center")).toBe("AC1");
    await userEvent.click(screen.getByText("node:AC2"));
    expect(screen.getByRole("link", { name: /Investigate/ })).toHaveAttribute("href", "/accounts/AC2");
    expect(await screen.findByText(/3 nodes · 2 alerted links/)).toBeInTheDocument();
  });
});

describe("4. Fraud detection engine", () => {
  it("scores a new transaction and shows all models with an explanation", async () => {
    const calls = mockApi({
      "/analytics/threshold": () => ({ threshold: 0.28, chosen_threshold: 0.28, n: 100, positives: 5, alerts: 7, precision: 0.5, recall: 0.6, f1: 0.55, confusion_matrix: { tp: 3, fp: 4, fn: 2, tn: 91 }, sweep: [] }),
      "/fraud/alerts": () => ({ model: models[1], items: [{ ...tx(1), case_status: null }] }),
      "/accounts": () => ({ items: [], total: 0 }),
      "/fraud/score": () => ({ scores: models.map((m) => ({ model_id: m.id, algorithm: m.algorithm, label: m.label, score: 0.42, threshold: m.decision_threshold, flagged: m.decision_threshold < 0.42, is_active: m.is_active })),
        explained_model_id: 2, warnings: [], explanation: { method: "TreeExplainer", output_space: "probability", base_value: 0.5, contributions: explanation.contributions, summary: "Risk score 42.0% is above…" } }),
    });
    renderPage(<Detection />);
    expect(await screen.findByRole("button", { name: "Make active" })).toBeInTheDocument();
    await userEvent.type(screen.getByLabelText("Sender account"), "AC1");
    await userEvent.type(screen.getByLabelText("Receiver account"), "AC2");
    await userEvent.type(screen.getByLabelText("Amount"), "9850");
    await userEvent.click(screen.getByRole("button", { name: "Score transaction" }));
    expect(await screen.findByText("Risk score 42.0% is above…")).toBeInTheDocument();
    const post = calls.find((c) => c.path === "/fraud/score")!;
    expect(post.method).toBe("POST");
    expect(post.body).toMatchObject({ sender: "AC1", receiver: "AC2", amount: 9850, tx_type: "transfer" });
    expect(screen.getAllByText("42.0%")).toHaveLength(2);
  });
  it("activates a different model", async () => {
    const calls = mockApi({ "/models/1/activate": () => models[0], "/fraud/alerts": () => ({ items: [] }), "/accounts": () => ({ items: [] }),
      "/analytics/threshold": () => ({ sweep: [], confusion_matrix: { fn: 0 } }) });
    renderPage(<Detection />);
    await userEvent.click(await screen.findByRole("button", { name: "Make active" }));
    await waitFor(() => expect(calls.some((c) => c.path === "/models/1/activate" && c.method === "POST")).toBe(true));
  });
});

describe("5. Explainable AI", () => {
  it("shows the SHAP explanation and summary for a transaction", async () => {
    mockApi({
      "/transactions": () => page([tx(3)], 1), "/transactions/TX000000001": () => ({ transaction: tx(1) }),
      "/explanations/global": () => ({ model: models[1], sample: { n: 600, split: "test" }, features: [{ feature: "log_amount", description: "transaction amount", mean_abs_shap: 0.1, mean_shap: 0 }], builtin_importance: null }),
      "/explanations/TX000000001": (u) => ({ ...explanation, model: models.find((m) => String(m.id) === u.searchParams.get("model_id")) ?? models[1] }),
    });
    renderPage(<Explain />, { route: "/explain?tx=TX000000001" });
    expect(await screen.findByText(/Raised mainly by/)).toBeInTheDocument();
    expect(screen.getByRole("table", { name: "SHAP contributions" })).toBeInTheDocument();
    expect(screen.getByText("Do the other models agree?")).toBeInTheDocument();
    expect(screen.getByText("Mean |SHAP| over 600 test transactions")).toBeInTheDocument();
  });
});

describe("6. Transaction tracing", () => {
  const hop = (s: string, t: string, ts: number) => ({ tx_id: `${s}${t}`, source: s, target: t, amount: 100, timestamp: ts, risk: 0.8, label: 1 });
  it("follows the money and highlights the selected route", async () => {
    mockApi({ "/graph/trace": () => ({ node: "A", direction: "forward", temporal_reach: 2, static_reach: 5, dfs_preview: [], truncated: false, elapsed_ms: { temporal: 1, static: 1 },
      items: [{ node: "C", time: 20, hops: 2, via: hop("B", "C", 20), path_max_risk: 0.8, node_risk: 0.8, path: [hop("A", "B", 10), hop("B", "C", 20)] }],
      tree: { nodes: ["A", "B", "C"].map((id) => ({ id, risk: 0.5, kind: "personal", label: null, is_center: id === "A", degree: 1, flagged_tx: 0, illicit_tx: 0 })), edges: [hop("A", "B", 10), hop("B", "C", 20)] } }) });
    renderPage(<Tracing />, { route: "/tracing?node=A&direction=forward" });
    expect(await screen.findByText(/3 accounts are connected but could not have received/)).toBeInTheDocument();
    await userEvent.click(screen.getAllByText("C")[0]);
    await waitFor(() => expect(screen.getByText("edge:AB")).toHaveAttribute("data-highlight", "1"));
  });
  it("compares the three routes between two accounts", async () => {
    const p = (alg: string, hops: ReturnType<typeof hop>[], ok: boolean) => ({ nodes: [], hops, length: hops.length, time_respecting: ok, max_risk: 0.8, algorithm: alg, elapsed_ms: 1 });
    mockApi({ "/graph/paths": () => ({ source: "A", target: "C", fewest_hops: p("BFS", [hop("A", "B", 20), hop("B", "C", 10)], false),
      earliest_arrival: p("scan", [hop("A", "D", 1), hop("D", "C", 2)], true), most_suspicious: null }) });
    renderPage(<Tracing />, { route: "/tracing?mode=route&source=A&target=C" });
    expect(await screen.findByText("not time-respecting")).toBeInTheDocument();
    expect(screen.getByText("time-respecting")).toBeInTheDocument();
    expect(screen.getByText("earlier than the previous hop", { exact: false })).toBeInTheDocument();
    expect(screen.getByText("No such route.")).toBeInTheDocument();
  });
});

describe("7. Account investigation and model analytics", () => {
  it("renders the account profile and adds a case note", async () => {
    const calls = mockApi({
      "/accounts/AC1": () => ({ account: { account_id: "AC1", account_type: "personal", opened_at: "2024-06-26T00:00:00Z", generator_mule_flag: true },
        stats: { out_count: 39, in_count: 24, out_volume: 43400, in_volume: 33000, counterparties: 32, flagged_tx: 18, illicit_tx: 18, max_risk: 0.93, first_seen: 0, last_seen: 86400 * 87 },
        risk: 0.93, timeline: [], counterparties: [], ground_truth_patterns: [{ pattern_type: "fan_in", transactions: 4 }], case_notes: [] }),
      "/transactions": () => page(),
      "/graph/network": () => ({ center: "AC1", depth: 1, nodes: [], edges: [], truncated: false, total_reachable: 0 }),
      "/cases": (_u, init) => (init?.method === "POST" ? { id: 1, ...JSON.parse(String(init.body)), dataset_id: "synthetic", author: "analyst", created_at: "2026-01-01T00:00:00Z" } : []),
    });
    renderPage(<AccountDetail />, { route: "/accounts/AC1", path: "/accounts/:id" });
    expect(await screen.findByText("$43.4k")).toBeInTheDocument();
    expect(screen.getByText("87 days")).toBeInTheDocument();
    expect(screen.getByText("4 transactions")).toBeInTheDocument();
    await userEvent.type(screen.getByLabelText("New note"), "Escalate: fan-in ring");
    await userEvent.click(screen.getByRole("button", { name: "Add note" }));
    await waitFor(() => expect(calls.find((c) => c.path === "/cases" && c.method === "POST")?.body)
      .toMatchObject({ subject_type: "account", subject_id: "AC1", body: "Escalate: fan-in ring", status: "open" }));
  });
  it("compares models on the held-out test period", async () => {
    const detail = (m: (typeof models)[number]) => ({ ...m, split: { train: [1, 60], val: [61, 75], test: [76, 90] },
      split_sizes: { train: { n: 100, positives: 2 }, val: { n: 50, positives: 1 }, test: { n: 50, positives: 1 } },
      test_curves: { pr: [{ x: 0, y: 1 }], roc: [{ x: 0, y: 0 }] }, per_time_step: [{ time_step: 76, n: 10, positives: 1, flagged: 1, precision: 1, recall: 1, f1: 1 }],
      feature_importance: null, global_shap: [{ feature: "log_amount", description: "transaction amount", mean_abs_shap: 0.1 }] });
    mockApi({ "/analytics/models": () => ({ dataset: "synthetic", is_real: false, disclaimer: "x", models: models.map(detail) }),
      "/analytics/patterns": () => ({ models: [] }), "/analytics/agreement": () => ({ pairs: [{ a_label: "logistic_regression", b_label: "random_forest", spearman: 0.58, top_k: 200, top_k_overlap: 0.46 }] }) });
    renderPage(<Analytics />);
    expect(await screen.findByText("Model comparison")).toBeInTheDocument();
    expect(screen.getByText(/these results only check the pipeline/)).toBeInTheDocument();
    expect(screen.getByText("0.580")).toBeInTheDocument();
    expect(screen.getAllByText("caught illicit")).toHaveLength(2);
    expect(screen.getByText("reported once")).toBeInTheDocument();
  });
});
