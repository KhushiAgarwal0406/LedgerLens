import { useQueries } from "@tanstack/react-query";
import clsx from "clsx";
import { useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { api, type Explanation, type Model, type Page, type Tx } from "../api/client";
import { ShapWaterfall } from "../components/ShapWaterfall";
import { AccountLink, Empty, ErrorState, FlagChip, LabelChip, Loading, PageHeader, Panel, PatternChip, RiskBadge, Segmented } from "../components/ui";
import { ALGO_COLOR, fmtMoney, fmtPct, fmtTime } from "../lib/format";
import { useApi } from "../lib/hooks";
import { useWorkspace } from "../lib/workspace";

interface Global { model: Model; sample: { n: number; split: string } | null;
  features: { feature: string; description: string; mean_abs_shap: number; mean_shap: number }[];
  builtin_importance: { feature: string; importance: number }[] | null }

type Pick = "alerts" | "missed" | "false_alarms";

export default function Explain() {
  const { current, model, models, dataset } = useWorkspace();
  const [sp, setSp] = useSearchParams();
  const tx = sp.get("tx") ?? "";
  const [input, setInput] = useState(tx);
  const [pick, setPick] = useState<Pick>("alerts");
  const isStep = current?.kind !== "synthetic";

  const pickParams = pick === "alerts" ? { flagged: true, label: 1 } : pick === "missed" ? { flagged: false, label: 1 } : { flagged: true, label: 0 };
  const candidates = useApi<Page<Tx>>("/transactions", { ...pickParams, split: "test", sort: "score", order: pick === "missed" ? "asc" : "desc", page_size: 8 });
  const exp = useApi<Explanation>(tx ? `/explanations/${encodeURIComponent(tx)}` : null);
  const detail = useApi<{ transaction: Tx }>(tx ? `/transactions/${encodeURIComponent(tx)}` : null);
  const glob = useApi<Global>("/explanations/global");
  const others = useQueries({
    queries: models.filter((m) => m.id !== model?.id).map((m) => ({
      queryKey: ["/explanations", tx, m.id],
      queryFn: () => api<Explanation>(`/explanations/${encodeURIComponent(tx)}`, { dataset, model_id: m.id }),
      enabled: !!tx,
    })),
  });

  const t = detail.data?.transaction;
  const choose = (id: string) => { setInput(id); setSp({ tx: id }); };

  return (
    <>
      <PageHeader title="Explainable AI"
        description="Why did the model give this score? Exact SHAP values split each score into per-feature contributions (TreeExplainer for the tree models, LinearExplainer for logistic regression). The written explanation is generated only from those values." />

      <div className="grid grid-cols-1 xl:grid-cols-[320px_1fr] gap-4">
        <div className="space-y-4">
          <Panel title="Choose a transaction">
            <form className="flex gap-2" onSubmit={(e) => { e.preventDefault(); if (input.trim()) choose(input.trim()); }}>
              <label htmlFor="tx" className="sr-only">Transaction id</label>
              <input id="tx" className="input flex-1 id" placeholder="Transaction id" value={input} onChange={(e) => setInput(e.target.value)} />
              <button className="btn-primary">Explain</button>
            </form>
            <div className="mt-4">
              <Segmented label="Examples" value={pick} onChange={setPick}
                options={[{ value: "alerts", label: "Caught" }, { value: "missed", label: "Missed" }, { value: "false_alarms", label: "False alarms" }]} />
              <p className="text-xs text-mist mt-2">
                {pick === "alerts" ? "Illicit and alerted (true positives)" : pick === "missed" ? "Illicit but below threshold (false negatives), lowest scores first" : "Licit but alerted (false positives)"}, test period.
              </p>
              {candidates.isPending ? <Loading /> : (
                <ul className="mt-2 divide-y divide-seam/70">
                  {candidates.data?.items.map((c) => (
                    <li key={c.tx_id}>
                      <button onClick={() => choose(c.tx_id)} className={clsx("w-full flex items-center justify-between py-2 text-left hover:text-signal", c.tx_id === tx && "text-signal")}>
                        <span><span className="id">{c.tx_id}</span>{c.pattern_type && <span className="text-[11px] text-dim ml-2">{c.pattern_type.replace("_", " ")}</span>}</span>
                        <RiskBadge score={c.score} threshold={model?.decision_threshold} />
                      </button>
                    </li>))}
                  {candidates.data?.items.length === 0 && <li className="text-xs text-dim py-2">None in the test period.</li>}
                </ul>
              )}
            </div>
          </Panel>

          <Panel title="What drives the model overall" sub={glob.data?.sample ? `Mean |SHAP| over ${glob.data.sample.n} test transactions` : undefined}>
            {glob.isPending ? <Loading /> : glob.error ? <ErrorState error={glob.error} compact /> : (() => {
              const f = glob.data!.features.slice(0, 12);
              const max = Math.max(...f.map((x) => x.mean_abs_shap), 1e-9);
              return (
                <ul className="space-y-2">
                  {f.map((x) => (
                    <li key={x.feature} className="text-[12px]">
                      <div className="flex justify-between gap-2"><span className="text-mist truncate" title={x.description}>{x.description}</span>
                        <span className="tabular-nums text-dim shrink-0">{x.mean_abs_shap.toFixed(3)}</span></div>
                      <div className="h-1.5 rounded-full bg-seam mt-1"><div className="h-full rounded-full bg-signal" style={{ width: `${(x.mean_abs_shap / max) * 100}%` }} /></div>
                    </li>))}
                </ul>
              );
            })()}
          </Panel>
        </div>

        <div className="space-y-4 min-w-0">
          {!tx ? <Panel><Empty>Pick an example on the left or enter a transaction id to see its explanation.</Empty></Panel>
            : exp.isPending ? <Panel><Loading label="Computing SHAP values" /></Panel> : exp.error ? <ErrorState error={exp.error} /> : exp.data && (
              <>
                <Panel title={<span>Transaction <span className="id text-signal">{tx}</span></span>}
                  sub={`${exp.data.model.label} · ${exp.data.method} · ${exp.data.output_space === "log_odds" ? "log-odds" : "probability"} space`}
                  actions={<Link className="btn-ghost" to={`/transactions?q=${tx}`}>Open in monitoring</Link>}>
                  <div className="flex flex-wrap items-center gap-x-6 gap-y-2 text-[13px] mb-4">
                    <div><span className="text-mist mr-2">Risk</span><RiskBadge score={exp.data.score} threshold={exp.data.model.decision_threshold} /></div>
                    <div><span className="text-mist mr-2">Decision</span><FlagChip flagged={exp.data.flagged} /></div>
                    <div><span className="text-mist mr-2">Ground truth</span><LabelChip label={exp.data.label} /></div>
                    {t && !isStep && <><div><span className="text-mist mr-2">Amount</span><span className="tabular-nums">{fmtMoney(t.amount)}</span></div>
                      <div className="flex items-center gap-1"><AccountLink id={t.sender} /><span className="text-dim">→</span><AccountLink id={t.receiver} /></div>
                      <div className="text-mist">{fmtTime(t.timestamp)} UTC</div>{t.pattern_type && <PatternChip type={t.pattern_type} />}</>}
                  </div>
                  {exp.data.in_sample && <p className="text-xs text-elevated mb-3">This transaction is from the training period; the model has seen it, so the score is in-sample.</p>}
                  <p className="text-[14px] leading-relaxed text-paper max-w-3xl rounded-lg border-l-2 border-signal bg-signal/5 px-4 py-3">{exp.data.summary}</p>
                  <div className="mt-5 overflow-x-auto"><ShapWaterfall base={exp.data.base_value} contributions={exp.data.contributions} space={exp.data.output_space} top={12} /></div>
                </Panel>

                {others.length > 0 && (
                  <Panel title="Do the other models agree?" sub="Top five contributions per model for the same transaction">
                    <div className="grid grid-cols-1 md:grid-cols-3 gap-3">
                      {[exp, ...others].map((q, i) => q.data && (
                        <div key={i} className="rounded-lg border border-seam p-3">
                          <div className="flex items-center justify-between">
                            <span className="flex items-center gap-2 text-[13px] font-medium"><span className="size-2 rounded-full" style={{ background: ALGO_COLOR[q.data.model.algorithm] }} />{q.data.model.label}</span>
                            <span className="tabular-nums text-[13px]">{fmtPct(q.data.score)}</span>
                          </div>
                          <ul className="mt-2 space-y-1 text-[12px]">
                            {q.data.contributions.slice(0, 5).map((c) => (
                              <li key={c.feature} className="flex justify-between gap-2">
                                <span className="text-mist truncate" title={c.description}>{c.description}</span>
                                <span className={clsx("tabular-nums shrink-0", c.shap >= 0 ? "text-critical" : "text-low")}>{c.shap >= 0 ? "▲" : "▼"}</span>
                              </li>))}
                          </ul>
                        </div>))}
                    </div>
                  </Panel>
                )}
              </>
            )}
        </div>
      </div>
    </>
  );
}
