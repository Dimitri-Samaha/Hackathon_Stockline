/** Prévision — « Achats de 6 h ». What to order today and why, per supplier (GET /api/forecast/purchase-sheet), the early
 *  supplier calls added to Le Régulateur's queue (POST /api/forecast/plan), and the regulars who have not ordered yet
 *  (GET /api/forecast/expected-orders). Row → side panel: the reason, the day-by-day projection, who is expected, the call. */
import { useCallback, useMemo, useState } from "react";
import { useNavigate } from "react-router-dom";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { ArrowUpRight, Download, FilePlus2, PhoneOutgoing, TrendingUp, Users } from "lucide-react";
import { API_BASE, ApiRequestError } from "@/lib/api";
import { cn } from "@/lib/cn";
import { fmtDate, fmtNumber, fmtQty, parseDate } from "@/lib/format";
import { useOnActivity } from "@/lib/queries";
import { useUrlState } from "@/lib/url-state";
import {
  Badge, Button, DataTable, DateLabel, EmptyState, KeyValue, Money, Mono, Page, PageBody, PageHeader, Qty, SearchInput, Section, Select, SidePanel,
  Stat, StatGrid, StatusDot, Table, TableFrame, TBody, TD, TH, THead, TR, Tabs, toast, type Column, type Tone,
} from "@/ui";

// ───────── Shapes (apps/backend/app/services/forecast.py) ─────────

interface Day {
  date: string; known: number; forecast: number; demand: number; arrivals: number; expired: number; stockEnd: number; short: number;
  /** Arrived that day but usable only after a truck had left (arrival + one hour on the dock). */
  lateArrivals?: number;
}
interface PoRef {
  purchaseOrderId: string; number: string; qty: number; expectedDate: string; status: string; supplierName: string;
  /** "HH:MM": announced by the supplier or written on the order, else the 04:30 default (timeIsDefault). */
  expectedTime?: string; timeIsDefault?: boolean; usableFrom?: string;
}
interface ExpectedClient { clientId: string; name: string; date: string; expectedQty: number; usualQty: number; times: number; outOf: number }
type LineStatus = "en_rupture" | "appeler" | "commander" | "a_prevoir" | "ok";
interface Line {
  productId: string; sku: string; name: string; shortName: string; unit: string; price: number; onHand: number; missingToday: number;
  supplier: { id?: string; name?: string; leadTimeDays?: number };
  incoming: PoRef[]; draftPurchaseOrders: PoRef[]; days: Day[];
  firstShort: { date: string; qty: number; demand: number; known: number; forecast: number; available: number } | null;
  arrivalIfOrderedToday: string; coverDays: number; coverFrom: string | null; coverUntil: string | null; orderBy: string | null;
  lateShort: number; need: number; proposedQty: number; purchasePrice: number; proposedAmount: number; valueAtRisk: number;
  status: LineStatus; statusLabel: string; reason: string; expectedClients: ExpectedClient[];
  call?: { id: string; status: string; who: string; contact?: string };
}
interface Group {
  supplier: { id?: string; name: string; city?: string; leadTimeDays?: number; minOrderAmount?: number; contact?: string; phone?: string };
  arrivalIfOrderedToday: string; lines: Line[]; proposedAmount: number; valueAtRisk: number; belowMinimum: boolean; urgent: number;
}
interface Sheet {
  today: string; asOf: string; company?: string; method: string; suppliers: Group[];
  totals: { lines: number; toCall: number; toOrderToday: number; later: number; inShortage: number; valueAtRisk: number; proposedAmount: number };
}
interface Regular {
  clientId: string; name: string; contact?: string; phone?: string; salesRep?: string; ordersOn: number; outOf: number;
  usualValue: number; ordered: boolean; orderNumbers?: string[];
}
interface ExpectedOrders { date: string; weekday: string; regulars: number; ordered: number; waiting: number; waitingValue: number; clients: Regular[] }
interface PlanResult { created: number; refreshed: number; cancelled: number; calls: { id: string }[] }

async function call<T>(method: "GET" | "POST", path: string): Promise<T> {
  const res = await fetch(`${API_BASE}${path}`, { method, headers: method === "POST" ? { "x-actor": "user", "x-actor-name": "Moi" } : undefined });
  if (!res.ok) {
    let code = `http_${res.status}`;
    let message = res.statusText || "Erreur";
    try {
      const j = await res.json();
      if (j?.error) ({ code, message } = j.error);
    } catch { /* not JSON */ }
    toast.error(method === "GET" ? "Chargement impossible" : "Action refusée", message);
    throw new ApiRequestError(res.status, code, message);
  }
  return (await res.json()) as T;
}

const STATUS: Record<LineStatus, { label: string; tone: Tone }> = {
  appeler: { label: "À appeler", tone: "destructive" },
  commander: { label: "À commander", tone: "warning" },
  en_rupture: { label: "Cellule rupture", tone: "violet" },
  a_prevoir: { label: "À prévoir", tone: "info" },
  ok: { label: "Couvert", tone: "success" },
};
const CALL_STATUS: Record<string, string> = {
  todo: "à passer", in_progress: "en cours", no_answer: "sans réponse", callback: "à rappeler", escalated: "à valider", done: "fait", cancelled: "annulé",
};
const TABS = [{ id: "", label: "Feuille d'achats" }, { id: "clients", label: "Clients attendus" }] as const;
type Tab = (typeof TABS)[number]["id"];

const dayDiff = (iso: string, today: string) => Math.round((Date.parse(iso) - Date.parse(today)) / 86_400_000);
const frHour = (hhmm: string) => { const [h, m] = hhmm.split(":"); return `${Number(h)} h${m === "00" ? "" : ` ${m}`}`; };
const shortDay = (iso: string) => parseDate(iso).toLocaleDateString("fr-FR", { weekday: "short", day: "numeric" });
/** Decisions further away than this many days are not shown as alerts (same window as the backend sheet). */
const SHEET_WINDOW = 2;
function when(iso: string | null | undefined, today: string): string {
  if (!iso) return "—";
  const d = dayDiff(iso, today);
  return d <= 0 ? "aujourd'hui" : d === 1 ? "demain" : fmtDate(iso);
}

export default function ForecastPage() {
  const navigate = useNavigate();
  const qc = useQueryClient();
  const [tab, setTab] = useUrlState("tab");
  const [sel, setSel] = useUrlState("p", "", { keepPage: true });
  const [busy, setBusy] = useState("");
  const sheet = useQuery({ queryKey: ["forecast", "sheet"], queryFn: () => call<Sheet>("GET", "/forecast/purchase-sheet") });
  const regulars = useQuery({ queryKey: ["forecast", "expected"], queryFn: () => call<ExpectedOrders>("GET", "/forecast/expected-orders"), enabled: tab === "clients" });
  // Any write in the ERP (an order taken by the agent, a purchase order sent during a call) changes the projection.
  useOnActivity(useCallback(() => { void qc.invalidateQueries({ queryKey: ["forecast"] }); }, [qc]));
  const [q, setQ] = useUrlState("q");
  const [status, setStatus] = useUrlState("statut");

  const s = sheet.data;
  const lines = useMemo(() => (s ? s.suppliers.flatMap((g) => g.lines) : []), [s]);
  const selected = sel ? lines.find((l) => l.productId === sel) : undefined;
  const groups = useMemo(() => {
    const needle = q.trim().toLowerCase().normalize("NFD").replace(/[\u0300-\u036f]/g, "");
    const has = (text: string) => text.toLowerCase().normalize("NFD").replace(/[\u0300-\u036f]/g, "").includes(needle);
    return (s?.suppliers ?? [])
      .map((g) => ({ ...g, lines: g.lines.filter((l) => (!status || l.status === status) && (!needle || has(`${l.name} ${l.sku} ${g.supplier.name}`))) }))
      .filter((g) => g.lines.length > 0);
  }, [s, q, status]);
  const calls = lines.filter((l) => l.call && l.call.status !== "cancelled").length;

  async function plan() {
    setBusy("plan");
    try {
      const r = await call<PlanResult>("POST", "/forecast/plan");
      toast.success(
        r.calls.length ? `${r.calls.length} appel${r.calls.length > 1 ? "s" : ""} fournisseur anticipé${r.calls.length > 1 ? "s" : ""} dans la file` : "Aucun appel anticipé nécessaire",
        r.created ? `${r.created} nouveau${r.created > 1 ? "x" : ""}` : undefined,
      );
      await qc.invalidateQueries({ queryKey: ["forecast"] });
    } catch { /* toasted */ } finally { setBusy(""); }
  }
  async function draft(g: Group) {
    if (!g.supplier.id) return;
    setBusy(g.supplier.id);
    try {
      const po = await call<{ id: string; number: string }>("POST", `/forecast/purchase-sheet/${g.supplier.id}/draft`);
      toast.success(`Brouillon ${po.number} créé`, "À relire puis envoyer.");
      navigate(`/purchase-orders/${po.id}`);
    } catch { /* toasted */ } finally { setBusy(""); }
  }

  return (
    <Page>
      <PageHeader
        title="Prévision"
        meta={s ? <span className="text-[12px] text-muted-foreground">Achats de 6 h · {fmtDate(s.today)} · {s.asOf}</span> : null}
        tabs={<Tabs<Tab> value={tab as Tab} onChange={setTab} items={TABS.map((t) => ({ ...t, count: t.id === "" ? s?.totals.lines : regulars.data?.waiting }))} />}
        filters={tab === "clients" ? undefined : (
          <>
            <SearchInput value={q} onChange={setQ} placeholder="Produit, fournisseur…" />
            <Select size="sm" value={status} onChange={setStatus} placeholder="Tous les statuts" className="w-[190px]"
              options={(Object.keys(STATUS) as LineStatus[]).map((k) => ({ value: k, label: STATUS[k].label }))} />
          </>
        )}
        actions={
          <>
            <Button size="sm" icon={Download} onClick={() => window.open(`${API_BASE}/forecast/purchase-sheet.csv`, "_blank")}>Excel</Button>
            <Button size="sm" variant="primary" icon={PhoneOutgoing} loading={busy === "plan"} onClick={plan}>Préparer les appels</Button>
          </>
        }
      />
      <PageBody flush>
        {tab === "clients" ? (
          <Regulars data={regulars.data} loading={regulars.isLoading} onOpen={(id) => navigate(`/clients/${id}`)} />
        ) : sheet.isError && !s ? (
          <EmptyState icon={TrendingUp} title="Prévision indisponible" description="L'API ne répond pas. Vérifiez que le serveur tourne sur le port 4000." action={<Button size="sm" onClick={() => sheet.refetch()}>Réessayer</Button>} />
        ) : (
          <>
            <StatGrid>
              <Stat label="À appeler" value={<span className="num">{s?.totals.toCall ?? "—"}</span>} hint="La commande normale arrive trop tard" tone={s?.totals.toCall ? "destructive" : undefined} />
              <Stat label="À commander aujourd'hui" value={<span className="num">{s?.totals.toOrderToday ?? "—"}</span>} hint="Dernier jour pour éviter la rupture" tone={s?.totals.toOrderToday ? "warning" : undefined} />
              <Stat label="À prévoir sous 2 jours" value={<span className="num">{s?.totals.later ?? "—"}</span>} hint={`${calls} appel${calls > 1 ? "s" : ""} anticipé${calls > 1 ? "s" : ""} dans la file`} />
              <Stat label="Ventes exposées" value={<Money value={s?.totals.valueAtRisk} compact />} hint={s ? `Achats proposés : ${Math.round(s.totals.proposedAmount).toLocaleString("fr-FR")} €` : undefined} />
            </StatGrid>
            <div className="flex flex-col gap-9 px-5 py-5">
              {s && groups.length ? <Legend method={s.method} /> : null}
              {s && !s.suppliers.length ? <EmptyState icon={TrendingUp} title="Rien à commander" description="Stock et arrivages couvrent la demande connue et prévue." /> : null}
              {s && s.suppliers.length && !groups.length ? (
                <EmptyState icon={TrendingUp} title="Aucune ligne ne correspond" description="Modifiez la recherche ou le statut."
                  action={<Button size="sm" onClick={() => { setQ(""); setStatus(""); }}>Tout afficher</Button>} />
              ) : null}
              {groups.map((g) => (
                <SupplierBlock key={g.supplier.id ?? g.supplier.name} g={g} today={s!.today} sel={sel} onSelect={(id) => setSel(id === sel ? "" : id)}
                  busy={busy === g.supplier.id} onDraft={() => draft(g)} />
              ))}
              {sheet.isLoading ? <DataTable<Line> columns={[]} rows={undefined} loading getRowId={(l) => l.productId} inset paginate={false} /> : null}
            </div>
          </>
        )}
      </PageBody>
      {selected && s ? <LinePanel line={selected} today={s.today} onClose={() => setSel("")} /> : null}
    </Page>
  );
}

/** What the seven squares of a line mean. The calculation method is one hover away, not a paragraph on the page. */
function Legend({ method }: { method: string }) {
  const item = (cls: string, label: string) => (
    <span className="flex items-center gap-1.5"><span className={cn("h-3 w-3 rounded-[2px]", cls)} />{label}</span>
  );
  return (
    <div className="-mb-3 flex flex-wrap items-center gap-x-4 gap-y-1 text-[11.5px] text-muted-foreground">
      <span className="font-medium text-secondary-foreground">7 jours</span>
      {item("bg-destructive", "manque")}
      {item("bg-warning", "presque vide")}
      {item("bg-success/70", "couvert")}
      {item("bg-muted-foreground/25", "pas de vente")}
      {item("border border-muted-foreground/40", "à commander plus tard")}
      {item("bg-success/70 ring-1 ring-info ring-offset-1 ring-offset-background", "arrivage")}
      <span className="ml-auto cursor-help underline decoration-dotted underline-offset-2" title={method}>Méthode de calcul</span>
    </div>
  );
}

// ───────── One supplier ─────────

function SupplierBlock({ g, today, sel, onSelect, busy, onDraft }: {
  g: Group; today: string; sel: string; onSelect: (id: string) => void; busy: boolean; onDraft: () => void;
}) {
  const columns = useMemo<Column<Line>[]>(() => [
    {
      id: "product", header: "Produit",
      cell: (l) => (
        <span className="flex min-w-0 items-center gap-2">
          <span className="truncate font-medium">{l.name}</span>
          <Mono className="text-muted-foreground">{l.sku}</Mono>
        </span>
      ),
    },
    { id: "stock", header: "Stock", width: 96, hideBelow: 760, numeric: true, cell: (l) => <Qty value={l.onHand} unit={l.unit} tone={l.onHand <= 0 ? "destructive" : undefined} /> },
    { id: "days", header: "7 jours", width: 150, hideBelow: 1100, cell: (l) => <DayStrip days={l.days} unit={l.unit} today={today} lead={l.supplier.leadTimeDays ?? 1} /> },
    {
      id: "short", header: "Rupture prévue", width: 180,
      cell: (l) => l.firstShort ? (
        <span className="flex items-center gap-2 whitespace-nowrap">
          <span className="inline-block first-letter:uppercase">{when(l.firstShort.date, today)}</span>
          <Qty value={-l.firstShort.qty} unit={l.unit} tone="destructive" />
        </span>
      ) : <span className="text-muted-foreground">—</span>,
    },
    { id: "orderBy", header: "Échéance", width: 120, cell: (l) => <span className={cn("inline-block first-letter:uppercase", l.orderBy && l.orderBy <= today && "font-medium")}>{when(l.orderBy, today)}</span> },
    {
      id: "proposed", header: "Proposé", width: 170, hideBelow: 900, numeric: true,
      cell: (l) => l.draftPurchaseOrders.length ? <Badge tone="warning">Brouillon {l.draftPurchaseOrders[0].number.slice(-3)} à confirmer</Badge>
        : l.proposedQty ? <span className="flex items-center justify-end gap-2"><Qty value={l.proposedQty} unit={l.unit} className="font-medium" /><Money value={l.proposedAmount} tone="muted" /></span>
        : <span className="text-muted-foreground">—</span>,
    },
    {
      id: "status", header: "Statut", width: 190,
      cell: (l) => (
        <span className="flex items-center gap-2">
          <StatusDot tone={STATUS[l.status].tone} label={STATUS[l.status].label} />
          {l.call && l.call.status !== "cancelled" ? <Badge tone="violet">Appel {CALL_STATUS[l.call.status] ?? l.call.status}</Badge> : null}
        </span>
      ),
    },
  ], [today]);

  const s = g.supplier;
  return (
    <section className="min-w-0">
      {/* Same block header as the Cellule rupture: name, one line of context, actions on the right. */}
      <div className="mb-3 flex flex-wrap items-end gap-x-6 gap-y-2">
        <div className="min-w-[240px] flex-1">
          <h2 className="text-[14px] font-semibold leading-5">{s.name}</h2>
          <p className="mt-0.5 truncate text-[12.5px] text-muted-foreground">
            Délai J+{s.leadTimeDays ?? "?"} · commandé aujourd'hui, livré {when(g.arrivalIfOrderedToday, today)}
            {s.contact ? ` · ${s.contact}${s.phone ? ` ${s.phone}` : ""}` : ""}
          </p>
        </div>
        <div className="flex shrink-0 items-center gap-3">
          {g.belowMinimum ? <StatusDot tone="warning" label="Sous le minimum de commande" /> : null}
          <Button size="sm" icon={FilePlus2} loading={busy} disabled={g.proposedAmount <= 0} onClick={onDraft}>Créer le brouillon</Button>
        </div>
      </div>
      <DataTable columns={columns} rows={g.lines} getRowId={(l) => l.productId} selectedId={sel || null} onRowClick={(l) => onSelect(l.productId)} inset paginate={false} />
    </section>
  );
}

/** Seven squares, tomorrow first: red = shortage to act on now, amber = nearly empty, green = covered, grey = nothing to serve,
 *  hollow = a shortage that a normal order placed later still prevents; ringed = an arrival. */
function DayStrip({ days, unit, today, lead }: { days: Day[]; unit: string; today: string; lead: number }) {
  return (
    <span className="flex items-center gap-[3px]">
      {days.slice(1, 8).map((d) => {
        const later = d.short > 0 && dayDiff(d.date, today) - lead > SHEET_WINDOW;
        const tone = later ? "border border-muted-foreground/40" : d.short > 0 ? "bg-destructive" : d.demand <= 0 ? "bg-muted-foreground/25"
          : d.stockEnd < d.demand * 0.25 ? "bg-warning" : "bg-success/70";
        const state = later ? `à commander avant ${fmtDate(new Date(Date.parse(d.date) - lead * 86_400_000).toISOString().slice(0, 10))}`
          : d.short > 0 ? `manque ${fmtQty(d.short, unit)}` : `reste ${fmtQty(d.stockEnd, unit)}`;
        const title = `${fmtDate(d.date)} · à servir ${fmtQty(d.demand, unit)}${d.arrivals ? ` · arrivage ${fmtQty(d.arrivals, unit)}` : ""} · ${state}`;
        return <span key={d.date} title={title} className={cn("h-3.5 w-3.5 rounded-[2px]", tone, d.arrivals > 0 && "ring-1 ring-info ring-offset-1 ring-offset-background")} />;
      })}
    </span>
  );
}

// ───────── Side panel: one product ─────────

function LinePanel({ line: l, today, onClose }: { line: Line; today: string; onClose: () => void }) {
  const navigate = useNavigate();
  const st = STATUS[l.status];
  const pos = [...l.incoming, ...l.draftPurchaseOrders];
  return (
    <SidePanel
      id="forecast"
      title={l.name}
      subtitle={<span className="font-mono">{l.sku}</span>}
      onClose={onClose}
      actions={<Button size="sm" variant="ghost" iconRight={ArrowUpRight} onClick={() => navigate(`/products/${l.productId}`)}>Fiche</Button>}
      footer={l.call && l.call.status !== "cancelled" && l.call.status !== "done"
        ? <Button variant="primary" icon={PhoneOutgoing} onClick={() => navigate(`/voice?call=${l.call!.id}`)}>Appeler {l.call.contact ?? l.call.who}</Button>
        : undefined}
    >
      <div className="flex flex-col gap-6">
        <Section title="Pourquoi">
          <p className="text-[13px] leading-relaxed text-foreground">{l.reason}</p>
        </Section>
        <Section title="Décision">
          <KeyValue
            labelWidth={150}
            items={[
              { label: "Statut", value: <StatusDot tone={st.tone} label={st.label} /> },
              { label: "Fournisseur", value: `${l.supplier.name ?? "—"} · J+${l.supplier.leadTimeDays ?? "?"}` },
              { label: "À commander", value: <span className="inline-block first-letter:uppercase">{when(l.orderBy, today)}</span> },
              { label: "Quantité proposée", value: l.proposedQty ? <span className="flex items-center gap-2"><Qty value={l.proposedQty} unit={l.unit} className="font-medium" /><Money value={l.proposedAmount} tone="muted" /></span> : "—" },
              ...(l.coverFrom && l.coverUntil ? [{ label: "Couvre", value: `${fmtDate(l.coverFrom)} → ${fmtDate(l.coverUntil)} (${l.coverDays} j, marge 10 %)` }] : []),
              { label: "Ventes exposées", value: <Money value={l.valueAtRisk} /> },
            ]}
          />
        </Section>
        <Section title={`Projection · ${l.unit === "piece" ? "pièces" : l.unit}`}>
          <TableFrame>
            <Table>
              <THead>
                <TR>
                  <TH className="px-2">Jour</TH><TH align="right" className="px-2">Commandé</TH><TH align="right" className="px-2">Prévu</TH>
                  <TH align="right" className="px-2">Arrivage</TH><TH align="right" className="px-2">Reste</TH><TH align="right" className="px-2">Manque</TH>
                </TR>
              </THead>
              <TBody>
                {l.days.slice(0, 8).map((d, i) => (
                  <TR key={d.date}>
                    <TD className="whitespace-nowrap px-2">{i === 0 ? "aujourd'hui" : shortDay(d.date)}</TD>
                    <TD numeric muted={!d.known} className="px-2">{d.known ? fmtNumber(d.known) : "—"}</TD>
                    <TD numeric muted={!d.forecast} className="px-2">{d.forecast ? fmtNumber(d.forecast) : "—"}</TD>
                    <TD numeric muted={!d.arrivals} className={cn("px-2", d.lateArrivals ? "text-warning" : d.arrivals ? "text-info" : undefined)}
                      title={d.lateArrivals ? `${fmtQty(d.lateArrivals, l.unit)} chargeables seulement après le départ d'un camion` : undefined}>
                      {d.arrivals ? `${fmtNumber(d.arrivals)}${d.lateArrivals ? " *" : ""}` : "—"}
                    </TD>
                    <TD numeric className="px-2">{fmtNumber(d.stockEnd)}</TD>
                    <TD numeric muted={!d.short} className={cn("px-2", d.short ? "font-medium text-destructive" : undefined)}>{d.short ? fmtNumber(d.short) : "—"}</TD>
                  </TR>
                ))}
              </TBody>
            </Table>
          </TableFrame>
          {l.days.slice(0, 8).some((d) => d.lateArrivals) ? (
            <p className="mt-1.5 text-[12px] text-muted-foreground">* Arrivage chargeable seulement après le départ d'un camion (heure d'arrivée + 1 h à quai).</p>
          ) : null}
        </Section>
        {l.expectedClients.length ? (
          <Section title={`Clients attendus · ${l.firstShort ? fmtDate(l.firstShort.date) : ""}`} count={l.expectedClients.length}>
            <div className="flex flex-col">
              {l.expectedClients.map((c) => (
                <button key={c.clientId} type="button" onClick={() => navigate(`/clients/${c.clientId}`)}
                  className="flex items-center justify-between gap-3 border-b border-border py-1.5 text-left text-[13px] last:border-b-0 hover:bg-muted/50">
                  <span className="min-w-0 truncate">{c.name}</span>
                  <span className="flex shrink-0 items-center gap-3 text-muted-foreground">
                    <span className="num">{c.times} fois sur {c.outOf}</span>
                    <Qty value={c.usualQty} unit={l.unit} className="text-foreground" />
                  </span>
                </button>
              ))}
            </div>
          </Section>
        ) : null}
        {pos.length ? (
          <Section title="Achats en cours" count={pos.length}>
            <div className="flex flex-col">
              {pos.map((p) => (
                <button key={p.purchaseOrderId + p.number} type="button" onClick={() => navigate(`/purchase-orders/${p.purchaseOrderId}`)}
                  className="flex items-center justify-between gap-3 border-b border-border py-1.5 text-left text-[13px] last:border-b-0 hover:bg-muted/50">
                  <span className="flex items-center gap-2"><Mono>{p.number}</Mono>{p.status === "draft" ? <Badge tone="warning">Brouillon</Badge> : null}</span>
                  <span className="flex items-center gap-3 text-muted-foreground">
                    <DateLabel date={p.expectedDate} />
                    {p.expectedTime ? (p.timeIsDefault ? <span className="num">{frHour(p.expectedTime)}</span> : <Badge tone="info">{frHour(p.expectedTime)} annoncé</Badge>) : null}
                    <Qty value={p.qty} unit={l.unit} className="text-foreground" />
                  </span>
                </button>
              ))}
            </div>
          </Section>
        ) : null}
        {l.call ? (
          <Section title="Appel anticipé">
            <KeyValue labelWidth={150} items={[{ label: "Qui", value: l.call.contact ? `${l.call.contact} · ${l.call.who}` : l.call.who }, { label: "État", value: CALL_STATUS[l.call.status] ?? l.call.status }]} />
          </Section>
        ) : null}
      </div>
    </SidePanel>
  );
}

// ───────── Tab: the regulars of tomorrow ─────────

function Regulars({ data, loading, onOpen }: { data?: ExpectedOrders; loading: boolean; onOpen: (clientId: string) => void }) {
  const columns = useMemo<Column<Regular>[]>(() => [
    { id: "name", header: "Client", sortValue: (r) => r.name, cell: (r) => <span className="truncate font-medium">{r.name}</span> },
    { id: "contact", header: "Contact", width: 220, hideBelow: 1100, muted: true, cell: (r) => (r.contact ? `${r.contact}${r.phone ? ` · ${r.phone}` : ""}` : "—") },
    { id: "rep", header: "Commercial", width: 150, hideBelow: 1000, muted: true, cell: (r) => r.salesRep ?? "—" },
    { id: "habit", header: "Habitude", width: 120, sortValue: (r) => r.ordersOn, cell: (r) => <span className="num">{r.ordersOn} fois sur {r.outOf}</span> },
    { id: "value", header: "Panier habituel", width: 140, numeric: true, sortValue: (r) => r.usualValue, cell: (r) => <Money value={r.usualValue} /> },
    {
      id: "state", header: "Commande", width: 190, sortValue: (r) => (r.ordered ? 1 : 0),
      cell: (r) => r.ordered ? <StatusDot tone="success" label={r.orderNumbers?.[0] ?? "Reçue"} /> : <StatusDot tone="warning" label="Pas encore commandé" />,
    },
  ], []);
  return (
    <>
      <StatGrid>
        <Stat icon={Users} label="Habitués attendus" value={<span className="num">{data?.regulars ?? "—"}</span>} hint={data ? `Livraison ${fmtDate(data.date)}` : undefined} />
        <Stat label="Commande reçue" value={<span className="num">{data?.ordered ?? "—"}</span>} tone={data?.ordered ? "success" : undefined} />
        <Stat label="Pas encore commandé" value={<span className="num">{data?.waiting ?? "—"}</span>} tone={data?.waiting ? "warning" : undefined} hint="À relancer avant la clôture de 16 h" />
        <Stat label="Paniers habituels en attente" value={<Money value={data?.waitingValue} compact />} />
      </StatGrid>
      <DataTable
        columns={columns} rows={data?.clients} loading={loading} getRowId={(r) => r.clientId} onRowClick={(r) => onOpen(r.clientId)} paginate={false}
        footer={data ? `Un habitué a commandé au moins 5 des 6 derniers ${data.weekday}s.` : undefined}
        empty={<EmptyState icon={Users} title="Aucun habitué attendu" description="Personne ne commande régulièrement pour ce jour de livraison." />}
      />
    </>
  );
}
