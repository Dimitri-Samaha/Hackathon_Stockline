/** Cellule rupture — Le Régulateur. For each short product: what is ordered, what is in stock and what is confirmed by the
 *  supplier; who gets what and why (deterministic allocation, GET /api/shortages); and the queue of outbound calls the
 *  voice agent makes, supplier first, then each client before his truck leaves (GET /api/calls).
 *  « Appeler » opens the Voice page on that call (/voice?call=<id>). Everything refreshes on each ERP write. */
import { useMemo, useState, type MouseEvent } from "react";
import { useNavigate } from "react-router-dom";
import { useQueryClient } from "@tanstack/react-query";
import { Building2, PhoneOutgoing, RefreshCw, Siren, User } from "lucide-react";
import type { CallBrief, CallSummary, Shortage, ShortageLine } from "@kit/shared";
import { cn } from "@/lib/cn";
import { fmtDate, fmtQty, todayIso } from "@/lib/format";
import { useUrlState } from "@/lib/url-state";
import {
  CALL_STATUS, CallBriefCard, callContact, callWho, isOpen, regulateur, useCallBrief, useCallQueue, useShortages,
} from "@/features/regulateur/calls";
import {
  Badge, Button, DataTable, EmptyState, Money, Mono, Page, PageBody, PageHeader, Qty, SECTION_LABEL, Section, SidePanel, Skeleton,
  Stat, StatGrid, StatusDot, toast, type Column,
} from "@/ui";

const cap = (s: string) => s.charAt(0).toUpperCase() + s.slice(1);
const hourWord = (hhmm: string) => { const [h, m] = hhmm.split(":"); return `${Number(h)} h${m === "00" ? "" : ` ${m}`}`; };
const dayWord = (iso: string | undefined, today: string) => (!iso ? "—" : iso === today ? "ce matin" : fmtDate(iso));

export default function ShortagesPage() {
  const navigate = useNavigate();
  const qc = useQueryClient();
  const [sel, setSel] = useUrlState("c", "", { keepPage: true });
  const [busy, setBusy] = useState(false);
  const shortages = useShortages();
  const queue = useCallQueue();
  const brief = useCallBrief(sel);
  const today = todayIso();

  const list = shortages.data ?? [];
  const calls = useMemo(() => (queue.data ?? []).filter((c) => c.status !== "cancelled"), [queue.data]);
  const open = calls.filter((c) => isOpen(c.status));
  const done = calls.filter((c) => c.status === "done");
  const next = open[0];
  const exposed = list.reduce((sum, s) => sum + Math.max(s.gap, 0) * s.price, 0);
  const dial = (id: string) => navigate(`/voice?call=${id}`);

  async function plan() {
    setBusy(true);
    try {
      await regulateur("POST", "/shortages/plan");
      await qc.invalidateQueries({ queryKey: ["regulateur"] });
      toast.success("File d'appels recalculée", "Les appels terminés ne sont pas touchés.");
    } catch { /* toasted */ } finally { setBusy(false); }
  }

  return (
    <Page>
      <PageHeader
        title="Cellule rupture"
        meta={<span className="text-[12px] text-muted-foreground">Qui reçoit quoi, et qui l'agent appelle · {fmtDate(today)}</span>}
        actions={
          <>
            <Button size="sm" icon={RefreshCw} loading={busy} onClick={plan}>Recalculer</Button>
            <Button size="sm" variant="primary" icon={PhoneOutgoing} disabled={!next} onClick={() => next && dial(next.id)}>
              {next ? `Appeler ${callContact(next) ?? callWho(next)}` : "Aucun appel à passer"}
            </Button>
          </>
        }
      />
      <div className="flex min-h-0 flex-1">
        <PageBody flush className="min-w-0">
          {shortages.isError && !shortages.data ? (
            <EmptyState icon={Siren} title="Cellule rupture indisponible" description="L'API ne répond pas. Vérifiez que le serveur tourne sur le port 4000."
              action={<Button size="sm" onClick={() => shortages.refetch()}>Réessayer</Button>} />
          ) : (
            <>
              <StatGrid>
                <Stat label="Produits en rupture" value={<span className="num">{shortages.data ? list.length : "—"}</span>}
                  hint={list.length ? list.map((s) => s.shortName).join(", ") : "Stock et arrivages couvrent les commandes"} tone={list.length ? "destructive" : undefined} />
                <Stat label="Ventes exposées" value={<Money value={shortages.data ? exposed : undefined} compact />} hint="Ce qui manque encore, au prix catalogue" />
                <Stat label="Appels à passer" value={<span className="num">{queue.data ? open.length : "—"}</span>}
                  hint={next ? `Prochain : ${callWho(next)}` : "La file est vide"} tone={open.length ? "violet" : undefined} />
                <Stat label="Appels réglés" value={<span className="num">{queue.data ? `${done.length} / ${calls.length}` : "—"}</span>}
                  hint="Chaque résultat est écrit dans l'ERP" tone={done.length && !open.length ? "success" : undefined} />
              </StatGrid>
              <div className="flex flex-col gap-8 px-5 py-5">
                {shortages.isLoading ? <Skeleton className="h-40 w-full" /> : null}
                {shortages.data && !list.length ? (
                  <EmptyState icon={Siren} title="Aucune rupture" description="Toutes les commandes ouvertes sont couvertes par le stock et les arrivages confirmés." />
                ) : null}
                {list.map((s) => <ProductBlock key={s.productId} s={s} today={today} sel={sel} onSelect={(id) => setSel(id === sel ? "" : id)} onDial={dial} />)}
              </div>
            </>
          )}
        </PageBody>
        <aside className="hidden w-[300px] shrink-0 border-l border-border bg-card lg:block xl:w-[340px]">
          <Queue calls={calls} loading={queue.isLoading} sel={sel} onSelect={(id) => setSel(id === sel ? "" : id)} />
        </aside>
      </div>
      {sel ? (
        <SidePanel
          id="shortages"
          title={brief.data ? callWho(brief.data) : "Appel"}
          subtitle={brief.data ? brief.data.shortage.shortName : undefined}
          onClose={() => setSel("")}
          footer={brief.data && isOpen(brief.data.status)
            ? <Button variant="primary" icon={PhoneOutgoing} onClick={() => dial(sel)}>Appeler {callContact(brief.data) ?? callWho(brief.data)}</Button>
            : undefined}
        >
          {brief.data ? <CallBriefCard call={brief.data} /> : brief.isError ? <EmptyState compact icon={Siren} title="Appel introuvable" description="La file a été recalculée." /> : <Skeleton className="h-40 w-full" />}
        </SidePanel>
      ) : null}
    </Page>
  );
}

// ───────── One short product: the numbers, the supplier, the allocation ─────────

function Figure({ label, value, unit, tone }: { label: string; value: number; unit: string; tone?: "destructive" }) {
  return (
    <span className="flex items-baseline gap-1.5">
      <span className="text-[12px] text-muted-foreground">{label}</span>
      <Qty value={value} unit={unit} tone={tone} className="text-[13px] font-medium" />
    </span>
  );
}

function ProductBlock({ s, today, sel, onSelect, onDial }: {
  s: Shortage; today: string; sel: string; onSelect: (id: string) => void; onDial: (id: string) => void;
}) {
  const callOf = useMemo(() => {
    const byOrder = new Map<string, CallSummary>();
    for (const c of s.calls) if (c.kind === "client" && c.orderNumber && c.status !== "cancelled") byOrder.set(c.orderNumber, c);
    return byOrder;
  }, [s.calls]);
  const supplierCall = s.calls.find((c) => c.kind === "supplier" && c.status !== "cancelled");
  const rows = useMemo(() => [...s.lines].sort((a, b) => (a.rank ?? 99) - (b.rank ?? 99)), [s.lines]);
  const stop = (fn: () => void) => (e: MouseEvent) => { e.stopPropagation(); fn(); };

  const columns = useMemo<Column<ShortageLine>[]>(() => [
    { id: "rank", header: "Rang", width: 52, numeric: true, cell: (l) => <span className="num text-muted-foreground">{l.rank ?? "—"}</span> },
    {
      id: "client", header: "Client",
      cell: (l) => (
        <span className="flex min-w-0 items-center gap-2">
          <span className="truncate font-medium">{l.clientName}</span>
          <Mono className="shrink-0 text-muted-foreground">{l.number.slice(-6)}</Mono>
        </span>
      ),
    },
    {
      id: "delivery", header: "Livraison", width: 190, hideBelow: 860,
      cell: (l) => (
        <span className="flex items-center gap-2 whitespace-nowrap">
          <span>{cap(dayWord(l.deliveryDate, today))}</span>
          {l.truckLeft ? <Badge tone="warning">camion parti {l.truckLeaves}</Badge> : l.truckLeaves ? <span className="text-muted-foreground">départ {l.truckLeaves}</span> : null}
        </span>
      ),
    },
    { id: "need", header: "Manque", width: 92, numeric: true, cell: (l) => <Qty value={l.need} unit={s.unit} /> },
    {
      id: "allocated", header: "Attribué", width: 170, numeric: true,
      cell: (l) => l.state === "settled" ? <span className="text-muted-foreground">réglé</span>
        : l.allocated ? (
          <span className="flex items-center justify-end gap-2 whitespace-nowrap">
            <Qty value={l.allocated} unit={s.unit} className="font-medium" />
            <span className={cn("text-muted-foreground", l.target && l.target > l.deliveryDate && "text-warning")}>{dayWord(l.target, today)}</span>
          </span>
        ) : l.later ? (
          <span className="flex items-center justify-end gap-2 whitespace-nowrap" title="La marchandise arrive après le départ de son camion">
            <Qty value={l.later.qty} unit={s.unit} />
            <span className="text-warning">{dayWord(l.later.date, today)}</span>
          </span>
        ) : <span className="text-destructive">rien</span>,
    },
    {
      id: "why", header: "Pourquoi ce rang", hideBelow: 1180, muted: true,
      cell: (l) => <span className="truncate">{l.scoreReasons.length ? l.scoreReasons.join(", ") : "aucun critère particulier"}{l.committed ? " · reliquat déjà promis" : ""}</span>,
    },
    {
      id: "call", header: "Appel", width: 264,
      cell: (l) => {
        const c = callOf.get(l.number);
        if (!c) return <StatusDot tone={l.state === "served" ? "success" : "muted"} label={l.state === "served" ? "Servi, pas d'appel" : l.state === "settled" ? "Réglé" : "Pas d'appel"} />;
        const st = CALL_STATUS[c.status];
        return (
          <span className="flex w-[240px] items-center justify-between gap-2">
            <StatusDot tone={st.tone} label={st.label} className="shrink-0" />
            {isOpen(c.status)
              ? <Button size="sm" icon={PhoneOutgoing} onClick={stop(() => onDial(c.id))}>Appeler</Button>
              : c.outcome?.summary ? <span className="min-w-0 flex-1 truncate text-right text-[12px] text-muted-foreground" title={String(c.outcome.summary)}>{String(c.outcome.summary)}</span> : null}
          </span>
        );
      },
    },
  ], [callOf, onDial, s.unit, today]);

  const sst = supplierCall ? CALL_STATUS[supplierCall.status] : null;
  return (
    <Section
      title={s.name}
      count={s.lines.length}
      actions={supplierCall && sst ? (
        <span className="flex items-center gap-2">
          <StatusDot tone={sst.tone} label={`Fournisseur : ${sst.label.toLowerCase()}`} />
          {isOpen(supplierCall.status)
            ? <Button size="sm" variant="primary" icon={PhoneOutgoing} onClick={() => onDial(supplierCall.id)}>Appeler {supplierCall.contact ?? supplierCall.who}</Button>
            : <Button size="sm" variant="ghost" onClick={() => onSelect(supplierCall.id)}>Voir l'appel</Button>}
        </span>
      ) : undefined}
    >
      <div className="mb-1.5 flex flex-wrap items-baseline gap-x-6 gap-y-1">
        <Figure label="À servir" value={s.demand} unit={s.unit} />
        <Figure label="En stock" value={s.freeNow} unit={s.unit} />
        <Figure label="Confirmé par le fournisseur" value={s.incoming.reduce((n, p) => n + p.qty, 0)} unit={s.unit} />
        <Figure label="Manque" value={Math.max(s.gap, 0)} unit={s.unit} tone={s.gap > 0 ? "destructive" : undefined} />
      </div>
      <p className="mb-2 text-[12px] leading-relaxed text-muted-foreground">
        {s.supplier.name ? `${s.supplier.name}${s.supplier.city ? ` (${s.supplier.city})` : ""}` : "Fournisseur non renseigné"}
        {s.incoming.map((p) => ` · ${p.number} : ${fmtQty(p.qty, s.unit)} attendus ${fmtDate(p.expectedDate)}${p.expectedTime ? ` à ${hourWord(p.expectedTime)}${p.timeIsDefault ? " (heure par défaut)" : ""}` : ""}`).join("")}
        {s.draftPurchaseOrders.map((p) => ` · brouillon ${p.number} : ${fmtQty(p.qty, s.unit)} à confirmer`).join("")}
        {s.reason ? ` · ${s.reason}` : ""}
      </p>
      <DataTable
        columns={columns}
        rows={rows}
        getRowId={(l) => l.lineId}
        selectedId={rows.find((l) => callOf.get(l.number)?.id === sel)?.lineId ?? null}
        onRowClick={(l) => { const c = callOf.get(l.number); if (c) onSelect(c.id); }}
        inset
        paginate={false}
      />
    </Section>
  );
}

// ───────── The call queue, in the order the agent makes the calls ─────────

function Queue({ calls, loading, sel, onSelect }: { calls: CallBrief[]; loading: boolean; sel: string; onSelect: (id: string) => void }) {
  const open = calls.filter((c) => isOpen(c.status));
  const closed = calls.filter((c) => !isOpen(c.status));
  return (
    <div className="flex h-full flex-col">
      <div className="flex h-10 shrink-0 items-center gap-2 border-b border-border px-4">
        <span className={SECTION_LABEL}>File d'appels</span>
        <span className="num ml-auto text-[11.5px] text-muted-foreground">{closed.length} réglé{closed.length > 1 ? "s" : ""} · {open.length} à passer</span>
      </div>
      <div className="min-h-0 flex-1 overflow-y-auto">
        {loading ? (
          Array.from({ length: 5 }).map((_, i) => <div key={i} className="border-b border-border px-4 py-2.5"><Skeleton className="h-3 w-[70%]" /></div>)
        ) : !calls.length ? (
          <EmptyState compact icon={PhoneOutgoing} title="Aucun appel dans la file" description="« Recalculer » crée un appel fournisseur et un appel par client touché." />
        ) : (
          <ol>{[...open, ...closed].map((c, i) => <QueueRow key={c.id} c={c} n={i < open.length ? i + 1 : undefined} selected={c.id === sel} onSelect={onSelect} />)}</ol>
        )}
      </div>
    </div>
  );
}

function QueueRow({ c, n, selected, onSelect }: { c: CallBrief; n?: number; selected: boolean; onSelect: (id: string) => void }) {
  const st = CALL_STATUS[c.status];
  const Icon = c.kind === "supplier" ? Building2 : User;
  const truck = c.order?.truckLeft ? `camion parti ${c.order.truckLeaves}` : c.order?.truckLeaves ? `départ ${c.order.truckLeaves}` : undefined;
  const sub = [callContact(c), c.shortage.shortName, truck].filter(Boolean).join(" · ");
  return (
    <li>
      <button
        type="button"
        onClick={() => onSelect(c.id)}
        className={cn(
          "flex w-full items-start gap-2.5 border-b border-border px-4 py-2.5 text-left transition-colors hover:bg-muted/60",
          "focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-inset focus-visible:ring-ring/70",
          selected && "bg-row-selected", !isOpen(c.status) && "opacity-70",
        )}
      >
        <span className="num mt-px w-4 shrink-0 text-right text-[11.5px] text-muted-foreground">{n ?? ""}</span>
        <Icon size={14} strokeWidth={1.75} className="mt-0.5 shrink-0 text-muted-foreground" />
        <span className="min-w-0 flex-1">
          <span className="flex items-center gap-2">
            <span className="min-w-0 flex-1 truncate text-[12.5px] font-medium">{callWho(c)}</span>
            {c.trigger === "forecast" ? <Badge tone="info">Prévision</Badge> : null}
            <StatusDot tone={st.tone} label={st.label} className="shrink-0 text-[11.5px]" />
          </span>
          <span className="block truncate text-[11.5px] text-muted-foreground">{sub}</span>
          {c.outcome?.summary ? <span className="mt-0.5 line-clamp-2 block text-[11.5px] text-secondary-foreground">{String(c.outcome.summary)}</span> : null}
        </span>
      </button>
    </li>
  );
}
