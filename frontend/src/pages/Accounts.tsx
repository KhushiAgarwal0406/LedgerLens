import { useState } from "react";
import { useNavigate, useSearchParams } from "react-router-dom";
import { Empty, ErrorState, Loading, PageHeader, Pager, Panel, RiskBadge, Segmented } from "../components/ui";
import { fmtInt, fmtMoney } from "../lib/format";
import { useApi } from "../lib/hooks";
import { useWorkspace } from "../lib/workspace";

interface Row { account_id: string; account_type: string; max_risk: number; flagged_tx: number; volume: number; degree: number }

export default function Accounts() {
  const { current, model } = useWorkspace();
  const [sp, setSp] = useSearchParams();
  const nav = useNavigate();
  const sort = (sp.get("sort") ?? "flagged") as "flagged" | "risk" | "volume" | "degree";
  const type = sp.get("type") ?? "";
  const page = Number(sp.get("page") ?? 1);
  const [q, setQ] = useState(sp.get("q") ?? "");
  const isAccounts = current?.kind === "synthetic";
  const res = useApi<{ items: Row[]; total: number }>(isAccounts ? "/accounts" : null,
    { sort, page, page_size: 50, q: sp.get("q") ?? undefined, account_type: type || undefined }, { keepPrevious: true });
  const set = (patch: Record<string, string>) => {
    const n = new URLSearchParams(sp);
    for (const [k, v] of Object.entries(patch)) v ? n.set(k, v) : n.delete(k);
    if (!("page" in patch)) n.delete("page");
    setSp(n, { replace: true });
  };
  return (
    <>
      <PageHeader title="Account investigation" description="Rank accounts by alerts, risk, volume or number of transactions, then open one to see its activity, counterparties, network and case notes." />
      {!isAccounts ? <Panel><Empty>The Elliptic dataset has no account entities: its nodes are transactions. Use Transaction monitoring and the Network explorer for Elliptic.</Empty></Panel> : (
        <Panel bodyClass="" title={res.data ? `${fmtInt(res.data.total)} accounts` : "Accounts"}
          actions={<Segmented label="Sort" value={sort} onChange={(v) => set({ sort: v })}
            options={[{ value: "flagged", label: "Most alerts" }, { value: "risk", label: "Peak risk" }, { value: "volume", label: "Volume" }, { value: "degree", label: "Activity" }]} />}>
          <form className="flex flex-wrap items-end gap-3 px-4 pb-3" onSubmit={(e) => { e.preventDefault(); set({ q }); }}>
            <div><label className="label" htmlFor="a-q">Account id</label><input id="a-q" className="input w-56 id" value={q} onChange={(e) => setQ(e.target.value)} /></div>
            <div><label className="label" htmlFor="a-t">Type</label>
              <select id="a-t" className="input" value={type} onChange={(e) => set({ type: e.target.value })}>
                <option value="">All</option><option value="personal">Personal</option><option value="business">Business</option><option value="merchant">Merchant</option>
              </select></div>
            <button className="btn-primary">Search</button>
          </form>
          {res.isPending ? <Loading /> : res.error ? <div className="px-4"><ErrorState error={res.error} /></div> : res.data!.items.length === 0 ? <Empty>No accounts match.</Empty> : (
            <>
              <div className="overflow-x-auto">
                <table className="table">
                  <thead><tr><th>Account</th><th>Type</th><th className="text-right!">Alerted transactions</th><th>Peak risk</th><th className="text-right!">Volume</th><th className="text-right!">Transactions</th></tr></thead>
                  <tbody>{res.data!.items.map((a) => (
                    <tr key={a.account_id} className="clickable" tabIndex={0} onClick={() => nav(`/accounts/${a.account_id}`)} onKeyDown={(e) => e.key === "Enter" && nav(`/accounts/${a.account_id}`)}>
                      <td className="id text-signal">{a.account_id}</td><td className="capitalize text-mist">{a.account_type}</td>
                      <td className="text-right tabular-nums">{a.flagged_tx}</td><td><RiskBadge score={a.max_risk} threshold={model?.decision_threshold} /></td>
                      <td className="text-right tabular-nums">{fmtMoney(a.volume, true)}</td><td className="text-right tabular-nums">{fmtInt(a.degree)}</td>
                    </tr>))}
                  </tbody>
                </table>
              </div>
              <Pager page={page} pageSize={50} total={res.data!.total} onPage={(p) => set({ page: String(p) })} />
            </>
          )}
        </Panel>
      )}
    </>
  );
}
