import clsx from "clsx";
import { useState } from "react";
import {
  Bar, BarChart, CartesianGrid, Legend, Line, LineChart, ReferenceLine, ResponsiveContainer, Tooltip, XAxis, YAxis,
} from "recharts";
import type { Model } from "../api/client";
import { ChartTooltip } from "../components/charts";
import { Empty, ErrorState, Loading, PageHeader, Panel, Segmented } from "../components/ui";
import { ALGO_COLOR, fmtInt, fmtNum, fmtPct, PATTERN_LABEL } from "../lib/format";
import { useApi } from "../lib/hooks";
import { useWorkspace } from "../lib/workspace";

type Pt = { x: number; y: number };
interface MDetail extends Model {
  split: Record<string, [number, number]>; split_sizes: Record<string, { n: number; positives: number }>;
  test_curves: { pr: Pt[] | null; roc: Pt[] | null };
  per_time_step: { time_step: number; n: number; positives: number; flagged: number; precision: number | null; recall: number | null; f1: number | null }[];
  feature_importance: { feature: string; importance: number }[] | null;
  global_shap: { feature: string; description: string; mean_abs_shap: number }[];
}
interface Analytics { dataset: string; is_real: boolean; disclaimer: string | null; models: MDetail[] }
interface Patterns { models: { model_id: number; algorithm: string; by_pattern: Record<string, { n: number; detected: number; recall: number }> }[] }
interface Agreement { pairs: { a_label: string; b_label: string; spearman: number; top_k: number; top_k_overlap: number }[] }

const LABEL: Record<string, string> = { logistic_regression: "Logistic Regression", random_forest: "Random Forest", xgboost: "XGBoost" };

function Confusion({ m }: { m: MDetail }) {
  const c = m.test.confusion_matrix;
  const cell = (v: number, tone: string, label: string) => (
    <div className={clsx("rounded-md p-2.5 text-center", tone)}><div className="text-[17px] font-semibold tabular-nums">{fmtInt(v)}</div><div className="text-[11px] text-mist">{label}</div></div>
  );
  return (
    <div>
      <div className="flex items-center gap-2 text-[13px] font-medium mb-2"><span className="size-2 rounded-full" style={{ background: ALGO_COLOR[m.algorithm] }} />{m.label}</div>
      <div className="grid grid-cols-2 gap-1.5">
        {cell(c.tp, "bg-signal/12 border border-signal/30", "caught illicit")}{cell(c.fn, "bg-critical/10 border border-critical/30", "missed illicit")}
        {cell(c.fp, "bg-elevated/10 border border-elevated/30", "false alarms")}{cell(c.tn, "bg-abyss border border-seam", "correctly cleared")}
      </div>
    </div>
  );
}

export default function AnalyticsPage() {
  const { current } = useWorkspace();
  const a = useApi<Analytics>("/analytics/models", {}, { withModel: false });
  const pat = useApi<Patterns>(current?.kind === "synthetic" ? "/analytics/patterns" : null, {}, { withModel: false });
  const agr = useApi<Agreement>("/analytics/agreement", { top_k: 200 }, { withModel: false });
  const [curve, setCurve] = useState<"pr" | "roc">("pr");
  const [stepMetric, setStepMetric] = useState<"recall" | "precision" | "f1">("recall");
  const [imp, setImp] = useState<number | null>(null);

  if (a.isPending) return <Loading />;
  if (a.error) return <ErrorState error={a.error} />;
  const models = a.data!.models;
  if (!models.length) return <Empty>No trained models for this dataset.</Empty>;
  const m0 = models[0];
  const prevalence = m0.test.prevalence;
  const impModel = models.find((m) => m.id === imp) ?? models.find((m) => m.is_active) ?? m0;
  const steps = m0.per_time_step.map((s, i) => {
    const row: Record<string, number | null> = { time_step: s.time_step, positives: s.positives };
    for (const m of models) row[m.algorithm] = m.per_time_step[i]?.[stepMetric] ?? null;
    return row;
  });

  return (
    <>
      <PageHeader title="Model analytics"
        description={<>Every number here comes from scoring the held-out test period ({current?.kind === "synthetic" ? "days" : "time steps"} {m0.split.test[0]}–{m0.split.test[1]}) once, after the threshold was fixed on validation ({m0.split.val[0]}–{m0.split.val[1]}). Training used {m0.split.train[0]}–{m0.split.train[1]}.</>}>
        {!a.data!.is_real
          ? <p className="text-xs text-elevated max-w-sm">Synthetic data: these results only check the pipeline and are not real-world performance. Only Elliptic results are a benchmark.</p>
          : <span className="chip border-signal/50 text-signal bg-signal/10">Elliptic benchmark</span>}
      </PageHeader>

      <Panel title="Model comparison" sub={`Test period: ${fmtInt(m0.test.n)} labelled transactions, ${fmtInt(m0.test.positives)} illicit (prevalence ${fmtPct(prevalence, 2)}, which is the PR-AUC of random guessing)`} bodyClass="overflow-x-auto pb-2">
        <table className="table">
          <thead><tr><th>Model</th><th>Features</th><th>Class weighting</th><th className="text-right!">Threshold</th><th className="text-right!">Precision</th><th className="text-right!">Recall</th><th className="text-right!">F1</th><th className="text-right!">ROC-AUC</th><th className="text-right!">PR-AUC</th><th className="text-right!">Val PR-AUC</th><th className="text-right!">Fit time</th></tr></thead>
          <tbody>{models.map((m) => {
            const best = (k: "precision" | "recall" | "f1" | "roc_auc" | "pr_auc") => Math.max(...models.map((x) => (x.test[k] as number) ?? 0)) === m.test[k];
            const td = (k: "precision" | "recall" | "f1" | "roc_auc" | "pr_auc") => <td className={clsx("text-right tabular-nums", best(k) && "text-signal font-semibold")}>{fmtNum(m.test[k] as number)}</td>;
            return (
              <tr key={m.id}>
                <td><span className="inline-flex items-center gap-2"><span className="size-2 rounded-full" style={{ background: ALGO_COLOR[m.algorithm] }} />{m.label}{m.is_active && <span className="text-xs text-signal">active</span>}</span></td>
                <td className="tabular-nums text-mist">{m.feature_count}{m.version.startsWith("elliptic") ? ` (${m.version.replace("elliptic_", "")})` : ""}</td>
                <td className="text-mist">{m.class_weighting}</td>
                <td className="text-right tabular-nums text-mist">{fmtPct(m.decision_threshold)}</td>
                {td("precision")}{td("recall")}{td("f1")}{td("roc_auc")}{td("pr_auc")}
                <td className="text-right tabular-nums text-mist">{fmtNum(m.validation.pr_auc)}</td>
                <td className="text-right tabular-nums text-mist">{m.fit_seconds}s</td>
              </tr>);
          })}</tbody>
        </table>
      </Panel>

      <div className="grid grid-cols-1 xl:grid-cols-2 gap-4 mt-4">
        <Panel title={curve === "pr" ? "Precision–recall curve" : "ROC curve"} sub={curve === "pr" ? "More informative than ROC under heavy imbalance; dashed line is the random baseline" : "ROC can look optimistic when illicit cases are rare"}
          actions={<Segmented label="Curve" value={curve} onChange={setCurve} options={[{ value: "pr", label: "PR" }, { value: "roc", label: "ROC" }]} />}>
          <div className="h-[290px]">
            <ResponsiveContainer>
              <LineChart margin={{ top: 6, right: 10, left: -14, bottom: 6 }}>
                <CartesianGrid />
                <XAxis dataKey="x" type="number" domain={[0, 1]} tickLine={false} axisLine={false} ticks={[0, 0.25, 0.5, 0.75, 1]} tickFormatter={(v) => v.toFixed(2)}
                  label={{ value: curve === "pr" ? "Recall" : "False positive rate", position: "insideBottom", offset: -4, fill: "#5d7192", fontSize: 11 }} />
                <YAxis type="number" domain={[0, 1]} ticks={[0, 0.25, 0.5, 0.75, 1]} tickLine={false} axisLine={false} tickFormatter={(v) => v.toFixed(2)} />
                <Tooltip content={<ChartTooltip formatLabel={(l) => `${curve === "pr" ? "Recall" : "FPR"} ${Number(l).toFixed(3)}`} valueFormat={(v) => v.toFixed(3)} />} />
                <Legend verticalAlign="top" height={28} wrapperStyle={{ fontSize: 12 }} />
                {curve === "pr" ? <ReferenceLine y={prevalence} stroke="#5d7192" strokeDasharray="4 4" />
                  : <ReferenceLine segment={[{ x: 0, y: 0 }, { x: 1, y: 1 }]} stroke="#5d7192" strokeDasharray="4 4" />}
                {models.map((m) => <Line key={m.id} data={m.test_curves[curve] ?? []} dataKey="y" name={LABEL[m.algorithm] ?? m.algorithm}
                  stroke={ALGO_COLOR[m.algorithm]} dot={false} strokeWidth={2} isAnimationActive={false} />)}
              </LineChart>
            </ResponsiveContainer>
          </div>
        </Panel>

        <Panel title="Performance over time" sub={`Per ${current?.kind === "synthetic" ? "day" : "time step"} of the test period at each model's threshold. Gaps are periods with no illicit transactions. A single average hides drift.`}
          actions={<Segmented label="Metric" value={stepMetric} onChange={setStepMetric} options={[{ value: "recall", label: "Recall" }, { value: "precision", label: "Precision" }, { value: "f1", label: "F1" }]} />}>
          <div className="h-[290px]">
            <ResponsiveContainer>
              <LineChart data={steps} margin={{ top: 6, right: 10, left: -14, bottom: 0 }}>
                <CartesianGrid vertical={false} />
                <XAxis dataKey="time_step" tickLine={false} axisLine={false} />
                <YAxis domain={[0, 1]} tickLine={false} axisLine={false} tickFormatter={(v) => `${v * 100}%`} />
                <Tooltip content={<ChartTooltip labelPrefix={current?.kind === "synthetic" ? "Day" : "Step"} valueFormat={(v) => (v == null ? "—" : fmtPct(v))} />} />
                <Legend verticalAlign="top" height={28} wrapperStyle={{ fontSize: 12 }} />
                {models.map((m) => <Line key={m.id} dataKey={m.algorithm} name={LABEL[m.algorithm] ?? m.algorithm} stroke={ALGO_COLOR[m.algorithm]} dot={{ r: 2 }} strokeWidth={1.8} connectNulls isAnimationActive={false} />)}
              </LineChart>
            </ResponsiveContainer>
          </div>
        </Panel>
      </div>

      <Panel title="Confusion matrices" sub="Test period, at each model's validation-chosen threshold" className="mt-4">
        <div className="grid grid-cols-1 md:grid-cols-3 gap-5">{models.map((m) => <Confusion key={m.id} m={m} />)}</div>
      </Panel>

      <div className="grid grid-cols-1 xl:grid-cols-2 gap-4 mt-4">
        <Panel title="Feature importance" sub="Mean |SHAP| on test transactions next to the model's own impurity-based importance"
          actions={<select aria-label="Model" className="input" value={impModel.id} onChange={(e) => setImp(Number(e.target.value))}>
            {models.map((m) => <option key={m.id} value={m.id}>{m.label}</option>)}</select>}>
          {(() => {
            const builtin = new Map((impModel.feature_importance ?? []).map((f) => [f.feature, f.importance]));
            const maxS = Math.max(...impModel.global_shap.map((f) => f.mean_abs_shap), 1e-9);
            const maxB = Math.max(...builtin.values(), 1e-9);
            return impModel.global_shap.length === 0 ? <Empty>No SHAP summary stored.</Empty> : (
              <ul className="space-y-2">
                {impModel.global_shap.slice(0, 12).map((f) => (
                  <li key={f.feature} className="grid grid-cols-[minmax(140px,1fr)_1.2fr] gap-3 items-center text-[12.5px]">
                    <span className="text-mist truncate" title={f.description}>{f.description}</span>
                    <span className="space-y-1">
                      <span className="block h-2 rounded-sm bg-signal" style={{ width: `${(f.mean_abs_shap / maxS) * 100}%` }} title={`Mean |SHAP| ${f.mean_abs_shap.toFixed(4)}`} />
                      {builtin.has(f.feature) && <span className="block h-1 rounded-sm bg-cobalt/70" style={{ width: `${(builtin.get(f.feature)! / maxB) * 100}%` }} title={`Built-in ${builtin.get(f.feature)!.toFixed(4)}`} />}
                    </span>
                  </li>))}
              </ul>
            );
          })()}
          <div className="flex gap-4 mt-3 text-[11px] text-mist"><span className="flex items-center gap-1.5"><span className="h-2 w-4 rounded-sm bg-signal" />Mean |SHAP|</span>
            {impModel.feature_importance && <span className="flex items-center gap-1.5"><span className="h-1 w-4 rounded-sm bg-cobalt/70" />Built-in importance</span>}</div>
        </Panel>

        <div className="space-y-4">
          {pat.data && (
            <Panel title="Recall by planted pattern" sub="Test period; share of each typology's illicit transactions alerted">
              <div className="h-[220px]">
                <ResponsiveContainer>
                  <BarChart data={Object.keys(pat.data.models[0]?.by_pattern ?? {}).map((p) => ({
                    pattern: PATTERN_LABEL[p] ?? p, n: pat.data!.models[0].by_pattern[p].n,
                    ...Object.fromEntries(pat.data!.models.map((m) => [m.algorithm, m.by_pattern[p]?.recall ?? 0])) }))}
                    margin={{ top: 6, right: 8, left: -14, bottom: 0 }}>
                    <CartesianGrid vertical={false} />
                    <XAxis dataKey="pattern" tickLine={false} axisLine={false} tick={{ fontSize: 10.5 }} />
                    <YAxis domain={[0, 1]} tickLine={false} axisLine={false} tickFormatter={(v) => `${v * 100}%`} />
                    <Tooltip content={<ChartTooltip valueFormat={(v) => fmtPct(v)} />} cursor={{ fill: "#ffffff08" }} />
                    {pat.data.models.map((m) => <Bar key={m.model_id} dataKey={m.algorithm} name={LABEL[m.algorithm]} fill={ALGO_COLOR[m.algorithm]} radius={[2, 2, 0, 0]} />)}
                  </BarChart>
                </ResponsiveContainer>
              </div>
            </Panel>
          )}
          {agr.data && agr.data.pairs.length > 0 && (
            <Panel title="Do the models agree?" sub="Test period. Spearman correlation of scores, and overlap of each pair's 200 highest-risk transactions">
              <table className="table">
                <thead><tr><th>Pair</th><th className="text-right!">Rank correlation</th><th className="text-right!">Top-200 overlap</th></tr></thead>
                <tbody>{agr.data.pairs.map((p) => (
                  <tr key={p.a_label + p.b_label}><td>{LABEL[p.a_label]} · {LABEL[p.b_label]}</td>
                    <td className="text-right tabular-nums">{p.spearman.toFixed(3)}</td><td className="text-right tabular-nums">{fmtPct(p.top_k_overlap, 0)}</td></tr>))}
                </tbody>
              </table>
            </Panel>
          )}
        </div>
      </div>

      <Panel title="Data splits" className="mt-4" bodyClass="overflow-x-auto pb-2">
        <table className="table">
          <thead><tr><th>Split</th><th>Range</th><th className="text-right!">Labelled transactions</th><th className="text-right!">Illicit</th><th className="text-right!">Prevalence</th><th>Used for</th></tr></thead>
          <tbody>{(["train", "val", "test"] as const).map((k) => (
            <tr key={k}><td className="capitalize">{k === "val" ? "Validation" : k === "train" ? "Training" : "Test"}</td>
              <td className="tabular-nums text-mist">{m0.split[k][0]}–{m0.split[k][1]}</td>
              <td className="text-right tabular-nums">{fmtInt(m0.split_sizes[k].n)}</td><td className="text-right tabular-nums">{fmtInt(m0.split_sizes[k].positives)}</td>
              <td className="text-right tabular-nums">{fmtPct(m0.split_sizes[k].positives / m0.split_sizes[k].n, 2)}</td>
              <td className="text-mist">{k === "train" ? "fitting, class weights" : k === "val" ? "choosing the threshold and the active model" : "reported once"}</td></tr>))}
          </tbody>
        </table>
      </Panel>
    </>
  );
}
