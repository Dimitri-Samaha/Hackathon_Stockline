/** Fiches d'appel — every recorded call as its recap sheet, newest first (GET /api/call-sheets).
 *  The sheet itself is built by code in the ERP (features/fiche/call-sheet.tsx renders it): the same rows in the same order
 *  for the same kind of call, the notes underneath, the importance on the right. Refreshed on every ERP event. */
import { useCallback } from "react";
import { Link } from "react-router-dom";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { ClipboardList, PhoneIncoming, PhoneOutgoing } from "lucide-react";
import { API_BASE } from "@/lib/api";
import { fmtDateTime } from "@/lib/format";
import { useOnActivity } from "@/lib/queries";
import { Button, Dot, EmptyState, Page, PageBody, PageHeader, Skeleton } from "@/ui";
import { CallSheetView, type CallSheet } from "@/features/fiche/call-sheet";

async function fetchSheets(): Promise<CallSheet[]> {
  const res = await fetch(`${API_BASE}/call-sheets?limit=100`);
  if (!res.ok) throw new Error(`HTTP ${res.status}`);
  return (await res.json()) as CallSheet[];
}

export default function CallSheetsPage() {
  const qc = useQueryClient();
  useOnActivity(useCallback(() => { void qc.invalidateQueries({ queryKey: ["call-sheets"] }); }, [qc]));
  const { data, isLoading, isError, refetch } = useQuery({ queryKey: ["call-sheets"], queryFn: fetchSheets, refetchInterval: 5000 });
  const sheets = data ?? [];

  return (
    <Page>
      <PageHeader
        title="Fiches d'appel"
        meta={<span className="text-[12px] text-muted-foreground">{sheets.length ? `${sheets.length} appel${sheets.length > 1 ? "s" : ""}, du plus récent au plus ancien` : "Une fiche par appel, faite par l'ERP"}</span>}
      />
      <PageBody flush>
        {isLoading ? (
          <div className="flex flex-col gap-3 px-5 py-4">{Array.from({ length: 4 }).map((_, i) => <Skeleton key={i} className="h-36 w-full" />)}</div>
        ) : isError && !data ? (
          <EmptyState icon={ClipboardList} title="Fiches indisponibles" description="L'API ne répond pas." action={<Button size="sm" onClick={() => refetch()}>Réessayer</Button>} />
        ) : sheets.length === 0 ? (
          <EmptyState
            icon={ClipboardList}
            title="Aucun appel enregistré"
            description="À la fin de chaque appel de l'agent vocal, sa fiche récapitulative apparaît ici. Une remise à zéro des données efface les appels."
          />
        ) : (
          <ol className="flex flex-col gap-3 px-5 py-4">
            {sheets.map((s) => {
              const Way = s.direction === "outbound" ? PhoneOutgoing : PhoneIncoming;
              const to = s.partyId ? `/${s.partyType === "supplier" ? "suppliers" : "clients"}/${s.partyId}` : null;
              return (
                <li key={s.recordId} className="rounded-[6px] border border-border bg-card px-4 py-3">
                  <div className="mb-2 flex flex-wrap items-center gap-2 text-[12px] text-muted-foreground">
                    <Way size={13} strokeWidth={1.75} />
                    <span>{s.direction === "outbound" ? "Appel sortant" : "Appel entrant"} · {fmtDateTime(s.startedAt)}{s.agent ? ` · ${s.agent}` : ""}</span>
                    {s.live ? <span className="flex items-center gap-1.5 text-violet"><Dot tone="violet" pulse />en cours</span> : null}
                    {to ? <Link to={to} className="ml-auto underline underline-offset-2 hover:text-foreground">{s.partyType === "supplier" ? "fiche du fournisseur" : "fiche du client"}</Link> : null}
                  </div>
                  <CallSheetView sheet={s} />
                </li>
              );
            })}
          </ol>
        )}
      </PageBody>
    </Page>
  );
}
