import { useMutation, useQueryClient } from "@tanstack/react-query";
import clsx from "clsx";
import { CheckCircle2 } from "lucide-react";
import { useEffect, useMemo, useState } from "react";
import { CartesianGrid, Line, LineChart, ReferenceLine, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { api, type Contribution, type Model, type Tx } from "../api/client";
import { ChartTooltip } from "../components/charts";
import { ShapWaterfall } from "../components/ShapWaterfall";
import { TxDrawer } from "../components/TxDrawer";
import {
  Empty, ErrorState, LabelChip, Loading, PageHeader, Panel, PatternChip, RiskBadge, SyntheticNote,
} from "../components/ui";
import { ALGO_COLOR, fmtInt, fmtMoney, fmtNum, fmtPct, fmtTime } from "../lib/format";
import { useApi } from "../lib/hooks";
import { useWorkspace } from "../lib/workspace";

interface ScoreResult {
  scores: { model_id: number; algorithm: string; label: string; score: number; threshold: number; flagged: boolean; is_active: boolean }[];
  explained_model_id: number;
  explanation: { method: string; output_space: "log_odds" | "probability"; base_value: number; contributions: Contribution[]; summary: string };
  warnings: string[];
}
interface Threshold { threshold: number; chosen_threshold: number; n: number; positives: number; alerts: number; precision: number | null;
  recall: number | null; f1: number; confusion_matrix: { tp: number; fp: number; fn: number; tn: number };
  sweep: { threshold: number; precision: number | null; recall: number | null; alerts: number }[] }

function ModelCard({ m, onActivate, busy }: { m: Model; onActivate: () => void; busy: boolean }) {
  return (
    <div className={clsx("panel p-4 relative", m.is_active && "border-signal/60")}>
      <div className="flex items-start justify-between gap-2">
        <div>
          <div className="flex items-center gap-2"><span className="size-2.5 rounded-full" style={{ background: ALGO_COLOR[m.algorithm] }} />
            <span className="font-semibold">{m.label}</span></div>
          <div className="text-xs text-mist mt-0.5">{m.feature_count} features · {m.class_weighting} · fit {m.fit_seconds}s</div>
        </div>
        {m.is_active ? <span className="chip border-signal/50 text-signal bg-signal/10"><CheckCircle2 className="size-3" /> Active</span>
          : <button className="btn-ghost h-7" disabled={busy} onClick={onActivate}>Make active</button>}
      </div>
      <dl className="grid grid-cols-4 gap-2 mt-4 text-center">
        {(["precision", "recall", "f1", "pr_auc"] as const).map((k) => (
          <div key={k}><dt className="text-[11px] text-mist">{k === "pr_auc" ? "PR-AUC" : k === "f1" ? "F1" : k[0].toUpperCase() + k.slice(1)}</dt>
            <dd className="text-[17px] font-semibold tabular-nums">{fmtNum(m.test[k] as number)}</dd></div>
        ))}
      </dl>
      <div className="text-[11px] text-dim mt-3 text-center">Held-out test period · threshold {fmtPct(m.decision_threshold)} chosen on validation · prevalence {fmtPct(m.test.prevalence, 2)}</div>
    </div>
  );
}

export default function Detection() {
  const { models, dataset, current, model } = useWorkspace();
  const qc = useQueryClient();
  const isSynthetic = current?.kind === "synthetic";
  const [drawer, setDrawer] = useState<string | null>(null);

  const activate = useMutation({
    mutationFn: (id: number) => api<Model>(`/models/${id}/activate`, { dataset }, { method: "POST" }),
    onSuccess: () => qc.invalidateQueries(),
  });

  // --- threshold explorer (validation split) ---
  const [thr, setThr] = useState<number | null>(null);
  useEffect(() => { setThr(model ? Number(model.decision_threshold.toFixed(3)) : null); }, [model]);
  const th = useApi<Threshold>(thr != null ? "/analytics/threshold" : null, { value: thr ?? 0.5, split: "val" }, { keepPrevious: true });

  // --- alerts ---
  const alerts = useApi<{ items: (Tx & { case_status: string | null })[] }>("/fraud/alerts", { split: "test", limit: 25 });

  // --- scoring sandbox ---
  const top = useApi<{ items: { account_id: string }[] }>(isSynthetic ? "/accounts" : null, { sort: "flagged", page_size: 4 }, { withModel: false });
  const merchants = useApi<{ items: { account_id: string }[] }>(isSynthetic ? "/accounts" : null, { account_type: "merchant", sort: "degree", page_size: 1 }, { withModel: false });
  const people = useApi<{ items: { account_id: string }[] }>(isSynthetic ? "/accounts" : null, { account_type: "personal", sort: "degree", page_size: 1 }, { withModel: false });
  const presets = useMemo(() => {
    const t = top.data?.items, m = merchants.data?.items[0], p = people.data?.items[0];
    if (!t || t.length < 2 || !m || !p) return [];
    return [
      { name: "Structured transfer at night", sender: t[0].account_id, receiver: t[1].account_id, amount: 9850, timestamp: "2025-03-20T02:40", tx_type: "transfer" },
      { name: "Large transfer between alerted accounts", sender: t[2]?.account_id ?? t[0].account_id, receiver: t[3]?.account_id ?? t[1].account_id, amount: 48000, timestamp: "2025-03-21T11:05", tx_type: "transfer" },
      { name: "Ordinary card purchase", sender: p.account_id, receiver: m.account_id, amount: 54.2, timestamp: "2025-03-21T13:15", tx_type: "merchant_payment" },
    ];
  }, [top.data, merchants.data, people.data]);
  const [form, setForm] = useState({ sender: "", receiver: "", amount: "", timestamp: "2025-03-20T10:00", tx_type: "transfer" });
  const [explainId, setExplainId] = useState<number | undefined>();
  const score = useMutation({
    mutationFn: (body: object) => api<ScoreResult>("/fraud/score", { dataset }, { method: "POST", body: JSON.stringify(body) }),
  });
  const submit = (f = form, eid = explainId) => score.mutate({ ...f, amount: Number(f.amount), timestamp: `${f.timestamp}:00Z`, explain_model_id: eid });

  return (
    <>
      <PageHeader title="Fraud detection engine"
        description="Three models trained on a chronological split with class weighting. The active model drives the risk scores shown everywhere else. Score a new transaction, tune the alert threshold on validation data, and work the alert queue.">
        {!current?.is_real && <SyntheticNote />}
      </PageHeader>

      {models.length === 0 ? <Empty>No trained models for this dataset.</Empty> : (
        <div className="grid grid-cols-1 lg:grid-cols-3 gap-3 mb-4">
          {models.map((m) => <ModelCard key={m.id} m={m} busy={activate.isPending} onActivate={() => activate.mutate(m.id)} />)}
        </div>
      )}
      {activate.error && <ErrorState error={activate.error} />}

      <div className="grid grid-cols-1 xl:grid-cols-[400px_1fr] gap-4">
        <Panel title="Score a new transaction" sub={isSynthetic ? "Features are computed from each account's stored history before the chosen time, with the same code used in training. Nothing is saved." : undefined}>
          {!isSynthetic ? <Empty>Ad-hoc scoring needs account history, which only the synthetic dataset has. Elliptic features are pre-computed and anonymised.</Empty> : (
            <form className="space-y-3" onSubmit={(e) => { e.preventDefault(); submit(); }}>
              {presets.length > 0 && <div className="flex flex-wrap gap-1.5">
                {presets.map((p) => <button type="button" key={p.name} className="chip border-seam-2 hover:border-signal hover:text-signal"
                  onClick={() => { const f = { ...p, amount: String(p.amount) }; setForm(f); submit(f); }}>{p.name}</button>)}
              </div>}
              <div className="grid grid-cols-2 gap-3">
                <div><label className="label" htmlFor="s-from">Sender account</label><input id="s-from" required className="input w-full id" value={form.sender} onChange={(e) => setForm({ ...form, sender: e.target.value })} /></div>
                <div><label className="label" htmlFor="s-to">Receiver account</label><input id="s-to" required className="input w-full id" value={form.receiver} onChange={(e) => setForm({ ...form, receiver: e.target.value })} /></div>
                <div><label className="label" htmlFor="s-amt">Amount</label><input id="s-amt" required type="number" min="0.01" step="0.01" className="input w-full" value={form.amount} onChange={(e) => setForm({ ...form, amount: e.target.value })} /></div>
                <div><label className="label" htmlFor="s-type">Type</label>
                  <select id="s-type" className="input w-full" value={form.tx_type} onChange={(e) => setForm({ ...form, tx_type: e.target.value })}>
                    <option value="transfer">Transfer</option><option value="merchant_payment">Merchant payment</option><option value="payment">Business payment</option><option value="salary">Salary</option>
                  </select></div>
                <div className="col-span-2"><label className="label" htmlFor="s-ts">Time (UTC)</label><input id="s-ts" required type="datetime-local" className="input w-full" value={form.timestamp} onChange={(e) => setForm({ ...form, timestamp: e.target.value })} /></div>
              </div>
              <button className="btn-primary w-full justify-center" disabled={score.isPending}>{score.isPending ? "Scoring…" : "Score transaction"}</button>
              {score.error && <ErrorState error={score.error} compact />}
            </form>
          )}
        </Panel>

        <Panel title="Result" sub={score.data ? "Every model scores the same features; the explanation is for the selected model" : undefined}>
          {!score.data ? <Empty>Fill in the form or pick a scenario. Results from all three models appear here with a SHAP explanation.</Empty> : (
            <div className="space-y-5">
              {score.data.warnings.map((w) => <p key={w} className="text-xs text-elevated">{w}</p>)}
              <div className="grid grid-cols-1 sm:grid-cols-3 gap-3">
                {score.data.scores.map((s) => (
                  <button key={s.model_id} onClick={() => { setExplainId(s.model_id); submit(form, s.model_id); }}
                    className={clsx("rounded-lg border p-3 text-left", s.model_id === score.data!.explained_model_id ? "border-signal/70 bg-signal/5" : "border-seam hover:border-seam-2")}>
                    <div className="text-xs text-mist">{s.label}{s.is_active ? " · active" : ""}</div>
                    <div className="flex items-baseline justify-between mt-1"><span className="text-[22px] font-semibold tabular-nums">{fmtPct(s.score)}</span>
                      <span className={clsx("chip", s.flagged ? "border-high/40 text-high bg-high/10" : "border-seam-2 text-dim")}>{s.flagged ? "Alert" : "Clear"}</span></div>
                    <div className="text-[11px] text-dim">threshold {fmtPct(s.threshold)}</div>
                  </button>))}
              </div>
              <p className="text-[13px] leading-relaxed text-paper/90 max-w-3xl">{score.data.explanation.summary}</p>
              <ShapWaterfall base={score.data.explanation.base_value} contributions={score.data.explanation.contributions} space={score.data.explanation.output_space} top={9} />
            </div>
          )}
        </Panel>
      </div>

      <div className="grid grid-cols-1 xl:grid-cols-[1fr_1fr] gap-4 mt-4">
        <Panel title="Alert threshold" sub={`Recomputed from stored validation predictions of ${model?.label ?? "the model"}. The deployed threshold is the validation max-F1 point.`}>
          {thr == null ? <Empty>No model.</Empty> : th.error ? <ErrorState error={th.error} compact /> : !th.data ? <Loading /> : (
            <div>
              <label className="label" htmlFor="thr">Threshold {fmtPct(thr)}</label>
              <input id="thr" type="range" min={0.01} max={0.99} step={0.005} value={thr} onChange={(e) => setThr(Number(e.target.value))} className="w-full accent-[#3fd0e0]" />
              <div className="grid grid-cols-4 gap-3 my-3 text-center">
                {[["Precision", fmtPct(th.data.precision)], ["Recall", fmtPct(th.data.recall)], ["Alerts", fmtInt(th.data.alerts)], ["Missed illicit", fmtInt(th.data.confusion_matrix.fn)]].map(([k, v]) => (
                  <div key={k}><div className="text-[11px] text-mist">{k}</div><div className="text-[18px] font-semibold tabular-nums">{v}</div></div>))}
              </div>
              <div className="h-[190px]">
                <ResponsiveContainer>
                  <LineChart data={th.data.sweep} margin={{ top: 6, right: 8, left: -18, bottom: 0 }}>
                    <CartesianGrid vertical={false} />
                    <XAxis dataKey="threshold" type="number" domain={[0, 1]} tickFormatter={(v) => `${v * 100}%`} tickLine={false} axisLine={false} />
                    <YAxis domain={[0, 1]} tickFormatter={(v) => `${v * 100}%`} tickLine={false} axisLine={false} />
                    <Tooltip content={<ChartTooltip formatLabel={(l) => `Threshold ${(l * 100).toFixed(0)}%`} valueFormat={(v) => fmtPct(v)} only={["Precision", "Recall"]} />} />
                    <ReferenceLine x={thr} stroke="#3fd0e0" strokeDasharray="3 3" />
                    <ReferenceLine x={th.data.chosen_threshold} stroke="#8fa3bf" strokeDasharray="1 3" />
                    <Line dataKey="precision" name="Precision" stroke="#4c86f5" dot={false} strokeWidth={2} connectNulls />
                    <Line dataKey="recall" name="Recall" stroke="#f0b54a" dot={false} strokeWidth={2} connectNulls />
                  </LineChart>
                </ResponsiveContainer>
              </div>
              <p className="text-xs text-dim mt-1">{fmtInt(th.data.n)} labelled validation transactions, {fmtInt(th.data.positives)} illicit. The test period is never used to pick the threshold.</p>
            </div>
          )}
        </Panel>

        <Panel title="Alert queue" sub="Held-out test period, highest risk first" bodyClass="overflow-x-auto max-h-[440px] overflow-y-auto">
          {alerts.isPending ? <Loading /> : alerts.error ? <div className="px-4"><ErrorState error={alerts.error} compact /></div> : (
            <table className="table">
              <thead><tr><th>Transaction</th>{isSynthetic && <th className="text-right!">Amount</th>}<th>Risk</th><th>Truth</th>{isSynthetic && <th>Pattern</th>}<th>Case</th></tr></thead>
              <tbody>{alerts.data?.items.map((t) => (
                <tr key={t.tx_id} className="clickable" onClick={() => setDrawer(t.tx_id)}>
                  <td><span className="id">{t.tx_id}</span><div className="text-[11px] text-dim">{isSynthetic ? fmtTime(t.timestamp) : `step ${t.time_step}`}</div></td>
                  {isSynthetic && <td className="text-right tabular-nums">{fmtMoney(t.amount)}</td>}
                  <td><RiskBadge score={t.score} threshold={model?.decision_threshold} /></td>
                  <td><LabelChip label={t.label} /></td>
                  {isSynthetic && <td><PatternChip type={t.pattern_type} /></td>}
                  <td className="text-xs capitalize text-mist">{t.case_status ?? "new"}</td>
                </tr>))}
              </tbody>
            </table>
          )}
        </Panel>
      </div>
      <TxDrawer txId={drawer} onClose={() => setDrawer(null)} />
    </>
  );
}
