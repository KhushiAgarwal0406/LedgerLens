import { useMutation, useQueryClient } from "@tanstack/react-query";
import clsx from "clsx";
import { Trash2 } from "lucide-react";
import { useState } from "react";
import { api, type CaseNote } from "../api/client";
import { useApi } from "../lib/hooks";
import { useWorkspace } from "../lib/workspace";
import { ErrorState } from "./ui";

const STATUS_STYLE: Record<CaseNote["status"], string> = {
  open: "border-cobalt/40 text-[#9dbcff] bg-cobalt/10",
  escalated: "border-high/40 text-high bg-high/10",
  closed: "border-seam-2 text-dim",
};

export function CaseNotes({ subjectType, subjectId }: { subjectType: "account" | "transaction"; subjectId: string }) {
  const { dataset } = useWorkspace();
  const qc = useQueryClient();
  const notes = useApi<CaseNote[]>("/cases", { subject_type: subjectType, subject_id: subjectId }, { withModel: false });
  const [body, setBody] = useState("");
  const [status, setStatus] = useState<CaseNote["status"]>("open");
  const refresh = () => {
    qc.invalidateQueries({ queryKey: ["/cases"] });
    qc.invalidateQueries({ queryKey: ["/dashboard"] });
    qc.invalidateQueries({ queryKey: [`/accounts/${subjectId}`] });
  };
  const create = useMutation({
    mutationFn: () => api<CaseNote>("/cases", { dataset }, {
      method: "POST", body: JSON.stringify({ subject_type: subjectType, subject_id: subjectId, body, status }),
    }),
    onSuccess: () => { setBody(""); refresh(); },
  });
  const update = useMutation({
    mutationFn: (v: { id: number; status: CaseNote["status"] }) =>
      api<CaseNote>(`/cases/${v.id}`, { dataset }, { method: "PATCH", body: JSON.stringify({ status: v.status }) }),
    onSuccess: refresh,
  });
  const remove = useMutation({
    mutationFn: (id: number) => api<void>(`/cases/${id}`, { dataset }, { method: "DELETE" }),
    onSuccess: refresh,
  });
  return (
    <div>
      <h3 className="text-[13px] font-semibold mb-2">Case notes</h3>
      <form className="space-y-2" onSubmit={(e) => { e.preventDefault(); if (body.trim()) create.mutate(); }}>
        <label className="sr-only" htmlFor={`note-${subjectId}`}>New note</label>
        <textarea id={`note-${subjectId}`} value={body} onChange={(e) => setBody(e.target.value)} rows={2} maxLength={4000}
          placeholder={`What did you find on this ${subjectType}?`}
          className="input h-auto w-full py-2 resize-y" />
        <div className="flex items-center gap-2">
          <select aria-label="Status" className="input" value={status} onChange={(e) => setStatus(e.target.value as CaseNote["status"])}>
            <option value="open">Open</option><option value="escalated">Escalated</option><option value="closed">Closed</option>
          </select>
          <button className="btn-primary" disabled={!body.trim() || create.isPending}>{create.isPending ? "Saving…" : "Add note"}</button>
        </div>
      </form>
      {create.error && <div className="mt-2"><ErrorState error={create.error} compact /></div>}
      <ul className="mt-3 space-y-2">
        {notes.data?.map((n) => (
          <li key={n.id} className="rounded-lg border border-seam bg-abyss/50 p-3 text-[13px]">
            <div className="flex items-center justify-between gap-2">
              <select aria-label="Change status" value={n.status} onChange={(e) => update.mutate({ id: n.id, status: e.target.value as CaseNote["status"] })}
                className={clsx("chip bg-transparent cursor-pointer", STATUS_STYLE[n.status])}>
                <option value="open">Open</option><option value="escalated">Escalated</option><option value="closed">Closed</option>
              </select>
              <span className="text-xs text-dim">{n.author} · {new Date(n.created_at).toLocaleString("en-GB")}</span>
              <button aria-label="Delete note" className="text-dim hover:text-critical" onClick={() => remove.mutate(n.id)}><Trash2 className="size-3.5" /></button>
            </div>
            <p className="mt-1.5 whitespace-pre-wrap text-paper/90">{n.body}</p>
          </li>
        ))}
        {notes.data?.length === 0 && <li className="text-xs text-dim">No notes yet.</li>}
      </ul>
    </div>
  );
}
