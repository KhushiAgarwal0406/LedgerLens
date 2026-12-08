import { ArrowDown, ArrowUp, RotateCcw } from "lucide-react";
import { useState } from "react";
import { useSearchParams } from "react-router-dom";
import type { Page, Tx } from "../api/client";
import { TxDrawer } from "../components/TxDrawer";
import {
  AccountLink, Empty, ErrorState, FlagChip, LabelChip, Loading, PageHeader, Pager, Panel, PatternChip, RiskBadge,
} from "../components/ui";
import { fmtMoney, fmtTime, PATTERN_LABEL } from "../lib/format";
import { useApi } from "../lib/hooks";
import { useWorkspace } from "../lib/workspace";

const FILTER_KEYS = ["q", "account", "flagged", "label", "tx_type", "pattern_type", "split", "min_score", "step_from",
  "step_to", "amount_min", "amount_max"] as const;

interface Facets { tx_types: string[]; pattern_types: string[]; time_steps: [number, number] }

export default function Transactions() {
  const { current, model } = useWorkspace();
  const [sp, setSp] = useSearchParams();
  const [open, setOpen] = useState<string | null>(null);
  const isStep = current?.kind !== "synthetic";
  const get = (k: string) => sp.get(k) ?? "";
  const set = (patch: Record<string, string>) => {
    const next = new URLSearchParams(sp);
    for (const [k, v] of Object.entries(patch)) v ? next.set(k, v) : next.delete(k);
    if (!("page" in patch)) next.delete("page");
    setSp(next, { replace: true });
  };
  const page = Number(sp.get("page") ?? 1);
  const sort = get("sort") || "timestamp";
  const order = get("order") || "desc";
  const params: Record<string, string | number> = { page, page_size: 50, sort, order };
  for (const k of FILTER_KEYS) if (get(k)) params[k] = get(k);
  const q = useApi<Page<Tx>>("/transactions", params, { keepPrevious: true });
  const facets = useApi<Facets>("/transactions/facets", {}, { withModel: false });
  const [search, setSearch] = useState(get("q"));

  const SortTh = ({ k, children, right }: { k: string; children: string; right?: boolean }) => (
    <th className={right ? "text-right!" : ""} aria-sort={sort === k ? (order === "asc" ? "ascending" : "descending") : "none"}>
      <button className="inline-flex items-center gap-1 hover:text-paper" onClick={() => set({ sort: k, order: sort === k && order === "desc" ? "asc" : "desc" })}>
        {children}{sort === k && (order === "asc" ? <ArrowUp className="size-3" /> : <ArrowDown className="size-3" />)}
      </button>
    </th>
  );
  const active = FILTER_KEYS.filter((k) => get(k)).length;

  return (
    <>
      <PageHeader title="Transaction monitoring"
        description="Search, filter and sort every transaction with its risk score and ground-truth label. Select a row to see all model scores, the model inputs and case notes." />

      <Panel className="mb-4" bodyClass="px-4 py-3">
        <form className="flex flex-wrap items-end gap-3" onSubmit={(e) => { e.preventDefault(); set({ q: search }); }}>
          <div>
            <label className="label" htmlFor="f-q">Search</label>
            <input id="f-q" className="input w-56" placeholder={isStep ? "Transaction id" : "Transaction or account id"} value={search} onChange={(e) => setSearch(e.target.value)} />
          </div>
          <div>
            <label className="label" htmlFor="f-flag">Model decision</label>
            <select id="f-flag" className="input" value={get("flagged")} onChange={(e) => set({ flagged: e.target.value })}>
              <option value="">Any</option><option value="true">Alert</option><option value="false">Clear</option>
            </select>
          </div>
          <div>
            <label className="label" htmlFor="f-label">Ground truth</label>
            <select id="f-label" className="input" value={get("label")} onChange={(e) => set({ label: e.target.value })}>
              <option value="">Any</option><option value="1">Illicit</option><option value="0">Licit</option>
              {isStep && <option value="-1">Unknown</option>}
            </select>
          </div>
          {!isStep && <div>
            <label className="label" htmlFor="f-type">Type</label>
            <select id="f-type" className="input" value={get("tx_type")} onChange={(e) => set({ tx_type: e.target.value })}>
              <option value="">Any</option>{facets.data?.tx_types.map((t) => <option key={t} value={t}>{t.replace("_", " ")}</option>)}
            </select>
          </div>}
          {!!facets.data?.pattern_types.length && <div>
            <label className="label" htmlFor="f-pat">Planted pattern</label>
            <select id="f-pat" className="input" value={get("pattern_type")} onChange={(e) => set({ pattern_type: e.target.value })}>
              <option value="">Any</option>{facets.data.pattern_types.map((t) => <option key={t} value={t}>{PATTERN_LABEL[t] ?? t}</option>)}
            </select>
          </div>}
          <div>
            <label className="label" htmlFor="f-split">Period</label>
            <select id="f-split" className="input" value={get("split")} onChange={(e) => set({ split: e.target.value })}>
              <option value="">All</option><option value="train">Training</option><option value="val">Validation</option><option value="test">Test (held out)</option>
            </select>
          </div>
          <div>
            <label className="label" htmlFor="f-min">Min risk</label>
            <select id="f-min" className="input" value={get("min_score")} onChange={(e) => set({ min_score: e.target.value })}>
              <option value="">Any</option>{[0.1, 0.25, 0.5, 0.75, 0.9].map((v) => <option key={v} value={v}>{v * 100}%</option>)}
            </select>
          </div>
          <div>
            <label className="label" htmlFor="f-from">{isStep ? "Steps" : "Days"}</label>
            <div className="flex items-center gap-1">
              <input id="f-from" type="number" min={facets.data?.time_steps[0]} max={facets.data?.time_steps[1]} className="input w-16" placeholder="from" value={get("step_from")} onChange={(e) => set({ step_from: e.target.value })} />
              <input aria-label="to" type="number" min={facets.data?.time_steps[0]} max={facets.data?.time_steps[1]} className="input w-16" placeholder="to" value={get("step_to")} onChange={(e) => set({ step_to: e.target.value })} />
            </div>
          </div>
          {!isStep && <div>
            <label className="label" htmlFor="f-amt">Min amount</label>
            <input id="f-amt" type="number" min={0} className="input w-24" value={get("amount_min")} onChange={(e) => set({ amount_min: e.target.value })} />
          </div>}
          <button type="submit" className="btn-primary">Search</button>
          {active > 0 && <button type="button" className="btn-ghost" onClick={() => { setSearch(""); setSp(new URLSearchParams(), { replace: true }); }}>
            <RotateCcw className="size-3.5" /> Clear {active} filter{active > 1 ? "s" : ""}</button>}
        </form>
      </Panel>

      <Panel bodyClass="" title={q.data ? `${q.data.total.toLocaleString()} transactions` : "Transactions"}
        sub={model ? `Risk from ${model.label}; alert threshold ${(model.decision_threshold * 100).toFixed(1)}%` : undefined}>
        {q.isPending ? <Loading /> : q.error ? <div className="px-4"><ErrorState error={q.error} /></div> : q.data!.items.length === 0
          ? <Empty>No transactions match these filters. Remove a filter to widen the search.</Empty> : (
            <>
              <div className={`overflow-x-auto ${q.isFetching ? "opacity-60" : ""} transition-opacity`}>
                <table className="table">
                  <thead><tr>
                    <SortTh k="tx_id">Transaction</SortTh>
                    <SortTh k="timestamp">{isStep ? "Step" : "Time (UTC)"}</SortTh>
                    {!isStep && <><th>From</th><th>To</th><SortTh k="amount" right>Amount</SortTh><th>Type</th></>}
                    <SortTh k="score">Risk</SortTh><th>Decision</th><th>Ground truth</th>{!isStep && <th>Pattern</th>}<th>Period</th>
                  </tr></thead>
                  <tbody>
                    {q.data!.items.map((t) => (
                      <tr key={t.tx_id} className="clickable" onClick={() => setOpen(t.tx_id)} tabIndex={0}
                        onKeyDown={(e) => e.key === "Enter" && setOpen(t.tx_id)}>
                        <td className="id text-paper">{t.tx_id}</td>
                        <td className="text-mist tabular-nums">{isStep ? t.time_step : fmtTime(t.timestamp)}</td>
                        {!isStep && <><td><AccountLink id={t.sender} /></td><td><AccountLink id={t.receiver} /></td>
                          <td className="text-right tabular-nums">{fmtMoney(t.amount)}</td>
                          <td className="text-mist capitalize">{t.tx_type?.replace("_", " ")}</td></>}
                        <td><RiskBadge score={t.score} threshold={model?.decision_threshold} /></td>
                        <td><FlagChip flagged={t.flagged} /></td>
                        <td><LabelChip label={t.label} /></td>
                        {!isStep && <td><PatternChip type={t.pattern_type} /></td>}
                        <td className="text-mist text-xs">{t.split === "train" ? "training" : t.split === "val" ? "validation" : t.split}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
              <Pager page={page} pageSize={50} total={q.data!.total} onPage={(p) => set({ page: String(p) })} />
            </>
          )}
      </Panel>
      <TxDrawer txId={open} onClose={() => setOpen(null)} />
    </>
  );
}
