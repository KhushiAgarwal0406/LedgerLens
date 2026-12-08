import clsx from "clsx";
import { ArrowRight } from "lucide-react";
import { useMemo, useState } from "react";
import { useSearchParams } from "react-router-dom";
import type { GraphNode, Hop } from "../api/client";
import { CytoGraph, type CyEdge, type CyNode } from "../components/CytoGraph";
import { AccountLink, Empty, ErrorState, Loading, PageHeader, Panel, RiskBadge, Segmented } from "../components/ui";
import { fmtDuration, fmtInt, fmtMoney, fmtTime } from "../lib/format";
import { useApi } from "../lib/hooks";
import { useWorkspace } from "../lib/workspace";

interface TraceItem { node: string; time: number; hops: number; via: Hop; path_max_risk: number; path: Hop[]; node_risk: number }
interface Trace { node: string; direction: string; temporal_reach: number; static_reach: number; dfs_preview: string[]; items: TraceItem[];
  truncated: boolean; tree: { nodes: GraphNode[]; edges: Hop[] }; elapsed_ms: { temporal: number; static: number } }
interface PathRes { nodes: string[]; hops: Hop[]; length: number; time_respecting: boolean; max_risk: number; algorithm: string; elapsed_ms: number; cost?: number }
interface Paths { source: string; target: string; fewest_hops: PathRes | null; earliest_arrival: PathRes | null; most_suspicious: PathRes | null }

function HopList({ hops, isStep }: { hops: Hop[]; isStep: boolean }) {
  return (
    <ol className="space-y-1.5 text-[12.5px]">
      {hops.map((h, i) => {
        const backwards = i > 0 && h.timestamp <= hops[i - 1].timestamp;
        return (
          <li key={h.tx_id + i} className="grid grid-cols-[1fr_auto] gap-2 items-center rounded-md bg-abyss/50 border border-seam px-2.5 py-1.5">
            <div className="min-w-0">
              <div className="flex items-center gap-1.5 id truncate"><AccountLink id={h.source} isNode={isStep} /><ArrowRight className="size-3 text-dim shrink-0" /><AccountLink id={h.target} isNode={isStep} /></div>
              <div className={clsx("text-[11px] tabular-nums", backwards ? "text-critical" : "text-dim")}>
                {isStep ? `step ${h.timestamp}` : fmtTime(h.timestamp)}{!isStep && ` · ${fmtMoney(h.amount)}`}{backwards && " · earlier than the previous hop"}
              </div>
            </div>
            <RiskBadge score={h.risk} />
          </li>
        );
      })}
    </ol>
  );
}

function FollowMoney({ isStep }: { isStep: boolean }) {
  const [sp, setSp] = useSearchParams();
  const node = sp.get("node") ?? "";
  const direction = (sp.get("direction") as "forward" | "backward") ?? "forward";
  const [form, setForm] = useState({ node, start: sp.get("start") ?? "", end: sp.get("end") ?? "", hops: sp.get("max_hops") ?? "3" });
  const [sel, setSel] = useState<string | null>(null);
  const toApi = (v: string) => (v ? (isStep ? v : `${v}:00Z`) : undefined);
  const q = useApi<Trace>(node ? "/graph/trace" : null, { node, direction, start: toApi(sp.get("start") ?? ""), end: toApi(sp.get("end") ?? ""), max_hops: sp.get("max_hops") ?? 3, limit: 40 });
  const selected = q.data?.items.find((i) => i.node === sel);

  const graph = useMemo(() => {
    if (!q.data) return { nodes: [] as CyNode[], edges: [] as CyEdge[] };
    const hl = new Set(selected?.path.map((h) => h.tx_id) ?? []);
    return {
      nodes: q.data.tree.nodes.map((n) => ({ id: n.id, risk: n.risk, kind: n.kind, isCenter: n.id === node, label: n.id })),
      edges: q.data.tree.edges.map((e) => ({ id: e.tx_id, source: e.source, target: e.target, risk: e.risk ?? 0, highlight: hl.has(e.tx_id),
        dim: hl.size > 0 && !hl.has(e.tx_id), label: isStep || !hl.has(e.tx_id) ? "" : fmtMoney(e.amount, true) })),
    };
  }, [q.data, selected, node, isStep]);

  const run = () => {
    const next: Record<string, string> = { mode: "follow", node: form.node.trim(), direction, max_hops: form.hops };
    if (form.start) next.start = form.start;
    if (form.end) next.end = form.end;
    setSel(null);
    setSp(next);
  };

  return (
    <div className="grid grid-cols-1 xl:grid-cols-[340px_1fr] gap-4">
      <div className="space-y-4">
        <Panel title="Follow the money" sub="Only routes where every transfer happens after the previous one count: money cannot travel back in time.">
          <form className="space-y-3" onSubmit={(e) => { e.preventDefault(); if (form.node.trim()) run(); }}>
            <div><label className="label" htmlFor="t-node">{isStep ? "Transaction" : "Account"}</label>
              <input id="t-node" className="input w-full id" required value={form.node} onChange={(e) => setForm({ ...form, node: e.target.value })} /></div>
            <Segmented label="Direction" value={direction} onChange={(d) => { const n = new URLSearchParams(sp); n.set("direction", d); setSp(n); setSel(null); }}
              options={[{ value: "forward", label: "Where did it go?" }, { value: "backward", label: "Where did it come from?" }]} />
            <div className="grid grid-cols-2 gap-3">
              <div><label className="label" htmlFor="t-start">{isStep ? "From step" : "From (UTC)"}</label>
                <input id="t-start" type={isStep ? "number" : "datetime-local"} className="input w-full" value={form.start} onChange={(e) => setForm({ ...form, start: e.target.value })} /></div>
              <div><label className="label" htmlFor="t-end">{isStep ? "To step" : "To (UTC)"}</label>
                <input id="t-end" type={isStep ? "number" : "datetime-local"} className="input w-full" value={form.end} onChange={(e) => setForm({ ...form, end: e.target.value })} /></div>
            </div>
            <div><label className="label" htmlFor="t-hops">Max hops</label>
              <select id="t-hops" className="input w-full" value={form.hops} onChange={(e) => setForm({ ...form, hops: e.target.value })}>{[1, 2, 3, 4, 5, 6].map((h) => <option key={h}>{h}</option>)}</select></div>
            <button className="btn-primary w-full justify-center">Trace</button>
          </form>
        </Panel>
        {q.data && (
          <Panel title="Time changes the answer">
            <div className="space-y-2 text-[13px]">
              {[["Reachable ignoring time (BFS)", q.data.static_reach, "#8fa3bf"], ["Reachable in time order", q.data.temporal_reach, "#3fd0e0"]].map(([l, v, c]) => (
                <div key={l as string}>
                  <div className="flex justify-between"><span className="text-mist">{l}</span><span className="tabular-nums">{fmtInt(v as number)}</span></div>
                  <div className="h-1.5 rounded-full bg-seam mt-1"><div className="h-full rounded-full" style={{ width: `${((v as number) / Math.max(1, q.data!.static_reach)) * 100}%`, background: c as string }} /></div>
                </div>))}
              <p className="text-xs text-dim">{fmtInt(q.data.static_reach - q.data.temporal_reach)} {isStep ? "nodes" : "accounts"} are connected but could not have received this money within {sp.get("max_hops") ?? 3} hops. Scan took {q.data.elapsed_ms.temporal} ms.</p>
            </div>
          </Panel>
        )}
      </div>

      <div className="space-y-4 min-w-0">
        {!node ? <Panel><Empty>Enter a starting {isStep ? "transaction" : "account"} to trace where its money went or came from.</Empty></Panel>
          : q.isPending ? <Panel><Loading label="Tracing" /></Panel> : q.error ? <ErrorState error={q.error} /> : q.data && (
            <>
              <Panel title="Trace tree" sub={`${q.data.items.length} highest-risk ${direction === "forward" ? "destinations" : "sources"}${q.data.truncated ? " shown" : ""}; select one to highlight its route`} bodyClass="p-2">
                <CytoGraph nodes={graph.nodes} edges={graph.edges} layout="breadthfirst" roots={[node]} height={420} selected={sel}
                  ariaLabel="Trace tree" onNode={(id) => setSel(id === node ? null : id)} />
              </Panel>
              <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
                <Panel title={direction === "forward" ? "Destinations" : "Sources"} sub="Ranked by the riskiest transfer on the route" bodyClass="max-h-[420px] overflow-y-auto">
                  <table className="table">
                    <thead><tr><th>{isStep ? "Transaction" : "Account"}</th><th>Hops</th><th>{direction === "forward" ? "Earliest arrival" : "Latest departure"}</th><th>Route risk</th></tr></thead>
                    <tbody>{q.data.items.map((i) => (
                      <tr key={i.node} className={clsx("clickable", sel === i.node && "bg-ledger-2")} onClick={() => setSel(i.node)}>
                        <td className="id">{i.node}</td><td className="tabular-nums">{i.hops}</td>
                        <td className="tabular-nums text-mist">{isStep ? `step ${i.time}` : fmtTime(i.time)}</td>
                        <td><RiskBadge score={i.path_max_risk} /></td>
                      </tr>))}
                    </tbody>
                  </table>
                </Panel>
                <Panel title="Route" sub={selected ? `${selected.hops} transfers, ${isStep ? "" : fmtDuration(selected.path.at(-1)!.timestamp - selected.path[0].timestamp)}` : undefined}>
                  {selected ? <HopList hops={selected.path} isStep={isStep} /> : <Empty>Select a row or a node in the tree.</Empty>}
                </Panel>
              </div>
            </>
          )}
      </div>
    </div>
  );
}

function RouteFinder({ isStep }: { isStep: boolean }) {
  const [sp, setSp] = useSearchParams();
  const source = sp.get("source") ?? "", target = sp.get("target") ?? "";
  const [form, setForm] = useState({ source, target });
  const [which, setWhich] = useState<"fewest_hops" | "earliest_arrival" | "most_suspicious">("most_suspicious");
  const q = useApi<Paths>(source && target ? "/graph/paths" : null, { source, target });
  const cards = [
    { key: "fewest_hops" as const, title: "Fewest hops", note: "Breadth-first search. Ignores time, so the route may not be possible for real money." },
    { key: "earliest_arrival" as const, title: "Earliest arrival", note: "Time-respecting scan: every transfer after the previous one." },
    { key: "most_suspicious" as const, title: "Most suspicious", note: "Dijkstra with edge cost 1 − risk + 0.05: prefers high-risk transfers." },
  ];
  const graph = useMemo(() => {
    if (!q.data) return { nodes: [] as CyNode[], edges: [] as CyEdge[] };
    const nodes = new Map<string, CyNode>();
    const edges = new Map<string, CyEdge>();
    for (const c of cards) {
      const p = q.data[c.key];
      if (!p) continue;
      for (const h of p.hops) {
        for (const n of [h.source, h.target]) if (!nodes.has(n)) nodes.set(n, { id: n, risk: 0, isCenter: n === source || n === target });
        edges.set(h.tx_id, { id: h.tx_id, source: h.source, target: h.target, risk: h.risk ?? 0, label: isStep ? "" : fmtMoney(h.amount, true) });
      }
    }
    const sel = new Set(q.data[which]?.hops.map((h) => h.tx_id) ?? []);
    for (const e of edges.values()) { e.highlight = sel.has(e.id); e.dim = !sel.has(e.id); }
    for (const e of edges.values()) {
      const n = nodes.get(e.target)!; n.risk = Math.max(n.risk, e.risk);
    }
    return { nodes: [...nodes.values()], edges: [...edges.values()] };
  }, [q.data, which, source, target, isStep]);  // eslint-disable-line react-hooks/exhaustive-deps

  return (
    <div className="space-y-4">
      <Panel bodyClass="px-4 py-3">
        <form className="flex flex-wrap items-end gap-3" onSubmit={(e) => { e.preventDefault(); setSp({ mode: "route", source: form.source.trim(), target: form.target.trim() }); }}>
          <div><label className="label" htmlFor="r-s">From</label><input id="r-s" required className="input w-48 id" value={form.source} onChange={(e) => setForm({ ...form, source: e.target.value })} /></div>
          <div><label className="label" htmlFor="r-t">To</label><input id="r-t" required className="input w-48 id" value={form.target} onChange={(e) => setForm({ ...form, target: e.target.value })} /></div>
          <button className="btn-primary">Find routes</button>
          <button type="button" className="btn-ghost" onClick={() => setForm({ source: form.target, target: form.source })}>Swap</button>
        </form>
      </Panel>
      {!source ? <Panel><Empty>Enter two {isStep ? "transactions" : "accounts"} to compare three ways of connecting them.</Empty></Panel>
        : q.isPending ? <Panel><Loading label="Searching routes" /></Panel> : q.error ? <ErrorState error={q.error} /> : q.data && (
          <>
            <div className="grid grid-cols-1 lg:grid-cols-3 gap-4">
              {cards.map((c) => {
                const p = q.data![c.key];
                return (
                  <Panel key={c.key} title={c.title} sub={c.note} className={clsx("cursor-pointer", which === c.key && "border-signal/60")}
                    actions={<button className="btn-ghost h-7" onClick={() => setWhich(c.key)} aria-pressed={which === c.key}>{which === c.key ? "Shown" : "Show"}</button>}>
                    {!p ? <Empty>No such route.</Empty> : (
                      <>
                        <div className="flex flex-wrap gap-3 text-xs text-mist mb-2 tabular-nums">
                          <span>{p.length} hops</span><span>{p.elapsed_ms} ms</span>
                          <span className={p.time_respecting ? "text-low" : "text-critical"}>{p.time_respecting ? "time-respecting" : "not time-respecting"}</span>
                        </div>
                        <HopList hops={p.hops} isStep={isStep} />
                      </>
                    )}
                  </Panel>
                );
              })}
            </div>
            <Panel title="All three routes" sub="The selected route is highlighted" bodyClass="p-2">
              <CytoGraph nodes={graph.nodes} edges={graph.edges} layout="breadthfirst" roots={[source]} height={380} ariaLabel="Routes between two nodes" />
            </Panel>
          </>
        )}
    </div>
  );
}

export default function Tracing() {
  const { current } = useWorkspace();
  const [sp, setSp] = useSearchParams();
  const mode = sp.get("mode") === "route" || (sp.get("source") && !sp.get("node")) ? "route" : "follow";
  const isStep = current?.kind !== "synthetic";
  return (
    <>
      <PageHeader title="Transaction tracing"
        description="Trace funds through the graph with time-respecting algorithms written from scratch, and compare them with routes that ignore time.">
        <Segmented label="Tracing mode" value={mode} onChange={(m) => setSp({ mode: m })}
          options={[{ value: "follow", label: "Follow the money" }, { value: "route", label: "Route between two" }]} />
      </PageHeader>
      {mode === "follow" ? <FollowMoney isStep={isStep} /> : <RouteFinder isStep={isStep} />}
    </>
  );
}
