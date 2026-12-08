/* eslint-disable @typescript-eslint/no-explicit-any */
export function ChartTooltip({ active, payload, label, labelPrefix, formatLabel, only, valueFormat }: {
  active?: boolean; payload?: any[]; label?: any; labelPrefix?: string;
  formatLabel?: (label: any, payload?: any) => string; only?: string[]; valueFormat?: (v: number, name: string) => string;
}) {
  if (!active || !payload?.length) return null;
  const head = formatLabel ? formatLabel(label, payload[0]?.payload) : labelPrefix ? `${labelPrefix} ${label}` : String(label ?? "");
  const rows = payload.filter((p) => !only || only.includes(p.name) || only.includes(p.dataKey));
  return (
    <div className="rounded-lg border border-seam-2 bg-[#0a1526]/95 px-3 py-2 text-xs shadow-xl shadow-black/40">
      {head && <div className="text-mist mb-1">{head}</div>}
      {rows.map((p) => {
        const raw = p.dataKey === "logc" ? p.payload.count : p.value;
        return (
          <div key={p.dataKey ?? p.name} className="flex items-center gap-2 tabular-nums">
            <span className="size-2 rounded-sm" style={{ background: p.color ?? p.stroke ?? p.fill }} />
            <span className="text-mist">{p.name}</span>
            <span className="ml-auto pl-3 text-paper">
              {valueFormat ? valueFormat(raw, p.name) : typeof raw === "number" ? raw.toLocaleString("en-US", { maximumFractionDigits: 3 }) : raw}
            </span>
          </div>
        );
      })}
    </div>
  );
}
