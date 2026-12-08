import { useMemo, useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import {
  Bar, BarChart, CartesianGrid, ComposedChart, Line, ResponsiveContainer, Tooltip, XAxis, YAxis,
} from "recharts";
import type { Dashboard as D } from "../api/client";
import {
  AccountLink, Empty, ErrorState, FlagChip, LabelChip, Loading, PageHeader, Panel, PatternChip, RiskBadge, Stat,
  SyntheticNote,
} from "../components/ui";
import { ChartTooltip } from "../components/charts";
import { fmtInt, fmtMoney, fmtPct, fmtTime, PATTERN_LABEL, riskColor } from "../lib/format";
import { useApi } from "../lib/hooks";
import { useWorkspace } from "../lib/workspace";

/** Day-by-day tape: bar height = transaction count, colour = share of the day's transactions the model flagged. */
function RiskTape({ daily, isStep }: { daily: D["daily"]; isStep: boolean }) {
  const nav = useNavigate();
  const [hover, setHover] = useState<D["daily"][number] | null>(null);
  const maxCount = Math.max(...daily.map((d) => d.count), 1);
  const maxRate = Math.max(...daily.map((d) => (d.count ? d.flagged / d.count : 0)), 1e-6);
  const shown = hover ?? daily.reduce((a, b) => (b.flagged > a.flagged ? b : a), daily[0]);
  return (
    <section className="panel px-5 pt-4 pb-3" aria-label="Daily risk tape">
      <div className="flex flex-wrap items-baseline justify-between gap-3">
        <div>
          <h2 className="panel-title">Risk tape</h2>
          <p className="panel-sub">Each bar is one {isStep ? "time step" : "day"}: height shows volume, colour shows the share of
            transactions the model flagged. Select a bar to review that {isStep ? "step" : "day"}.</p>
        </div>
        {shown && (
          <div className="text-right tabular-nums text-[13px]">
            <span className="text-mist">{isStep ? "Step" : "Day"} {shown.time_step}{hover ? "" : " (peak alerts)"}: </span>
            <span className="text-paper">{fmtInt(shown.count)} transactions</span>
            <span className="text-mist"> · </span>
            <span className="text-high">{fmtInt(shown.flagged)} alerts</span>
            <span className="text-mist"> · </span>
            <span className="text-critical">{fmtInt(shown.illicit)} labelled illicit</span>
          </div>
        )}
      </div>
      <div className="mt-3 flex items-end gap-[2px] h-[92px]" onMouseLeave={() => setHover(null)}>
        {daily.map((d, i) => {
          const rate = d.count ? d.flagged / d.count : 0;
          return (
            <button key={d.time_step} aria-label={`${isStep ? "Step" : "Day"} ${d.time_step}: ${d.flagged} alerts`}
              className="tape-bar flex-1 min-w-[3px] rounded-t-[2px] hover:brightness-125 focus-visible:brightness-150"
              style={{ height: `${12 + (d.count / maxCount) * 80}px`, background: riskColor(0.12 + 0.88 * (rate / maxRate)),
                animationDelay: `${i * 6}ms` }}
              onMouseEnter={() => setHover(d)} onFocus={() => setHover(d)}
              onClick={() => nav(`/transactions?step_from=${d.time_step}&step_to=${d.time_step}&sort=score`)} />
          );
        })}
      </div>
      <div className="flex justify-between text-[11px] text-dim mt-1.5 tabular-nums">
        <span>{isStep ? "Step" : "Day"} {daily[0]?.time_step}</span><span>{isStep ? "Step" : "Day"} {daily.at(-1)?.time_step}</span>
      </div>
    </section>
  );
}

export default function Dashboard() {
  const { current } = useWorkspace();
  const q = useApi<D>("/dashboard");
  const isStep = current?.kind !== "synthetic";
  const hist = useMemo(() => q.data?.risk_histogram.map((b) => ({ ...b, name: `${Math.round(b.from * 100)}`, logc: b.count || 0.8 })), [q.data]);
  if (q.isPending) return <Loading />;
  if (q.error) return <ErrorState error={q.error} />;
  const d = q.data!;
  const k = d.kpis;
  const thr = d.model?.decision_threshold;
  return (
    <>
      <PageHeader title="Financial intelligence dashboard"
        description={<>Activity, alerts and planted typologies across the {current?.name}. Alerts are
          transactions whose {d.model?.label ?? "model"} risk score is at or above its validation-chosen threshold
          {thr != null && <> ({fmtPct(thr)})</>}.</>}>
        {!current?.is_real && <SyntheticNote />}
      </PageHeader>

      <div className="grid grid-cols-2 md:grid-cols-3 xl:grid-cols-6 gap-3 mb-4">
        <Stat label="Transactions" value={fmtInt(k.transactions)} hint={`${k.periods} ${isStep ? "time steps" : "days"}`} />
        <Stat label="Volume" value={isStep ? "n/a" : fmtMoney(k.volume, true)} hint={isStep ? "Elliptic has no amounts" : `${fmtInt(k.accounts)} accounts`} />
        <Stat label="Model alerts" value={fmtInt(k.flagged)} hint={`${fmtPct(k.alert_rate, 2)} of transactions`} tone="risk" />
        <Stat label="Alerted volume" value={isStep ? "n/a" : fmtMoney(k.flagged_volume, true)} hint="sum of alerted amounts" />
        <Stat label="Labelled illicit" value={fmtInt(k.labelled_illicit)} hint={isStep ? `${fmtInt(k.unknown_labels)} unknown labels` : "generator ground truth"} />
        <Stat label="Open cases" value={fmtInt(k.open_cases)} hint="open or escalated notes" tone="signal" />
      </div>

      <RiskTape daily={d.daily} isStep={isStep} />

      <div className="grid grid-cols-1 xl:grid-cols-3 gap-4 mt-4">
        <Panel title="Alerts against labelled illicit activity" sub={`Per ${isStep ? "time step" : "day"}. Includes the training period, where scores are in-sample.`} className="xl:col-span-2">
          <div className="h-[250px]">
            <ResponsiveContainer>
              <ComposedChart data={d.daily} margin={{ top: 8, right: 8, left: -12, bottom: 0 }}>
                <CartesianGrid vertical={false} />
                <XAxis dataKey="time_step" tickLine={false} axisLine={false} minTickGap={24} />
                <YAxis tickLine={false} axisLine={false} allowDecimals={false} />
                <Tooltip content={<ChartTooltip labelPrefix={isStep ? "Step" : "Day"} />} cursor={{ fill: "#ffffff08" }} />
                <Bar dataKey="illicit" name="Labelled illicit" fill="#ee4d6b" fillOpacity={0.35} radius={[2, 2, 0, 0]} />
                <Line dataKey="flagged" name="Model alerts" stroke="#3fd0e0" strokeWidth={2} dot={false} />
              </ComposedChart>
            </ResponsiveContainer>
          </div>
        </Panel>
        <Panel title="Risk score distribution" sub="All scored transactions, log scale">
          <div className="h-[250px]">
            <ResponsiveContainer>
              <BarChart data={hist} margin={{ top: 8, right: 4, left: -12, bottom: 0 }}>
                <CartesianGrid vertical={false} />
                <XAxis dataKey="name" tickLine={false} axisLine={false} tickFormatter={(v) => `${v}%`} interval={3} />
                <YAxis scale="log" domain={[0.8, "auto"]} tickLine={false} axisLine={false} allowDataOverflow
                  tickFormatter={(v) => (v >= 1000 ? `${v / 1000}k` : v)} />
                <Tooltip content={<ChartTooltip formatLabel={(_, p) => `Score ${p?.name}–${Number(p?.name) + 5}%`} only={["count"]} />} cursor={{ fill: "#ffffff08" }} />
                <Bar dataKey="logc" name="count" radius={[2, 2, 0, 0]}
                  shape={(props: unknown) => {
                    const p = props as { x: number; y: number; width: number; height: number; payload: { from: number } };
                    return <rect x={p.x} y={p.y} width={p.width} height={Math.max(0, p.height)} rx={2} fill={riskColor(p.payload.from + 0.025)} />;
                  }} />
              </BarChart>
            </ResponsiveContainer>
          </div>
        </Panel>
      </div>

      <div className="grid grid-cols-1 xl:grid-cols-3 gap-4 mt-4">
        {d.patterns.length > 0 && (
          <Panel title="Detection by planted pattern" sub="Share of each typology's transactions alerted, held-out test period only">
            <ul className="space-y-3 mt-1">
              {d.patterns.map((p) => (
                <li key={p.pattern_type}>
                  <div className="flex justify-between text-[13px]">
                    <Link className="hover:text-signal" to={`/transactions?pattern_type=${p.pattern_type}&split=test&sort=score`}>{PATTERN_LABEL[p.pattern_type] ?? p.pattern_type}</Link>
                    <span className="tabular-nums text-mist">{p.flagged}/{p.transactions} · <span className="text-paper">{fmtPct(p.detection_rate, 0)}</span></span>
                  </div>
                  <div className="h-1.5 bg-seam rounded-full mt-1.5 overflow-hidden">
                    <div className="h-full rounded-full bg-signal" style={{ width: `${(p.detection_rate ?? 0) * 100}%` }} />
                  </div>
                </li>
              ))}
            </ul>
          </Panel>
        )}
        <Panel title="Accounts with the most alerts" sub="Sent or received alerted transactions" bodyClass="pb-2" className={d.patterns.length ? "" : "xl:col-span-2"}>
          {d.top_accounts.length === 0 ? <Empty>Account rankings apply to the synthetic account graph.</Empty> : (
            <table className="table">
              <thead><tr><th>Account</th><th>Type</th><th className="text-right!">Alerts</th><th>Peak risk</th></tr></thead>
              <tbody>{d.top_accounts.map((a) => (
                <tr key={a.account_id}>
                  <td><AccountLink id={a.account_id} /></td>
                  <td className="text-mist capitalize">{a.account_type}</td>
                  <td className="text-right tabular-nums">{a.flagged_tx}</td>
                  <td><RiskBadge score={a.max_risk} threshold={thr} /></td>
                </tr>))}
              </tbody>
            </table>
          )}
        </Panel>
        <Panel title="Activity by type" sub="Count and alerts per transaction type">
          <div className="h-[230px]">
            <ResponsiveContainer>
              <BarChart data={d.by_type} layout="vertical" margin={{ top: 4, right: 12, left: 16, bottom: 0 }}>
                <CartesianGrid horizontal={false} />
                <XAxis type="number" tickLine={false} axisLine={false} tickFormatter={(v) => (v >= 1000 ? `${v / 1000}k` : v)} />
                <YAxis type="category" dataKey="tx_type" tickLine={false} axisLine={false} width={100}
                  tickFormatter={(v: string) => v.replace("_", " ")} />
                <Tooltip content={<ChartTooltip />} cursor={{ fill: "#ffffff08" }} />
                <Bar dataKey="count" name="Transactions" fill="#4c86f5" radius={[0, 2, 2, 0]} barSize={10} />
                <Bar dataKey="flagged" name="Alerts" fill="#f2774e" radius={[0, 2, 2, 0]} barSize={10} />
              </BarChart>
            </ResponsiveContainer>
          </div>
        </Panel>
      </div>

      <Panel title="Latest alerts" sub="Most recent transactions at or above the alert threshold" className="mt-4" bodyClass="overflow-x-auto"
        actions={<Link to="/transactions?flagged=true&sort=timestamp" className="btn-ghost">Open monitoring</Link>}>
        {d.recent_alerts.length === 0 ? <Empty>No alerts.</Empty> : (
          <table className="table">
            <thead><tr><th>Transaction</th><th>{isStep ? "Step" : "Time (UTC)"}</th><th>From</th><th>To</th><th className="text-right!">Amount</th><th>Risk</th><th>Status</th><th>Ground truth</th><th>Pattern</th></tr></thead>
            <tbody>{d.recent_alerts.map((t) => (
              <tr key={t.tx_id}>
                <td><Link to={`/explain?tx=${t.tx_id}`} className="id text-signal hover:underline">{t.tx_id}</Link></td>
                <td className="text-mist tabular-nums">{isStep ? t.time_step : fmtTime(t.timestamp)}</td>
                <td><AccountLink id={t.sender} /></td><td><AccountLink id={t.receiver} /></td>
                <td className="text-right tabular-nums">{fmtMoney(t.amount)}</td>
                <td><RiskBadge score={t.score} threshold={thr} /></td>
                <td><FlagChip flagged={t.flagged} /></td>
                <td><LabelChip label={t.label} /></td>
                <td><PatternChip type={t.pattern_type} /></td>
              </tr>))}
            </tbody>
          </table>
        )}
      </Panel>
    </>
  );
}
