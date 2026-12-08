import { useMutation } from "@tanstack/react-query";
import clsx from "clsx";
import { Crosshair, Maximize2, Route as RouteIcon, UserSearch } from "lucide-react";
import { useMemo, useRef, useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { api, type GraphEdge, type GraphNode, type Hop, type Network as Net } from "../api/client";
import { CytoGraph, type CytoHandle, type CyEdge, type CyNode } from "../components/CytoGraph";
import { TxDrawer } from "../components/TxDrawer";
import { Empty, ErrorState, Loading, PageHeader, Panel, PatternChip, RiskBadge, Segmented } from "../components/ui";
import { fmtDuration, fmtInt, fmtMoney, fmtPct, fmtTime, PATTERN_LABEL } from "../lib/format";
import { useApi } from "../lib/hooks";
import { useWorkspace } from "../lib/workspace";

interface Component { size: number; edges: number; volume: number; max_risk: number; mean_risk: number; illicit_edges: number;
  has_cycle: boolean; ground_truth_patterns: Record<string, number>; nodes: string[] }
interface Components { graph_nodes: number; graph_edges: number; total_components: number; elapsed_ms: number; components: Component[] }
interface Stats { nodes: number; edges: number; wcc: { count: number; largest: number }; scc: { count: number; largest: number; nontrivial: number };
  has_cycle: boolean; timings_ms: Record<string, number> }
interface Cycle { nodes: string[]; hops: Hop[]; total_amount: number; duration: number | null; max_risk: number }
interface Chain { nodes: string[]; hops: Hop[]; length: number; start_amount: number; end_amount: number; duration_hours: number; max_risk: number; illicit_hops: number }

type Tab = "clusters" | "cycles" | "chains";
type Overlay = { title: string; nodes: string[]; hops: Hop[] } | null;

export default function NetworkPage() {
  const { current, params, model } = useWorkspace();
  const isAccounts = current?.kind === "synthetic";
  const [sp, setSp] = useSearchParams();
  const center = sp.get("center") ?? "";
  const [input, setInput] = useState(center);
  const [depth, setDepth] = useState(2);
  const [maxNodes, setMaxNodes] = useState(80);
  const [minRisk, setMinRisk] = useState(0);
  const [tab, setTab] = useState<Tab>("clusters");
  const [compKind, setCompKind] = useState<"weak" | "strong">("weak");
  const [overlay, setOverlay] = useState<Overlay>(null);
  const [sel, setSel] = useState<{ type: "node" | "edge"; id: string } | null>(null);
  const [drawer, setDrawer] = useState<string | null>(null);
  const cyRef = useRef<CytoHandle>(null);

  const top = useApi<{ items: { account_id: string; flagged_tx: number }[] }>(isAccounts ? "/accounts" : null, { sort: "flagged", page_size: 6 });
  const topTx = useApi<{ items: { tx_id: string }[] }>(!isAccounts ? "/transactions" : null, { sort: "score", page_size: 6 });
  const suggestions = isAccounts ? top.data?.items.map((a) => a.account_id) : topTx.data?.items.map((t) => t.tx_id);

  const net = useApi<Net>(center && !overlay ? "/graph/network" : null, { center, depth, max_nodes: maxNodes, min_risk: minRisk });
  const sub = useMutation({
    mutationFn: (nodes: string[]) => api<{ nodes: GraphNode[]; edges: GraphEdge[] }>("/graph/subgraph", params, {
      method: "POST", body: JSON.stringify({ nodes }) }),
  });
  const stats = useApi<Stats>("/graph/stats");
  const comps = useApi<Components>(tab === "clusters" ? "/graph/components" : null, { scope: "flagged", kind: compKind, min_size: 3, limit: 30 });
  const cycles = useApi<{ cycles: Cycle[]; truncated: boolean; elapsed_ms: number }>(tab === "cycles" && center ? "/graph/cycles" : null, { node: center, mode: "temporal", max_length: 6, window_days: 21 });
  const chains = useApi<{ chains: Chain[]; elapsed_ms: number }>(tab === "chains" && isAccounts ? "/graph/chains" : null, center ? { node: center, min_hops: 3 } : { min_hops: 4, limit: 40 });

  const go = (c: string) => { setOverlay(null); setSel(null); setInput(c); setSp({ center: c }, { replace: false }); };
  const showOverlay = (o: NonNullable<Overlay>) => { setOverlay(o); setSel(null); sub.mutate(o.nodes); };

  const graph = overlay ? sub.data : net.data;
  const { nodes, edges } = useMemo(() => {
    if (!graph) return { nodes: [] as CyNode[], edges: [] as CyEdge[] };
    const hl = new Set((overlay?.hops ?? []).map((h) => `${h.source}->${h.target}`));
    const big = graph.nodes.length > 60;
    return {
      nodes: graph.nodes.map((n) => ({ id: n.id, risk: n.risk, kind: n.kind, isCenter: n.is_center || n.id === center && !overlay,
        illicit: n.illicit_tx > 0 || n.label === 1, label: big && !n.is_center && n.risk < 0.5 ? "" : n.id })),
      edges: graph.edges.map((e) => ({ id: e.id, source: e.source, target: e.target, risk: e.max_risk,
        width: 1 + Math.min(4, Math.log2(1 + e.count)) + e.max_risk * 1.5, highlight: hl.has(e.id),
        dim: overlay ? hl.size > 0 && !hl.has(e.id) : false })),
    };
  }, [graph, overlay, center]);

  const selNode = sel?.type === "node" ? graph?.nodes.find((n) => n.id === sel.id) : undefined;
  const selEdge = sel?.type === "edge" ? graph?.edges.find((e) => e.id === sel.id) : undefined;
  const loading = overlay ? sub.isPending : net.isPending;
  const err = overlay ? sub.error : net.error;

  return (
    <>
      <PageHeader title="Network explorer"
        description={isAccounts
          ? "Accounts are nodes and payments are arrows. Node colour is the highest risk score among the account's transactions; a dashed red ring marks accounts in a labelled illicit transaction. Thicker arrows carry more payments."
          : "Elliptic transactions are nodes and Bitcoin flows are arrows. Node colour is the transaction's risk score; a dashed red ring marks labelled illicit transactions."} />

      <div className="grid grid-cols-1 xl:grid-cols-[300px_1fr_300px] gap-4">
        {/* controls */}
        <div className="space-y-4">
          <Panel title="Focus" bodyClass="px-4 pb-4 space-y-3">
            <form onSubmit={(e) => { e.preventDefault(); if (input.trim()) go(input.trim()); }} className="flex gap-2">
              <label htmlFor="center" className="sr-only">Centre node</label>
              <input id="center" className="input flex-1 id" placeholder={isAccounts ? "Account id" : "Transaction id"} value={input} onChange={(e) => setInput(e.target.value)} />
              <button className="btn-primary">Show</button>
            </form>
            {suggestions && suggestions.length > 0 && (
              <div>
                <div className="text-xs text-mist mb-1.5">{isAccounts ? "Accounts with the most alerts" : "Highest-risk transactions"}</div>
                <div className="flex flex-wrap gap-1.5">
                  {suggestions.map((s) => <button key={s} onClick={() => go(s)} className={clsx("chip id border-seam-2 hover:border-signal hover:text-signal", s === center && "border-signal text-signal")}>{s}</button>)}
                </div>
              </div>
            )}
            <div className="grid grid-cols-2 gap-3">
              <div><label className="label" htmlFor="depth">Hops from centre</label>
                <select id="depth" className="input w-full" value={depth} onChange={(e) => setDepth(Number(e.target.value))}>{[1, 2, 3].map((d) => <option key={d}>{d}</option>)}</select></div>
              <div><label className="label" htmlFor="maxn">Max nodes</label>
                <select id="maxn" className="input w-full" value={maxNodes} onChange={(e) => setMaxNodes(Number(e.target.value))}>{[40, 80, 120, 200, 300].map((d) => <option key={d}>{d}</option>)}</select></div>
            </div>
            <div>
              <label className="label" htmlFor="minrisk">Hide links below risk {fmtPct(minRisk, 0)}</label>
              <input id="minrisk" type="range" min={0} max={0.9} step={0.05} value={minRisk} onChange={(e) => setMinRisk(Number(e.target.value))} className="w-full accent-[#3fd0e0]" />
            </div>
          </Panel>

          {stats.data && (
            <Panel title="Whole-graph structure" sub="From-scratch algorithms on the full graph">
              <dl className="grid grid-cols-2 gap-y-2 text-[12.5px] tabular-nums">
                <dt className="text-mist">Nodes / edges</dt><dd className="text-right">{fmtInt(stats.data.nodes)} / {fmtInt(stats.data.edges)}</dd>
                <dt className="text-mist">Weak components</dt><dd className="text-right">{stats.data.wcc.count} <span className="text-dim">({stats.data.timings_ms.wcc} ms)</span></dd>
                <dt className="text-mist">Strong components</dt><dd className="text-right">{stats.data.scc.count} <span className="text-dim">({stats.data.timings_ms.scc} ms)</span></dd>
                <dt className="text-mist">Largest SCC</dt><dd className="text-right">{fmtInt(stats.data.scc.largest)}</dd>
                <dt className="text-mist">Contains a cycle</dt><dd className="text-right">{stats.data.has_cycle ? "yes" : "no"}</dd>
              </dl>
              {stats.data.scc.largest > stats.data.nodes * 0.8 && <p className="text-xs text-dim mt-2">Almost every node sits in one strongly connected component, so clusters are computed on the subgraph of alerted transactions instead.</p>}
            </Panel>
          )}
        </div>

        {/* canvas */}
        <Panel bodyClass="p-2 relative" title={overlay ? overlay.title : center ? <span>Neighbourhood of <span className="id text-signal">{center}</span></span> : "Choose a starting point"}
          sub={overlay ? `${overlay.nodes.length} nodes, highlighted route in cyan` : net.data ? `${net.data.nodes.length} of ${fmtInt(net.data.total_reachable)} nodes within ${depth} hops${net.data.truncated ? ", highest-risk kept" : ""}` : undefined}
          actions={<>
            {overlay && <button className="btn-ghost" onClick={() => { setOverlay(null); setSel(null); }}>Back to neighbourhood</button>}
            <button className="btn-ghost w-8 px-0 justify-center" aria-label="Fit graph" onClick={() => cyRef.current?.fit()}><Maximize2 className="size-4" /></button>
          </>}>
          {!center && !overlay ? <Empty>Enter an {isAccounts ? "account" : "transaction"} id, pick one of the suggestions, or open a suspicious cluster from the list.</Empty>
            : err ? <ErrorState error={err} /> : loading ? <div className="h-[560px] grid place-items-center"><Loading label="Laying out graph" /></div>
              : <CytoGraph ref={cyRef} nodes={nodes} edges={edges} height={560} selected={sel?.id}
                  ariaLabel="Transaction network graph" onNode={(id) => setSel({ type: "node", id })} onEdge={(id) => setSel({ type: "edge", id })} />}
          <div className="flex flex-wrap items-center gap-4 px-2 pt-2 text-[11px] text-mist">
            <span className="flex items-center gap-1.5">Risk <span className="h-2 w-24 rounded-full bg-[linear-gradient(90deg,#345c82,#3fb98a,#f0b54a,#f2774e,#ee4d6b)]" /></span>
            {isAccounts && <span>Square: business or merchant</span>}
            <span>Click a node or arrow for details</span>
          </div>
        </Panel>

        {/* inspector + analyses */}
        <div className="space-y-4">
          <Panel title="Selection">
            {selNode ? (
              <div className="space-y-3 text-[13px]">
                <div className="id text-paper text-[13.5px]">{selNode.id}</div>
                <dl className="grid grid-cols-2 gap-y-1.5">
                  <dt className="text-mist">Risk</dt><dd><RiskBadge score={selNode.risk} threshold={model?.decision_threshold} /></dd>
                  <dt className="text-mist">Type</dt><dd className="capitalize">{selNode.kind}</dd>
                  <dt className="text-mist">Links in view</dt><dd className="tabular-nums">{selNode.degree}</dd>
                  <dt className="text-mist">Alerted links</dt><dd className="tabular-nums">{selNode.flagged_tx}</dd>
                  {isAccounts && <><dt className="text-mist">Illicit-labelled</dt><dd className="tabular-nums">{selNode.illicit_tx}</dd></>}
                </dl>
                <div className="flex flex-wrap gap-2">
                  <button className="btn-ghost" onClick={() => go(selNode.id)}><Crosshair className="size-3.5" /> Centre here</button>
                  {isAccounts && <Link className="btn-ghost" to={`/accounts/${selNode.id}`}><UserSearch className="size-3.5" /> Investigate</Link>}
                  <Link className="btn-ghost" to={`/tracing?node=${selNode.id}`}><RouteIcon className="size-3.5" /> Trace</Link>
                </div>
              </div>
            ) : selEdge ? (
              <div className="space-y-2 text-[13px]">
                <div className="id"><span className="text-paper">{selEdge.source}</span> <span className="text-dim">→</span> <span className="text-paper">{selEdge.target}</span></div>
                <dl className="grid grid-cols-2 gap-y-1.5 tabular-nums">
                  <dt className="text-mist">Transactions</dt><dd>{selEdge.count}</dd>
                  {isAccounts && <><dt className="text-mist">Total</dt><dd>{fmtMoney(selEdge.total_amount)}</dd>
                    <dt className="text-mist">First / last</dt><dd className="text-xs">{fmtTime(selEdge.first_time)} – {fmtTime(selEdge.last_time)}</dd></>}
                  <dt className="text-mist">Peak risk</dt><dd><RiskBadge score={selEdge.max_risk} threshold={model?.decision_threshold} /></dd>
                  <dt className="text-mist">Alerts</dt><dd>{selEdge.flagged}</dd>
                </dl>
                <div className="flex flex-wrap gap-1.5 pt-1">
                  {selEdge.tx_ids.slice(0, 12).map((t) => <button key={t} className="chip id border-seam-2 hover:border-signal hover:text-signal" onClick={() => setDrawer(t)}>{t}</button>)}
                </div>
              </div>
            ) : <p className="text-[13px] text-mist">Nothing selected.</p>}
          </Panel>

          <Panel title="Analyses" bodyClass="px-4 pb-4"
            actions={<Segmented label="Analysis" value={tab} onChange={setTab}
              options={[{ value: "clusters", label: "Clusters" }, { value: "cycles", label: "Loops" }, ...(isAccounts ? [{ value: "chains" as Tab, label: "Chains" }] : [])]} />}>
            {tab === "clusters" && (
              <div>
                <div className="flex items-center justify-between mb-2">
                  <p className="text-xs text-mist">Components of the alerted-transaction subgraph{comps.data ? ` (${comps.data.elapsed_ms} ms)` : ""}</p>
                </div>
                <Segmented label="Component type" value={compKind} onChange={setCompKind}
                  options={[{ value: "weak", label: "Connected" }, { value: "strong", label: "Strongly connected" }]} />
                {comps.isPending ? <Loading /> : comps.error ? <ErrorState error={comps.error} compact /> : (
                  <ul className="mt-3 space-y-2 max-h-[420px] overflow-y-auto pr-1">
                    {comps.data?.components.map((c, i) => (
                      <li key={i}>
                        <button onClick={() => showOverlay({ title: `Cluster of ${c.size} ${isAccounts ? "accounts" : "transactions"}`, nodes: c.nodes.slice(0, 250), hops: [] })}
                          className="w-full text-left rounded-lg border border-seam hover:border-signal/60 p-2.5 text-[12.5px]">
                          <div className="flex justify-between"><span className="text-paper">{c.size} nodes · {c.edges} alerted links</span><RiskBadge score={c.max_risk} /></div>
                          <div className="text-mist mt-1 flex flex-wrap gap-1">
                            {Object.entries(c.ground_truth_patterns).map(([p, n]) => <span key={p} className="chip border-seam-2">{PATTERN_LABEL[p] ?? p} {n}</span>)}
                            {c.has_cycle && <span className="chip border-seam-2">contains loop</span>}
                          </div>
                        </button>
                      </li>))}
                    {comps.data?.components.length === 0 && <Empty>No alerted clusters of 3 or more nodes.</Empty>}
                  </ul>
                )}
              </div>
            )}
            {tab === "cycles" && (!center ? <Empty>Choose a centre node to search for money that comes back to it.</Empty>
              : cycles.isPending ? <Loading label="Searching time-respecting loops" /> : cycles.error ? <ErrorState error={cycles.error} compact /> : (
                <div>
                  <p className="text-xs text-mist mb-2">Loops back to the centre where each payment happens after the previous one, within 21 days ({cycles.data?.elapsed_ms} ms).</p>
                  <ul className="space-y-2 max-h-[420px] overflow-y-auto pr-1">
                    {cycles.data?.cycles.map((c, i) => (
                      <li key={i}><button onClick={() => showOverlay({ title: `Round trip, ${c.hops.length} hops`, nodes: c.nodes.slice(0, -1), hops: c.hops })}
                        className="w-full text-left rounded-lg border border-seam hover:border-signal/60 p-2.5 text-[12.5px]">
                        <div className="flex justify-between"><span>{c.hops.length} hops · {fmtMoney(c.total_amount, true)}</span><RiskBadge score={c.max_risk} /></div>
                        <div className="text-mist mt-0.5">completed in {fmtDuration(c.duration)}</div>
                      </button></li>))}
                    {cycles.data?.cycles.length === 0 && <Empty>No time-respecting loop through this node.</Empty>}
                  </ul>
                </div>))}
            {tab === "chains" && (chains.isPending ? <Loading label="Searching layering chains" /> : chains.error ? <ErrorState error={chains.error} compact /> : (
              <div>
                <p className="text-xs text-mist mb-2">{center ? "Chains starting at the centre" : "Longest chains in the graph"}: funds passed on within 72 h at nearly the same amount ({chains.data?.elapsed_ms} ms).</p>
                <ul className="space-y-2 max-h-[420px] overflow-y-auto pr-1">
                  {chains.data?.chains.map((c, i) => (
                    <li key={i}><button onClick={() => showOverlay({ title: `Layering chain, ${c.length} hops`, nodes: c.nodes, hops: c.hops })}
                      className="w-full text-left rounded-lg border border-seam hover:border-signal/60 p-2.5 text-[12.5px]">
                      <div className="flex justify-between"><span>{c.length} hops · {fmtMoney(c.start_amount, true)} → {fmtMoney(c.end_amount, true)}</span><RiskBadge score={c.max_risk} /></div>
                      <div className="text-mist mt-0.5 flex gap-2">{fmtDuration(c.duration_hours * 3600)} {c.illicit_hops === c.length && <PatternChip type="layering" />}</div>
                    </button></li>))}
                  {chains.data?.chains.length === 0 && <Empty>No layering chain {center ? "starts at this node" : "found"}.</Empty>}
                </ul>
              </div>))}
          </Panel>
        </div>
      </div>
      <TxDrawer txId={drawer} onClose={() => setDrawer(null)} />
    </>
  );
}
