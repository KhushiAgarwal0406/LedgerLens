import { BrainCircuit, Network, Route as RouteIcon, X } from "lucide-react";
import { useEffect, useRef } from "react";
import { Link } from "react-router-dom";
import type { Tx } from "../api/client";
import { fmtMoney, fmtPct, fmtTime } from "../lib/format";
import { useApi } from "../lib/hooks";
import { useWorkspace } from "../lib/workspace";
import { CaseNotes } from "./CaseNotes";
import { AccountLink, ErrorState, FlagChip, LabelChip, Loading, PatternChip, RiskBadge } from "./ui";

interface Detail {
  transaction: Tx;
  scores: { model_id: number; algorithm: string; label: string; score: number; flagged: boolean; split: string; threshold: number; is_active: boolean }[];
  features: { feature: string; description: string; value: number; display_value: string }[];
  in_sample: boolean;
}

export function TxDrawer({ txId, onClose }: { txId: string | null; onClose: () => void }) {
  const { current } = useWorkspace();
  const q = useApi<Detail>(txId ? `/transactions/${encodeURIComponent(txId)}` : null);
  const closeRef = useRef<HTMLButtonElement>(null);
  useEffect(() => {
    if (!txId) return;
    closeRef.current?.focus();
    const onKey = (e: KeyboardEvent) => e.key === "Escape" && onClose();
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [txId, onClose]);
  if (!txId) return null;
  const isStep = current?.kind !== "synthetic";
  const t = q.data?.transaction;
  return (
    <>
      <div className="fixed inset-0 z-40 bg-black/40" onClick={onClose} />
      <aside role="dialog" aria-modal="true" aria-label={`Transaction ${txId}`}
        className="fixed right-0 top-0 z-50 h-full w-full max-w-[520px] overflow-y-auto border-l border-seam bg-ledger shadow-2xl shadow-black/60">
        <div className="sticky top-0 flex items-center justify-between border-b border-seam bg-ledger px-5 py-3">
          <div>
            <div className="text-xs text-mist">Transaction</div>
            <div className="id text-[14px] text-paper">{txId}</div>
          </div>
          <button ref={closeRef} className="btn-ghost h-8 w-8 justify-center px-0" onClick={onClose} aria-label="Close"><X className="size-4" /></button>
        </div>
        {q.isPending && <Loading />}
        {q.error && <div className="p-5"><ErrorState error={q.error} compact /></div>}
        {t && q.data && (
          <div className="p-5 space-y-5">
            <dl className="grid grid-cols-2 gap-x-4 gap-y-3 text-[13px]">
              {!isStep && <><div><dt className="text-xs text-mist">From</dt><dd><AccountLink id={t.sender} /></dd></div>
                <div><dt className="text-xs text-mist">To</dt><dd><AccountLink id={t.receiver} /></dd></div>
                <div><dt className="text-xs text-mist">Amount</dt><dd className="tabular-nums text-[15px]">{fmtMoney(t.amount)}</dd></div></>}
              <div><dt className="text-xs text-mist">{isStep ? "Time step" : "Time (UTC)"}</dt><dd className="tabular-nums">{isStep ? t.time_step : fmtTime(t.timestamp)}</dd></div>
              {!isStep && <div><dt className="text-xs text-mist">Type</dt><dd className="capitalize">{t.tx_type?.replace("_", " ")}</dd></div>}
              <div><dt className="text-xs text-mist">Ground truth</dt><dd><LabelChip label={t.label} /></dd></div>
              {t.pattern_type && <div><dt className="text-xs text-mist">Planted pattern</dt><dd className="flex items-center gap-2"><PatternChip type={t.pattern_type} /><span className="id text-dim">{t.pattern_id}</span></dd></div>}
            </dl>

            <div>
              <h3 className="text-[13px] font-semibold mb-2">Model scores</h3>
              {q.data.in_sample && <p className="text-xs text-elevated mb-2">This transaction is in the training period, so these scores are in-sample and optimistic.</p>}
              <table className="table">
                <thead><tr><th>Model</th><th>Risk</th><th>Threshold</th><th>Decision</th></tr></thead>
                <tbody>{q.data.scores.map((s) => (
                  <tr key={s.model_id}>
                    <td>{s.label}{s.is_active && <span className="text-signal text-xs ml-1.5">active</span>}</td>
                    <td><RiskBadge score={s.score} threshold={s.threshold} /></td>
                    <td className="tabular-nums text-mist">{fmtPct(s.threshold)}</td>
                    <td><FlagChip flagged={s.flagged} /></td>
                  </tr>))}
                </tbody>
              </table>
            </div>

            <div className="flex flex-wrap gap-2">
              <Link className="btn-primary" to={`/explain?tx=${txId}`}><BrainCircuit className="size-4" /> Explain score</Link>
              {!isStep && t.sender && <Link className="btn-ghost" to={`/tracing?node=${t.receiver}&direction=forward`}><RouteIcon className="size-4" /> Trace onward</Link>}
              <Link className="btn-ghost" to={`/network?center=${isStep ? t.tx_id : t.sender}`}><Network className="size-4" /> Show in network</Link>
            </div>

            {q.data.features.length > 0 && (
              <div>
                <h3 className="text-[13px] font-semibold mb-2">Model inputs</h3>
                <p className="text-xs text-mist mb-2">Computed only from transactions strictly before this one.</p>
                <ul className="divide-y divide-seam/70 text-[12.5px]">
                  {q.data.features.slice(0, 40).map((f) => (
                    <li key={f.feature} className="flex justify-between gap-4 py-1.5">
                      <span className="text-mist">{f.description}</span>
                      <span className="tabular-nums text-paper shrink-0">{f.display_value}</span>
                    </li>))}
                </ul>
              </div>
            )}

            <CaseNotes subjectType="transaction" subjectId={txId} />
          </div>
        )}
      </aside>
    </>
  );
}
