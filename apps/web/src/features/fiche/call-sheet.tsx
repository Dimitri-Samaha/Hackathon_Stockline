/** La fiche récapitulative — the recap sheet of a call, built by code in the ERP (apps/backend/app/services/call_sheets.py).
 *  The same kind of call always shows the same rows in the same order (« — » when empty), so the eye learns where to look;
 *  what the rows cannot hold is listed underneath as notes; the importance says how much is left to do.
 *    <CallSheetCard recordId="rec_000012" />                 one call (the fiche's call panel)
 *    <CallSheetBand type="client" id="cli_0013" />           the last call with this party, once it is over (Voice page) */
import { useCallback } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { ClipboardList } from "lucide-react";
import type { PartyType } from "@kit/shared";
import { API_BASE } from "@/lib/api";
import { cn } from "@/lib/cn";
import { useOnActivity } from "@/lib/queries";
import { Badge, SECTION_LABEL, type Tone } from "@/ui";

interface SheetRow { label: string; value: string; tone?: "warning" | "success" }
export interface CallSheet {
  recordId: string; kind: string; title: string; live?: boolean;
  partyType?: PartyType; partyId?: string; partyName?: string; contact?: string; direction?: string; agent?: string;
  startedAt?: string; endedAt?: string;
  importance: { level: "haute" | "normale" | "basse"; score: number; reasons: string[] };
  rows: SheetRow[]; notes: string[];
}

const LEVEL: Record<CallSheet["importance"]["level"], { label: string; tone: Tone }> = {
  haute: { label: "Importance haute", tone: "destructive" },
  normale: { label: "Importance normale", tone: "warning" },
  basse: { label: "Importance basse", tone: "muted" },
};
const VALUE_TONE = { warning: "text-[hsl(32_80%_36%)] dark:text-warning", success: "text-success" } as const;

async function getJson<T>(path: string): Promise<T> {
  const res = await fetch(`${API_BASE}${path}`);
  if (!res.ok) throw new Error(`HTTP ${res.status}`);
  return (await res.json()) as T;
}

/** The sheet itself: title, importance, the fixed rows, then the notes. */
export function CallSheetView({ sheet, className }: { sheet: CallSheet; className?: string }) {
  const level = LEVEL[sheet.importance.level] ?? LEVEL.basse;
  return (
    <div className={cn("flex flex-col gap-2", className)}>
      <div className="flex flex-wrap items-center gap-2">
        <ClipboardList size={14} strokeWidth={1.9} className="text-muted-foreground" />
        <span className={SECTION_LABEL}>Fiche récapitulative · {sheet.title}</span>
        <span className="text-[12px] text-muted-foreground">{[sheet.partyName, sheet.contact].filter(Boolean).join(" · ")}</span>
        <span className="ml-auto flex items-center gap-2">
          {sheet.importance.reasons.length ? <span className="text-[11.5px] text-muted-foreground">{sheet.importance.reasons.join(" · ")}</span> : null}
          <Badge tone={level.tone}>{level.label}</Badge>
        </span>
      </div>
      <dl className="grid grid-cols-[150px_1fr] gap-x-3 gap-y-1 text-[12.5px] leading-[18px]">
        {sheet.rows.map((r) => (
          <div key={r.label} className="contents">
            <dt className="text-muted-foreground">{r.label}</dt>
            <dd className={cn(r.value === "—" ? "text-muted-foreground/60" : r.tone ? VALUE_TONE[r.tone] : undefined)}>{r.value}</dd>
          </div>
        ))}
      </dl>
      {sheet.notes.length ? (
        <div className="border-t border-border pt-1.5">
          <span className="text-[11.5px] font-medium text-muted-foreground">Notes (ce qui n'est pas sur la fiche)</span>
          <ul className="mt-0.5 flex flex-col gap-0.5 text-[12.5px] leading-[18px] text-secondary-foreground">
            {sheet.notes.map((n, i) => <li key={i}>{n}</li>)}
          </ul>
        </div>
      ) : null}
    </div>
  );
}

/** The sheet of one recorded call. */
export function CallSheetCard({ recordId }: { recordId: string }) {
  const { data } = useQuery({ queryKey: ["call-sheet", recordId], queryFn: () => getJson<CallSheet>(`/call-sheets/${recordId}`) });
  if (!data) return null;
  return <CallSheetView sheet={data} className="rounded-[6px] border border-border bg-card px-3 py-2.5" />;
}

/** Under the conversation of the Voice page: the sheet of the last call with this client / supplier, once that call is over. */
export function CallSheetBand({ type, id }: { type?: PartyType; id?: string }) {
  const qc = useQueryClient();
  useOnActivity(useCallback(() => { void qc.invalidateQueries({ queryKey: ["call-sheet", "last"] }); }, [qc]));
  const { data } = useQuery({
    queryKey: ["call-sheet", "last", type, id],
    queryFn: () => getJson<CallSheet[]>(`/call-sheets?partyType=${type}&partyId=${encodeURIComponent(id ?? "")}&limit=1`),
    enabled: !!type && !!id,
    refetchInterval: 5000,
  });
  const sheet = data?.[0];
  if (!sheet || sheet.live) return null;
  return <div className="shrink-0 border-t border-border bg-card px-5 py-3"><CallSheetView sheet={sheet} /></div>;
}
