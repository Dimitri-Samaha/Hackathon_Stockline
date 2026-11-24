/** Le Régulateur, shared by the Cellule rupture page and the Voice page: the call queue, one call brief, its labels.
 *  API: REGULATEUR-API.md (GET /api/shortages, GET /api/calls, GET /api/calls/{id}). */
import { useCallback } from "react";
import { Link } from "react-router-dom";
import { ArrowLeft, Check, PhoneOutgoing } from "lucide-react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import type { CallBrief, CallStatus, ClientRule, Shortage } from "@kit/shared";
import { API_BASE, ApiRequestError } from "@/lib/api";
import { fmtDate, fmtNumber, fmtQty } from "@/lib/format";
import { useOnActivity } from "@/lib/queries";
import { cn } from "@/lib/cn";
import { Badge, Button, KeyValue, Mono, Section, StatusDot, toast, type Tone } from "@/ui";

export async function regulateur<T>(method: "GET" | "POST", path: string): Promise<T> {
  const res = await fetch(`${API_BASE}${path}`, { method, headers: method === "POST" ? { "x-actor": "user", "x-actor-name": "Moi" } : undefined });
  if (!res.ok) {
    let code = `http_${res.status}`;
    let message = res.statusText || "Erreur";
    try {
      const j = await res.json();
      if (j?.error) ({ code, message } = j.error);
    } catch { /* not JSON */ }
    if (method === "POST") toast.error("Action refusée", message);
    throw new ApiRequestError(res.status, code, message);
  }
  return (await res.json()) as T;
}

export const CALL_STATUS: Record<CallStatus, { label: string; tone: Tone }> = {
  todo: { label: "À passer", tone: "muted" },
  in_progress: { label: "En cours", tone: "violet" },
  no_answer: { label: "Sans réponse", tone: "warning" },
  callback: { label: "À rappeler", tone: "warning" },
  escalated: { label: "À valider", tone: "warning" },
  done: { label: "Réglé", tone: "success" },
  cancelled: { label: "Annulé", tone: "muted" },
};
export const OPEN_CALL: CallStatus[] = ["todo", "in_progress", "no_answer", "callback", "escalated"];
export const isOpen = (status: CallStatus) => OPEN_CALL.includes(status);

const RULE: Record<ClientRule, { label: string; tone: Tone }> = {
  no_substitution: { label: "Refuse les substitutions", tone: "destructive" },
  accepts_equivalent: { label: "Équivalent si prévenu", tone: "info" },
  substitution_unknown: { label: "Substitution : demander d'abord", tone: "warning" },
  quote_bon_number: { label: "Numéro de bon", tone: "muted" },
  no_frozen: { label: "Jamais de surgelé", tone: "muted" },
  origin_matters: { label: "Attentif à l'origine", tone: "muted" },
};

export const callWho = (c: Pick<CallBrief, "kind" | "client" | "supplier">) => (c.kind === "supplier" ? c.supplier?.name : c.client?.name) ?? "—";
export const callContact = (c: Pick<CallBrief, "kind" | "client" | "supplier">) => (c.kind === "supplier" ? c.supplier?.contact : c.client?.contact);

/** Any write in the ERP (the agent settles a call, a purchase order is sent) changes the allocation and the queue. */
function useRefreshOnActivity() {
  const qc = useQueryClient();
  useOnActivity(useCallback(() => { void qc.invalidateQueries({ queryKey: ["regulateur"] }); }, [qc]));
}

export function useShortages() {
  useRefreshOnActivity();
  return useQuery({ queryKey: ["regulateur", "shortages"], queryFn: () => regulateur<Shortage[]>("GET", "/shortages") });
}

/** Every call, in the order to make them (finished ones included). */
export function useCallQueue() {
  useRefreshOnActivity();
  return useQuery({ queryKey: ["regulateur", "calls"], queryFn: () => regulateur<CallBrief[]>("GET", "/calls") });
}

export function useCallBrief(id: string | null | undefined) {
  useRefreshOnActivity();
  return useQuery({ queryKey: ["regulateur", "call", id], queryFn: () => regulateur<CallBrief>("GET", `/calls/${id}`), enabled: !!id, retry: false });
}

const euro = (v?: number) => (v == null ? "—" : `${fmtNumber(v)} €`);
const cap = (s: string) => s.charAt(0).toUpperCase() + s.slice(1);

/** Top of the Voice page during an outbound call: who is on the line, about what, where the call stands, and where to go next. */
export function CallBanner({ call: c, next, onNext, onBack }: { call: CallBrief; next?: CallBrief; onNext: () => void; onBack: () => void }) {
  const st = CALL_STATUS[c.status];
  const over = !isOpen(c.status);
  const role = c.client?.role ?? c.supplier?.role;
  const summary = typeof c.outcome?.summary === "string" ? c.outcome.summary : undefined;
  return (
    <div className="flex shrink-0 flex-wrap items-center gap-x-4 gap-y-2 border-b border-border px-5 py-2.5">
      <span className="flex h-8 w-8 shrink-0 items-center justify-center rounded-full border border-violet/40 bg-violet/10 text-violet" aria-hidden>
        <PhoneOutgoing size={15} strokeWidth={1.75} />
      </span>
      <div className="min-w-0 flex-1">
        <div className="flex min-w-0 items-baseline gap-2">
          <span className="truncate text-[13.5px] font-semibold">{callContact(c) ?? callWho(c)}</span>
          <span className="truncate text-[12.5px] text-muted-foreground">{[role, callContact(c) ? callWho(c) : undefined].filter(Boolean).join(" · ")}</span>
        </div>
        <div className={cn("truncate text-[12px]", over && summary ? "text-secondary-foreground" : "text-muted-foreground")} title={over && summary ? summary : undefined}>
          {over && summary ? cap(summary) : `${c.kind === "supplier" ? "Fournisseur" : "Client"} · ${c.shortage.name}`}
        </div>
      </div>
      <StatusDot tone={st.tone} label={st.label} />
      <Button size="sm" variant="ghost" icon={ArrowLeft} onClick={onBack}>Cellule rupture</Button>
      {over && next ? <Button size="sm" variant="primary" icon={PhoneOutgoing} onClick={onNext}>Appeler {callContact(next) ?? callWho(next)}</Button> : null}
    </div>
  );
}

/** What the agent knows before it dials: who, the rules of that client, what is missing, the only options it may offer. */
export function CallBriefCard({ call: c, bare }: { call: CallBrief; /** the caller is already named above (Voice page banner) */ bare?: boolean }) {
  const st = CALL_STATUS[c.status];
  const s = c.shortage;
  const unit = s.unit;
  const summary = c.outcome?.summary;
  return (
    <div className="flex flex-col gap-5">
      <div className="flex flex-col gap-1.5">
        {bare ? null : <><div className="flex flex-wrap items-center gap-2">
          <StatusDot tone={st.tone} label={st.label} />
          <Badge tone="violet">{c.kind === "supplier" ? "Appel fournisseur" : "Appel client"}</Badge>
          {c.trigger === "forecast" ? <Badge tone="info">Prévision</Badge> : null}
        </div>
        <div className="text-[13px]">
          <span className="font-medium">{callContact(c) ?? "Le responsable"}</span>
          {(c.client?.role ?? c.supplier?.role) ? <span className="text-muted-foreground"> · {c.client?.role ?? c.supplier?.role}</span> : null}
          {(c.client?.phone ?? c.supplier?.phone) ? <Mono className="ml-2 text-muted-foreground">{c.client?.phone ?? c.supplier?.phone}</Mono> : null}
        </div></>}
        {c.client ? (
          <div className="flex flex-wrap gap-1">
            {c.client.rules.map((r) => <Badge key={r} tone={RULE[r]?.tone ?? "muted"}>{RULE[r]?.label ?? r}</Badge>)}
            <Badge>{c.client.register === "tu" ? "On se tutoie" : "Vouvoiement"}</Badge>
          </div>
        ) : null}
      </div>

      {summary ? (
        <Section title="Résultat de l'appel">
          <p className="text-[13px] leading-relaxed">{cap(String(summary))}</p>
          {typeof c.outcome?.note === "string" && c.outcome.note ? <p className="mt-1 text-[12px] text-muted-foreground">{c.outcome.note}</p> : null}
          {typeof c.outcome?.needsValidation === "string" ? (
            <p className="mt-2 text-[12.5px] text-warning">
              Prix au-dessus du maximum : l'agent n'a pas accepté.{" "}
              <Link to={`/purchase-orders/${c.outcome.needsValidation}`} target="_blank" rel="noreferrer" className="underline underline-offset-2">Brouillon à valider par l'acheteur</Link>
            </p>
          ) : null}
          {typeof c.followUp === "string" && c.followUp ? <p className="mt-2 text-[12.5px] text-warning">Suite à donner : {c.followUp}</p> : null}
        </Section>
      ) : c.note && isOpen(c.status) && c.status !== "todo" && c.status !== "in_progress" ? (
        <Section title="Dernier essai"><p className="text-[13px] leading-relaxed">{c.note}</p></Section>
      ) : null}

      {c.kind === "client" && c.order ? (
        <Section title="Ce qui manque">
          <KeyValue
            labelWidth={132}
            items={[
              { label: "Produit", value: s.name },
              { label: "Commandé", value: fmtQty(s.ordered, unit) },
              { label: "Manque à la livraison", value: <span className="font-medium text-destructive">{fmtQty(s.shortOnDelivery ?? s.missing, unit)}</span> },
              ...(s.allocated ? [{ label: "Attribué", value: `${fmtQty(s.allocated, unit)} pour le ${fmtDate(s.allocatedDate)}` }] : []),
              { label: "Commande", value: <span><Mono>{c.order.number}</Mono> · livraison {fmtDate(c.order.deliveryDate)}</span> },
              {
                label: "Camion",
                value: c.order.truckLeft
                  ? <span className="text-warning">Parti à {c.order.truckLeaves}{c.order.eta ? `, chez lui vers ${c.order.eta}` : ""}</span>
                  : c.order.truckLeaves ? `${c.order.routeName ?? "Tournée"}, départ ${c.order.truckLeaves}` : "Tournée non planifiée",
              },
              ...(s.reason ? [{ label: "Raison connue", value: s.reason }] : []),
            ]}
          />
        </Section>
      ) : null}

      {c.kind === "supplier" ? (
        <Section title="À obtenir">
          <KeyValue
            labelWidth={132}
            items={[
              { label: "Produit", value: s.name },
              ...(c.purchaseOrder ? [{ label: "Déjà commandé", value: <span><Mono>{c.purchaseOrder.number}</Mono> · {fmtQty(c.purchaseOrder.qty, unit)} attendus {fmtDate(c.purchaseOrder.expectedDate)}</span> }] : []),
              ...(c.draftPurchaseOrder ? [{ label: "Brouillon", value: <span><Mono>{c.draftPurchaseOrder.number}</Mono> · {fmtQty(c.asks?.draftQty ?? c.draftPurchaseOrder.qty, unit)} à confirmer</span> }] : []),
              ...(c.asks?.extraQty ? [{ label: "En plus", value: <span className="font-medium">{fmtQty(c.asks.extraQty, unit)}</span> }] : []),
              { label: "Prix habituel", value: euro(c.asks?.usualPrice) },
              { label: "Prix maximum", value: euro(c.asks?.maxPrice) },
              ...(s.clientsWaiting ? [{ label: "Clients en attente", value: String(s.clientsWaiting) }] : []),
            ]}
          />
        </Section>
      ) : null}

      {c.allocationReason ? (
        <Section title="Priorité"><p className="text-[13px] leading-relaxed">{c.allocationReason}</p></Section>
      ) : null}

      {c.options?.length ? (
        <Section title="Options">
          <ol className="flex flex-col gap-1.5">
            {c.options.map((o, i) => {
              const out = c.outcome as { optionCode?: string; productId?: string; restQty?: number } | undefined;
              const settled = c.status === "done" && !!out?.optionCode;
              const chosen = settled && ((o.code === out?.optionCode && (o.code !== "substitute" || o.productId === out?.productId)) || (o.code === "backorder" && !!out?.restQty));
              return (
                <li key={`${o.code}-${o.productId ?? i}`} className={cn("flex gap-2 text-[13px] leading-snug", settled && !chosen && "text-muted-foreground")}>
                  {chosen ? <Check size={14} strokeWidth={2} className="mt-0.5 w-4 shrink-0 text-success" />
                    : <span className="num w-4 shrink-0 text-muted-foreground">{i + 1}.</span>}
                  <span className={chosen ? "font-medium" : undefined}>{cap(o.label)}</span>
                </li>
              );
            })}
          </ol>
        </Section>
      ) : null}

      <Section title="Phrase d'ouverture">
        <p className="border-l-2 border-violet/50 pl-3 text-[13px] italic leading-relaxed text-secondary-foreground">{c.opening}</p>
      </Section>
    </div>
  );
}
