import { ArrowLeft, Network, Route as RouteIcon } from "lucide-react";
import { useMemo, useState } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";
import { Bar, CartesianGrid, ComposedChart, Line, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import type { Network as Net, Page, Tx } from "../api/client";
import { CaseNotes } from "../components/CaseNotes";
import { ChartTooltip } from "../components/charts";
import { CytoGraph } from "../components/CytoGraph";
import { TxDrawer } from "../components/TxDrawer";
import { AccountLink, ErrorState, FlagChip, LabelChip, Loading, Pager, Panel, PatternChip, RiskBadge, Stat } from "../components/ui";
import { fmtInt, fmtMoney, fmtPct, fmtTime, PATTERN_LABEL } from "../lib/format";
import { useApi } from "../lib/hooks";
import { useWorkspace } from "../lib/workspace";

interface Detail {
  account: { account_id: string; account_type: string; opened_at: string; generator_mule_flag: boolean };
  stats: { out_count: number; in_count: number; out_volume: number; in_volume: number; counterparties: number; flagged_tx: number;
    illicit_tx: number; max_risk: number; first_seen: number | null; last_seen: number | null };
  risk: number;
  timeline: { time_step: number; in: number; out: number; count: number; max_risk: number; flagged: number }[];
  counterparties: { account_id: string; account_type: string | null; sent: number; received: number; count: number; max_risk: number; flagged: number }[];
  ground_truth_patterns: { pattern_type: string; transactions: number }[];
}

export default function AccountDetail() {
  const { id = "" } = useParams();
  const nav = useNavigate();
  const { model } = useWorkspace();
  const [page, setPage] = useState(1);
  const [drawer, setDrawer] = useState<string | null>(null);
  const q = useApi<Detail>(`/accounts/${encodeURIComponent(id)}`);
  const txs = useApi<Page<Tx>>("/transactions", { account: id, sort: "timestamp", order: "desc", page, page_size: 15 }, { keepPrevious: true });
  const net = useApi<Net>("/graph/network", { center: id, depth: 1, max_nodes: 60 });
  const graph = useMemo(() => ({
    nodes: (net.data?.nodes ?? []).map((n) => ({ id: n.id, risk: n.risk, kind: n.kind, isCenter: n.is_center, illicit: n.illicit_tx > 0, label: n.is_center || n.risk > 0.5 ? n.id : "" })),
    edges: (net.data?.edges ?? []).map((e) => ({ id: e.id, source: e.source, target: e.target, risk: e.max_risk, width: 1 + Math.min(4, Math.log2(1 + e.count)) })),
  }), [net.data]);

  if (q.isPending) return <Loading />;
  if (q.error) return <ErrorState error={q.error} />;
  const d = q.data!;
  const s = d.stats;
  const thr = model?.decision_threshold;
  return (
    <>
      <div className="flex flex-wrap items-start justify-between gap-4 mb-5">
        <div>
          <Link to="/accounts" className="text-xs text-mist hover:text-signal inline-flex items-center gap-1"><ArrowLeft className="size-3" /> Accounts</Link>
          <h1 className="id text-[22px] text-paper mt-1">{d.account.account_id}</h1>
          <div className="flex flex-wrap items-center gap-3 text-[13px] text-mist mt-1">
            <span>{d.account.account_type[0].toUpperCase() + d.account.account_type.slice(1)} account</span>
            <span>opened {new Date(d.account.opened_at).toLocaleDateString("en-GB", { day: "numeric", month: "short", year: "numeric" })}</span>
            <RiskBadge score={d.risk} threshold={thr} />
          </div>
        </div>
        <div className="flex flex-wrap gap-2">
          <Link className="btn-ghost" to={`/network?center=${id}`}><Network className="size-4" /> Network</Link>
          <Link className="btn-ghost" to={`/tracing?node=${id}&direction=forward`}><RouteIcon className="size-4" /> Trace outflows</Link>
          <Link className="btn-ghost" to={`/tracing?node=${id}&direction=backward`}><RouteIcon className="size-4 -scale-x-100" /> Trace inflows</Link>
        </div>
      </div>

      <div className="grid grid-cols-2 md:grid-cols-3 xl:grid-cols-6 gap-3 mb-4">
        <Stat label="Sent" value={fmtMoney(s.out_volume, true)} hint={`${fmtInt(s.out_count)} payments`} />
        <Stat label="Received" value={fmtMoney(s.in_volume, true)} hint={`${fmtInt(s.in_count)} payments`} />
        <Stat label="Counterparties" value={fmtInt(s.counterparties)} />
        <Stat label="Alerted transactions" value={fmtInt(s.flagged_tx)} tone="risk" hint={`peak risk ${fmtPct(s.max_risk)}`} />
        <Stat label="Labelled illicit" value={fmtInt(s.illicit_tx)} hint="generator ground truth" />
        <Stat label="Active" value={s.first_seen != null && s.last_seen != null ? `${Math.round((s.last_seen! - s.first_seen) / 86400)} days` : "—"} hint={s.first_seen != null ? `${fmtTime(s.first_seen)} – ${fmtTime(s.last_seen)}` : undefined} />
      </div>

      <div className="grid grid-cols-1 xl:grid-cols-[1fr_380px] gap-4">
        <div className="space-y-4 min-w-0">
          <Panel title="Activity and risk over time" sub="Money in and out per day, with the day's highest transaction risk">
            <div className="h-[230px]">
              <ResponsiveContainer>
                <ComposedChart data={d.timeline} margin={{ top: 8, right: 4, left: 4, bottom: 0 }}>
                  <CartesianGrid vertical={false} />
                  <XAxis dataKey="time_step" tickLine={false} axisLine={false} />
                  <YAxis yAxisId="m" tickLine={false} axisLine={false} tickFormatter={(v) => (v >= 1000 ? `$${v / 1000}k` : `$${v}`)} width={50} />
                  <YAxis yAxisId="r" orientation="right" domain={[0, 1]} tickLine={false} axisLine={false} tickFormatter={(v) => `${v * 100}%`} width={40} />
                  <Tooltip content={<ChartTooltip labelPrefix="Day" valueFormat={(v, n) => (n === "Peak risk" ? fmtPct(v) : fmtMoney(v))} />} cursor={{ fill: "#ffffff08" }} />
                  <Bar yAxisId="m" dataKey="in" name="Received" fill="#4c86f5" radius={[2, 2, 0, 0]} />
                  <Bar yAxisId="m" dataKey="out" name="Sent" fill="#3fd0e0" fillOpacity={0.55} radius={[2, 2, 0, 0]} />
                  <Line yAxisId="r" dataKey="max_risk" name="Peak risk" stroke="#f2774e" dot={false} strokeWidth={1.6} type="stepAfter" />
                </ComposedChart>
              </ResponsiveContainer>
            </div>
          </Panel>

          <Panel title="Transactions" bodyClass="" sub="Select a row for scores, inputs and notes">
            {txs.error ? <div className="px-4"><ErrorState error={txs.error} compact /></div> : !txs.data ? <Loading /> : (
              <>
                <div className="overflow-x-auto">
                  <table className="table">
                    <thead><tr><th>Time (UTC)</th><th>Direction</th><th>Counterparty</th><th className="text-right!">Amount</th><th>Type</th><th>Risk</th><th>Decision</th><th>Truth</th><th>Pattern</th></tr></thead>
                    <tbody>{txs.data.items.map((t) => {
                      const out = t.sender === id;
                      return (
                        <tr key={t.tx_id} className="clickable" onClick={() => setDrawer(t.tx_id)}>
                          <td className="tabular-nums text-mist">{fmtTime(t.timestamp)}</td>
                          <td className={out ? "text-signal" : "text-[#9dbcff]"}>{out ? "Sent" : "Received"}</td>
                          <td><AccountLink id={out ? t.receiver : t.sender} /></td>
                          <td className="text-right tabular-nums">{fmtMoney(t.amount)}</td>
                          <td className="text-mist capitalize">{t.tx_type?.replace("_", " ")}</td>
                          <td><RiskBadge score={t.score} threshold={thr} /></td><td><FlagChip flagged={t.flagged} /></td>
                          <td><LabelChip label={t.label} /></td><td><PatternChip type={t.pattern_type} /></td>
                        </tr>);
                    })}</tbody>
                  </table>
                </div>
                <Pager page={page} pageSize={15} total={txs.data.total} onPage={setPage} />
              </>
            )}
          </Panel>

          <Panel title="Counterparties" sub="Ranked by alerted transactions, then risk" bodyClass="overflow-x-auto">
            <table className="table">
              <thead><tr><th>Account</th><th>Type</th><th className="text-right!">Sent to</th><th className="text-right!">Received from</th><th className="text-right!">Transactions</th><th className="text-right!">Alerts</th><th>Peak risk</th></tr></thead>
              <tbody>{d.counterparties.map((c) => (
                <tr key={c.account_id}>
                  <td><AccountLink id={c.account_id} /></td><td className="text-mist capitalize">{c.account_type}</td>
                  <td className="text-right tabular-nums">{c.sent ? fmtMoney(c.sent) : "—"}</td><td className="text-right tabular-nums">{c.received ? fmtMoney(c.received) : "—"}</td>
                  <td className="text-right tabular-nums">{c.count}</td><td className="text-right tabular-nums">{c.flagged}</td><td><RiskBadge score={c.max_risk} threshold={thr} /></td>
                </tr>))}</tbody>
            </table>
          </Panel>
        </div>

        <div className="space-y-4">
          <Panel title="Direct counterparties" sub={net.data ? `${net.data.nodes.length - 1} accounts one hop away` : undefined} bodyClass="p-2">
            {net.error ? <ErrorState error={net.error} compact /> : !net.data ? <Loading /> :
              <CytoGraph nodes={graph.nodes} edges={graph.edges} height={300} ariaLabel="Direct counterparties" onNode={(n) => n !== id && nav(`/accounts/${n}`)} />}
          </Panel>
          <Panel title="Ground truth" sub="From the synthetic generator; never used as a model input">
            <div className="text-[13px] space-y-2">
              <div className="flex justify-between"><span className="text-mist">Generator mule account</span><span>{d.account.generator_mule_flag ? "yes" : "no"}</span></div>
              {d.ground_truth_patterns.length === 0 ? <p className="text-mist">Not part of any planted pattern.</p> :
                d.ground_truth_patterns.map((p) => (
                  <div key={p.pattern_type} className="flex justify-between"><span>{PATTERN_LABEL[p.pattern_type] ?? p.pattern_type}</span><span className="tabular-nums text-mist">{p.transactions} transactions</span></div>))}
            </div>
          </Panel>
          <Panel><CaseNotes subjectType="account" subjectId={id} /></Panel>
        </div>
      </div>
      <TxDrawer txId={drawer} onClose={() => setDrawer(null)} />
    </>
  );
}
