/** Cellule rupture — Le Régulateur. Today's and tomorrow's deliveries that cannot be served in full: per product, the stock
 *  picture, the supplier call, and each client line with what can be offered and where its call stands (GET /api/shortages,
 *  GET /api/calls). Row → side panel with the call brief; the phone button opens the Voice page on that call. */
import { useMemo, useState, type MouseEvent, type ReactNode } from "react";
import { useNavigate } from "react-router-dom";
import { useQueryClient } from "@tanstack/react-query";
import { PhoneOutgoing, RefreshCw, Siren } from "lucide-react";
import type { CallSummary, Shortage, ShortageLine } from "@kit/shared";
import { fmtDate, fmtQty, todayIso } from "@/lib/format";
import { useUrlState } from "@/lib/url-state";
import {
  CALL_STATUS, CallBriefCard, callContact, callWho, isOpen, regulateur, useCallBrief, useCallQueue, useShortages,
} from "@/features/regulateur/calls";
import {
  Button, DataTable, EmptyState, IconButton, Money, Mono, Page, PageBody, PageHeader, Qty, SidePanel, Skeleton, Stat, StatGrid,
  StatusDot, Tabs, toast, type Column,
} from "@/ui";

const TABS = [{ id: "", label: "À traiter" }, { id: "done", label: "Réglés" }, { id: "all", label: "Tout" }] as const;
type Tab = (typeof TABS)[number]["id"];

const hourWord = (hhmm?: string) => { if (!hhmm) return ""; const [h, m] = hhmm.split(":"); return `${Number(h)} h${m === "00" ? "" : ` ${m}`}`; };
const plusDays = (iso: string, n: number) => { const d = new Date(`${iso}T12:00:00`); d.setDate(d.getDate() + n); return d.toISOString().slice(0, 10); };
/** « Aujourd'hui », « Demain », else the short date used everywhere in the ERP. */
const dayWord = (iso: string | undefined, today: string) => (!iso ? "—" : iso === today ? "Aujourd'hui" : iso === plusDays(today, 1) ? "Demain" : fmtDate(iso));
const isDone = (l: ShortageLine) => l.state !== "to_call";

export default function ShortagesPage() {
  const navigate = useNavigate();
  const qc = useQueryClient();
  const [tabParam, setTab] = useUrlState("tab");
  const tab = (TABS.some((t) => t.id === tabParam) ? tabParam : "") as Tab;
  const [sel, setSel] = useUrlState("c", "", { keepPage: true });
  const [busy, setBusy] = useState(false);
  const shortages = useShortages();
  const queue = useCallQueue();
  const brief = useCallBrief(sel);
  const today = todayIso();

  const list = useMemo(() => shortages.data ?? [], [shortages.data]);
  const calls = useMemo(() => (queue.data ?? []).filter((c) => c.status !== "cancelled"), [queue.data]);
  const open = calls.filter((c) => isOpen(c.status));
  const done = calls.filter((c) => c.status === "done");
  const next = open[0];
  const exposed = list.reduce((sum, s) => sum + Math.max(s.gap, 0) * s.price, 0);
  // A remainder already agreed on a call is a new order: it is shown on the line it comes from, not as a line of its own.
  const lines = list.flatMap((s) => s.lines.filter((l) => !l.committed));
  const counts: Record<Tab, number> = { "": lines.filter((l) => !isDone(l)).length, done: lines.filter(isDone).length, all: lines.length };
  const dial = (id: string) => navigate(`/voice?call=${id}`);
  const select = (id: string) => setSel(id === sel ? "" : id);

  const visible = list
    .map((s) => ({ s, rows: s.lines.filter((l) => !l.committed && (tab === "all" ? true : tab === "done" ? isDone(l) : !isDone(l))) }))
    .filter(({ s, rows }) => rows.length > 0 || (tab === "" && s.calls.some((c) => c.kind === "supplier" && isOpen(c.status))));

  async function plan() {
    setBusy(true);
    try {
      await regulateur("POST", "/shortages/plan");
      await qc.invalidateQueries({ queryKey: ["regulateur"] });
      toast.success("File d'appels recalculée");
    } catch { /* toasted */ } finally { setBusy(false); }
  }

  return (
    <Page>
      <PageHeader
        title="Cellule rupture"
        tabs={<Tabs<Tab> value={tab} onChange={setTab} items={TABS.map((t) => ({ ...t, count: shortages.data ? counts[t.id] : undefined }))} />}
        actions={
          <>
            <Button size="sm" icon={RefreshCw} loading={busy} onClick={plan}>Recalculer</Button>
            {next ? <Button size="sm" variant="primary" icon={PhoneOutgoing} onClick={() => dial(next.id)}>Appeler {callContact(next) ?? callWho(next)}</Button> : null}
          </>
        }
      />
      <PageBody flush>
        {shortages.isError && !shortages.data ? (
          <EmptyState icon={Siren} title="Cellule rupture indisponible" description="L'API ne répond pas. Vérifiez que le serveur tourne sur le port 4000."
            action={<Button size="sm" onClick={() => shortages.refetch()}>Réessayer</Button>} />
        ) : (
          <>
            <StatGrid>
              <Stat label="Produits en rupture" value={<span className="num">{shortages.data ? list.length : "—"}</span>} tone={list.length ? "destructive" : undefined} />
              <Stat label="Ventes exposées" value={<Money value={shortages.data ? exposed : undefined} compact />} />
              <Stat label="Appels à passer" value={<span className="num">{queue.data ? open.length : "—"}</span>} tone={open.length ? "violet" : undefined} />
              <Stat label="Appels réglés" value={<span className="num">{queue.data ? `${done.length} / ${calls.length}` : "—"}</span>} tone={calls.length && !open.length ? "success" : undefined} />
            </StatGrid>
            {shortages.isLoading ? (
              <div className="flex flex-col gap-3 px-5 py-5"><Skeleton className="h-5 w-64" /><Skeleton className="h-40 w-full" /></div>
            ) : !visible.length ? (
              <EmptyState
                icon={Siren}
                title={!list.length ? "Aucune rupture" : tab === "done" ? "Aucun appel réglé pour l'instant" : "Tout est réglé"}
                description={!list.length ? "Le stock et les arrivages confirmés couvrent les livraisons d'aujourd'hui et de demain." : undefined}
                action={list.length && tab !== "all" ? <Button size="sm" onClick={() => setTab("all")}>Tout afficher</Button> : undefined}
              />
            ) : (
              <div className="flex flex-col gap-9 px-5 py-5">
                {visible.map(({ s, rows }) => <ProductBlock key={s.productId} s={s} rows={rows} today={today} sel={sel} onSelect={select} onDial={dial} />)}
              </div>
            )}
          </>
        )}
      </PageBody>
      {sel ? (
        <SidePanel
          id="shortages"
          title={brief.data ? callWho(brief.data) : "Appel"}
          subtitle={brief.data ? brief.data.shortage.name : undefined}
          onClose={() => setSel("")}
          footer={brief.data && isOpen(brief.data.status)
            ? <Button variant="primary" icon={PhoneOutgoing} onClick={() => dial(sel)}>Appeler {callContact(brief.data) ?? callWho(brief.data)}</Button>
            : undefined}
        >
          {brief.data ? <CallBriefCard call={brief.data} />
            : brief.isError ? <EmptyState compact icon={Siren} title="Appel introuvable" description="La file a été recalculée." />
            : <Skeleton className="h-40 w-full" />}
        </SidePanel>
      ) : null}
    </Page>
  );
}

// ───────── One short product ─────────

function Figure({ label, children }: { label: string; children: ReactNode }) {
  return (
    <div className="flex flex-col gap-0.5">
      <dt className="text-[11px] text-muted-foreground">{label}</dt>
      <dd className="text-[13px] font-medium">{children}</dd>
    </div>
  );
}

function ProductBlock({ s, rows, today, sel, onSelect, onDial }: {
  s: Shortage; rows: ShortageLine[]; today: string; sel: string; onSelect: (id: string) => void; onDial: (id: string) => void;
}) {
  const callOf = useMemo(() => {
    const byOrder = new Map<string, CallSummary>();
    for (const c of s.calls) if (c.kind === "client" && c.orderNumber && c.status !== "cancelled") byOrder.set(c.orderNumber, c);
    return byOrder;
  }, [s.calls]);
  const supplierCall = s.calls.find((c) => c.kind === "supplier" && c.status !== "cancelled");
  const sorted = useMemo(() => [...rows].sort((a, b) => (a.rank ?? 99) - (b.rank ?? 99)), [rows]);
  const stop = (fn: () => void) => (e: MouseEvent) => { e.stopPropagation(); fn(); };
  const expected = s.incoming.reduce((n, p) => n + p.qty, 0);
  const arrival = s.incoming[0];

  const columns = useMemo<Column<ShortageLine>[]>(() => [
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
      id: "delivery", header: "Livraison", width: 200, hideBelow: 820,
      cell: (l) => (
        <span className="flex items-baseline gap-2 whitespace-nowrap">
          <span>{dayWord(l.deliveryDate, today)}</span>
          {l.truckLeft ? <span className="text-[12px] text-warning">camion parti à {hourWord(l.truckLeaves)}</span>
            : l.truckLeaves ? <span className="text-[12px] text-muted-foreground">départ {hourWord(l.truckLeaves)}</span> : null}
        </span>
      ),
    },
    { id: "ordered", header: "Commandé", width: 104, numeric: true, hideBelow: 1040, cell: (l) => <Qty value={l.ordered} unit={s.unit} /> },
    {
      id: "need", header: "Manque", width: 96, numeric: true,
      cell: (l) => (l.state === "settled" ? <span className="text-muted-foreground">—</span> : <Qty value={l.need} unit={s.unit} tone="destructive" className="font-medium" />),
    },
    { id: "offer", header: "Proposition", width: 250, cell: (l) => <Offer l={l} unit={s.unit} today={today} summary={callOf.get(l.number)?.outcome?.summary} /> },
    {
      id: "call", header: "Appel", width: 150,
      cell: (l) => {
        const c = callOf.get(l.number);
        if (!c) return l.state === "served" ? <StatusDot tone="success" label="Servi" /> : <span className="text-muted-foreground">—</span>;
        return <StatusDot tone={CALL_STATUS[c.status].tone} label={CALL_STATUS[c.status].label} />;
      },
    },
    {
      id: "dial", header: "", width: 44, align: "right",
      cell: (l) => {
        const c = callOf.get(l.number);
        return c && isOpen(c.status) ? <IconButton icon={PhoneOutgoing} label={`Appeler ${c.contact ?? c.who}`} size="sm" onClick={stop(() => onDial(c.id))} /> : null;
      },
    },
  ], [callOf, onDial, s.unit, today]);

  const sst = supplierCall ? CALL_STATUS[supplierCall.status] : null;
  return (
    <section className="min-w-0">
      <div className="mb-3 flex flex-wrap items-end gap-x-10 gap-y-3">
        <div className="min-w-[240px] flex-1">
          <h2 className="text-[14px] font-semibold leading-5">{s.name}</h2>
          <p className="mt-0.5 truncate text-[12.5px] text-muted-foreground">
            {s.supplier.name ?? "Fournisseur non renseigné"}
            {arrival ? ` · arrivage ${dayWord(arrival.expectedDate, today).toLowerCase()} à ${hourWord(arrival.expectedTime ?? "04:30")}` : ""}
            {s.draftPurchaseOrders.length ? " · commande à confirmer" : ""}
          </p>
        </div>
        <dl className="flex shrink-0 gap-8">
          <Figure label="À servir"><Qty value={s.demand} unit={s.unit} /></Figure>
          <Figure label="En stock"><Qty value={s.freeNow} unit={s.unit} /></Figure>
          <Figure label="Attendu"><Qty value={expected} unit={s.unit} /></Figure>
          <Figure label="Manque"><Qty value={Math.max(s.gap, 0)} unit={s.unit} tone={s.gap > 0 ? "destructive" : undefined} /></Figure>
        </dl>
        {supplierCall && sst ? (
          <div className="flex shrink-0 items-center gap-3">
            <StatusDot tone={sst.tone} label={`Fournisseur : ${sst.label.toLowerCase()}`} />
            {isOpen(supplierCall.status)
              ? <Button size="sm" icon={PhoneOutgoing} onClick={() => onDial(supplierCall.id)}>Appeler</Button>
              : <Button size="sm" variant="ghost" onClick={() => onSelect(supplierCall.id)}>Voir l'appel</Button>}
          </div>
        ) : null}
      </div>
      {sorted.length ? (
        <DataTable
          columns={columns}
          rows={sorted}
          getRowId={(l) => l.lineId}
          selectedId={sorted.find((l) => callOf.get(l.number)?.id === sel)?.lineId ?? null}
          onRowClick={(l) => { const c = callOf.get(l.number); if (c) onSelect(c.id); }}
          inset
          paginate={false}
        />
      ) : null}
    </section>
  );
}

/** What the agent can offer on this line, or what was agreed once the call is settled. */
function Offer({ l, unit, today, summary }: { l: ShortageLine; unit: string; today: string; summary?: string }) {
  if (l.state === "settled") {
    const text = summary ? summary.charAt(0).toUpperCase() + summary.slice(1) : "Réglé";
    return <span className="block w-[250px] truncate text-secondary-foreground" title={text}>{text}</span>;
  }
  const parts: string[] = [];
  if (l.allocated) parts.push(`${fmtQty(l.allocated, unit)} ${dayWord(l.target ?? l.deliveryDate, today).toLowerCase()}`);
  if (l.later) parts.push(`${fmtQty(l.later.qty, unit)} ${dayWord(l.later.date, today).toLowerCase()}`);
  if (!parts.length) return <span className="text-muted-foreground">Rien de disponible</span>;
  return <span className="block w-[250px] truncate" title={parts.join(" + ")}>{parts.join(" + ")}</span>;
}
