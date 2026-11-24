/** Fiche relation — the tab shown on a client page and on a supplier page.
 *  Top: the three or four things to know before picking up, then six figures from the ERP. Below: one card per section
 *  (how to talk to him, what matters, what annoys him, negotiating…), each with its own icon and colour. A small mark in
 *  front of every line says where it comes from: learned from a call (the sentence that was said is shown under it),
 *  computed from the ERP (the numbers behind it), or written by the house. The filter above the cards keeps one origin.
 *  On the right: the recorded calls and what each one changed. Refreshes by itself when the analyst updates the fiche.
 *  API: FICHES.md (GET /api/fiches/{type}/{id}, /api/call-records, POST /ai/fiches/…/history, POST /ai/call-records/…/analyse). */
import { useCallback, useState, type ReactNode } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import {
  BookOpenCheck, Calculator, CalendarCheck, ChevronDown, ChevronRight, ExternalLink, Heart, History, MessageCircle, PhoneCall, PhoneIncoming,
  PhoneOutgoing, Plus, Scale, ShieldAlert, Sparkles, StickyNote, ThumbsDown, TrendingUp, UserRound, X, type LucideIcon,
} from "lucide-react";
import type {
  CallMood, CallRecord, CallRecordSummary, Fiche, FicheApplyResult, FicheChangelogEntry, FicheItem, FicheOrigin, FicheSectionId, PartyType,
} from "@kit/shared";
import { AI_BASE, API_BASE, ApiRequestError } from "@/lib/api";
import { cn } from "@/lib/cn";
import { fmtDateTime, fmtRelative, fmtTime } from "@/lib/format";
import { useOnActivity } from "@/lib/queries";
import { CallSheetCard } from "./call-sheet";
import {
  Badge, Button, EmptyState, Field, IconButton, Input, SECTION_LABEL, Section, Segmented, Select, SidePanel, Skeleton, Stat, StatGrid,
  Textarea, toast, type Tone,
} from "@/ui";

async function call<T>(base: string, method: "GET" | "POST" | "DELETE", path: string, body?: unknown): Promise<T> {
  const res = await fetch(`${base}${path}`, {
    method,
    headers: { ...(body !== undefined ? { "content-type": "application/json" } : {}), ...(method !== "GET" ? { "x-actor": "user", "x-actor-name": "Moi" } : {}) },
    body: body !== undefined ? JSON.stringify(body) : undefined,
  });
  if (!res.ok) {
    let code = `http_${res.status}`;
    let message = res.statusText || "Erreur";
    try {
      const j = await res.json();
      if (j?.error) ({ code, message } = j.error);
    } catch { /* not JSON */ }
    if (method !== "GET") toast.error("Action refusée", message);
    throw new ApiRequestError(res.status, code, message);
  }
  return (await res.json()) as T;
}

/** The fiche of one client or supplier; refetched when anything is written about him (a call recorded, the fiche updated). */
export function useFiche(type: PartyType, id: string) {
  const qc = useQueryClient();
  useOnActivity(useCallback((ev) => { if (ev.entityId === id) void qc.invalidateQueries({ queryKey: ["fiche", type, id] }); }, [qc, type, id]));
  return useQuery({ queryKey: ["fiche", type, id], queryFn: () => call<Fiche>(API_BASE, "GET", `/fiches/${type}/${id}`), enabled: !!id });
}

/** Tinted icon box / coloured text per tone (literal class names: Tailwind only keeps what it can read). */
export const TINT: Record<Tone, string> = {
  info: "bg-info/10 text-info", success: "bg-success/10 text-success", warning: "bg-warning/10 text-warning", destructive: "bg-destructive/10 text-destructive",
  violet: "bg-violet/10 text-violet", muted: "bg-muted text-muted-foreground", foreground: "bg-muted text-foreground",
};
export const TEXT: Record<Tone, string> = {
  info: "text-info", success: "text-success", warning: "text-warning", destructive: "text-destructive", violet: "text-violet",
  muted: "text-muted-foreground", foreground: "text-foreground",
};

/** One look per section: the same icon and colour on the fiche, in the essentials and in the coach band (features/fiche/coach.tsx). */
export const SECTION: Record<FicheSectionId, { label: string; short: string; icon: LucideIcon; tone: Tone }> = {
  talk: { label: "Comment lui parler", short: "Ton", icon: MessageCircle, tone: "info" },
  values: { label: "Ce qui compte pour lui", short: "Ce qui compte", icon: Heart, tone: "success" },
  irritants: { label: "Ce qui l'agace", short: "À éviter", icon: ThumbsDown, tone: "warning" },
  negotiation: { label: "Négocier", short: "Négocier", icon: Scale, tone: "violet" },
  commitments: { label: "Engagements en cours", short: "En cours", icon: CalendarCheck, tone: "foreground" },
  opportunities: { label: "Opportunités", short: "Opportunité", icon: TrendingUp, tone: "success" },
  risks: { label: "Vigilance", short: "Vigilance", icon: ShieldAlert, tone: "destructive" },
};

/** Where a line comes from, reduced to three families the eye can tell apart. */
type Family = "learned" | "computed" | "notes";
const familyOf = (o: FicheOrigin): Family => (o === "computed" ? "computed" : o === "context" ? "notes" : "learned");
const ORIGIN: Record<FicheOrigin, { icon: LucideIcon; cls: string; title: string }> = {
  call: { icon: PhoneCall, cls: "text-violet", title: "Appris pendant un appel : la phrase citée a été dite, l'ERP l'a vérifiée" },
  history: { icon: History, cls: "text-violet", title: "Lu dans l'historique de la relation" },
  manual: { icon: UserRound, cls: "text-violet", title: "Ajouté à la main par l'équipe" },
  computed: { icon: Calculator, cls: "text-info", title: "Calculé depuis l'ERP à chaque ouverture, sans modèle" },
  context: { icon: StickyNote, cls: "text-muted-foreground/70", title: "Notes de la maison (contexte, CRM)" },
};
const FAMILY: Record<Family, { label: string; icon: LucideIcon; cls: string }> = {
  learned: { label: "Appris des appels", icon: PhoneCall, cls: "text-violet" },
  computed: { label: "Calculé depuis l'ERP", icon: Calculator, cls: "text-info" },
  notes: { label: "Notes de la maison", icon: StickyNote, cls: "text-muted-foreground/70" },
};
const MOOD: Record<CallMood, { label: string; tone: Tone }> = {
  satisfied: { label: "Satisfait", tone: "success" },
  neutral: { label: "Neutre", tone: "muted" },
  irritated: { label: "Agacé", tone: "warning" },
  angry: { label: "En colère", tone: "destructive" },
};
const SECTION_OPTIONS = (Object.keys(SECTION) as FicheSectionId[]).map((id) => ({ value: id, label: SECTION[id].label }));
const RANK: Record<Family, number> = { learned: 0, computed: 1, notes: 2 };
const SHOWN = 5; // lines of a section visible before « Afficher les autres »

/** The line to put forward for a section: something learned if there is any, else a computed lever, else the first note. */
function lead(f: Fiche, section: FicheSectionId): FicheItem | undefined {
  const items = f.sections.find((s) => s.id === section)?.items ?? [];
  return [...items].sort((a, b) => RANK[familyOf(a.origin)] - RANK[familyOf(b.origin)])[0];
}

/** The three or four things to know before picking up, one column each. Shared with the coach band of the Voice page. */
export function Essentials({ f, compact, narrow }: { f: Fiche; compact?: boolean; narrow?: boolean }) {
  const picks = (["commitments", "talk", "irritants", "negotiation"] as FicheSectionId[])
    .map((id) => ({ id, item: lead(f, id) }))
    .filter((p): p is { id: FicheSectionId; item: FicheItem } => !!p.item);
  if (!picks.length) return null;
  return (
    <div className={cn("grid grid-cols-1 gap-x-6 gap-y-2.5", narrow ? "sm:grid-cols-2" : cn("md:grid-cols-2", picks.length >= 4 ? "xl:grid-cols-4" : "xl:grid-cols-3"))}>
      {picks.map(({ id, item }) => {
        const s = SECTION[id];
        return (
          <div key={id} className="min-w-0">
            <div className={cn("mb-0.5 flex items-center gap-1.5 text-[10.5px] font-semibold uppercase tracking-[.08em]", TEXT[s.tone])}>
              <s.icon size={12} strokeWidth={2} />{s.short}
            </div>
            <div title={item.text} className={cn("text-[13px] leading-[19px]", compact ? "line-clamp-2" : "line-clamp-3")}>{item.text}</div>
          </div>
        );
      })}
    </div>
  );
}

export function FicheTab({ type, id }: { type: PartyType; id: string }) {
  const qc = useQueryClient();
  const { data: f, isLoading, isError, refetch } = useFiche(type, id);
  const [importing, setImporting] = useState(false);
  const [openRecord, setOpenRecord] = useState<string | null>(null);
  const [busy, setBusy] = useState<string | null>(null);
  const [filter, setFilter] = useState<"all" | Family>("all");
  const refresh = () => qc.invalidateQueries({ queryKey: ["fiche", type, id] });

  async function readHistory() {
    setBusy("history");
    try {
      const r = await call<Partial<FicheApplyResult> & { skipped?: string }>(AI_BASE, "POST", `/fiches/${type}/${id}/history`);
      if (r.skipped) toast.warning("Historique non lu", r.skipped);
      else toast.success("Historique lu", `${r.entry?.added.length ?? 0} ligne(s) ajoutée(s), ${r.entry?.rejected.length ?? 0} refusée(s) faute de citation.`);
      await refresh();
    } catch { /* toasted */ } finally { setBusy(null); }
  }
  async function analyse(recordId: string) {
    setBusy(recordId);
    try {
      const r = await call<Partial<FicheApplyResult> & { skipped?: string; error?: string }>(AI_BASE, "POST", `/call-records/${recordId}/analyse`);
      if (r.error) toast.error("Analyse impossible", r.error);
      else if (r.skipped) toast.warning("Appel non analysé", r.skipped);
      else toast.success("Fiche mise à jour", `${r.entry?.added.length ?? 0} appris, ${r.entry?.reinforced.length ?? 0} confirmé(s).`);
      await refresh();
    } catch { /* toasted */ } finally { setBusy(null); }
  }
  async function retire(item: FicheItem) {
    try {
      await call(API_BASE, "DELETE", `/fiches/${type}/${id}/insights/${encodeURIComponent(item.id)}`);
      await refresh();
    } catch { /* toasted */ }
  }

  if (isLoading) return <div className="flex flex-col gap-3 px-5 py-5">{Array.from({ length: 8 }).map((_, i) => <Skeleton key={i} className="h-6 w-full" />)}</div>;
  if (isError || !f) return <EmptyState icon={BookOpenCheck} title="Fiche indisponible" description="L'API ne répond pas." action={<Button size="sm" onClick={() => refetch()}>Réessayer</Button>} />;

  const fresh = (i: FicheItem) => !!f.updatedAt && i.lastSeenAt === f.updatedAt && familyOf(i.origin) === "learned";
  const all = f.sections.flatMap((s) => s.items);
  const count = (fam: Family) => all.filter((i) => familyOf(i.origin) === fam).length;
  const sections = f.sections
    .map((s) => ({ ...s, items: s.items.filter((i) => filter === "all" || familyOf(i.origin) === filter).sort((a, b) => RANK[familyOf(a.origin)] - RANK[familyOf(b.origin)]) }))
    .filter((s) => s.items.length > 0);
  const plural = (n: number, one: string, many: string) => `${n} ${n > 1 ? many : one}`;

  return (
    <>
      <div className="border-b border-border px-5 py-4">
        <div className="mb-3 flex flex-wrap items-center gap-2">
          <h2 className={SECTION_LABEL}>À savoir avant de décrocher</h2>
          <span className="text-[11.5px] text-muted-foreground">
            {plural(f.basis.calls, "appel enregistré", "appels enregistrés")} · {plural(f.basis.learned, "ligne apprise", "lignes apprises")}
            {f.updatedAt ? ` · mise à jour ${fmtRelative(f.updatedAt)}` : ""}
          </span>
          <div className="ml-auto flex items-center gap-1.5">
            {!f.historyPassAt ? <Button size="sm" icon={Sparkles} loading={busy === "history"} onClick={readHistory}>Lire l'historique</Button> : null}
            <Button size="sm" icon={Plus} onClick={() => setImporting(true)}>Ajouter un appel</Button>
          </div>
        </div>
        {f.briefSource === "call" ? (
          <div className="mb-3.5 border-l-2 border-l-violet pl-3">
            <div className="mb-0.5 flex items-center gap-1.5 text-[10.5px] font-semibold uppercase tracking-[.08em] text-violet"><PhoneCall size={12} strokeWidth={2} />Depuis le dernier appel</div>
            <p className="max-w-[980px] text-[14px] font-medium leading-[21px]">{f.brief}</p>
          </div>
        ) : null}
        <Essentials f={f} />
      </div>

      <StatGrid className="md:grid-cols-6">
        {f.kpis.map((k) => <Stat key={k.label} label={k.label} value={k.value} hint={k.hint} tone={k.tone} />)}
      </StatGrid>

      <div className="grid grid-cols-1 gap-8 px-5 py-5 xl:grid-cols-[minmax(0,1fr)_340px]">
        <div className="flex min-w-0 flex-col gap-4">
          <div className="flex flex-wrap items-center gap-x-4 gap-y-2">
            <Segmented value={filter} onChange={setFilter} options={[
              { id: "all", label: `Tout (${all.length})` },
              { id: "learned", label: `Appris (${count("learned")})` },
              { id: "computed", label: `Calculé (${count("computed")})` },
              { id: "notes", label: `Notes (${count("notes")})` },
            ]} />
            <div className="flex flex-wrap items-center gap-x-3 gap-y-1 text-[11.5px] text-muted-foreground">
              {(Object.keys(FAMILY) as Family[]).map((k) => {
                const m = FAMILY[k];
                return <span key={k} className="inline-flex items-center gap-1"><m.icon size={12} strokeWidth={2} className={m.cls} />{m.label}</span>;
              })}
            </div>
          </div>
          {sections.length ? (
            <div className="grid grid-cols-1 items-start gap-4 2xl:grid-cols-2">
              {sections.map((s) => <SectionCard key={s.id} id={s.id} items={s.items} fresh={fresh} onOpenRecord={setOpenRecord} onRetire={retire} />)}
            </div>
          ) : (
            <p className="rounded-[6px] border border-dashed border-border px-3 py-4 text-[12.5px] text-muted-foreground">
              {filter === "learned" ? "Rien d'appris pour l'instant : la fiche s'enrichit après chaque appel." : "Aucune ligne de ce type."}
            </p>
          )}
          <AddLine type={type} id={id} onAdded={refresh} />
        </div>
        <aside className="flex min-w-0 flex-col gap-7">
          <Section title="Appels enregistrés" count={f.basis.calls}>
            {f.calls.length === 0 ? (
              <p className="text-[12.5px] leading-[18px] text-muted-foreground">Aucun appel pour l'instant. Chaque appel de l'agent vocal est gardé ici et met la fiche à jour ; un appel passé par un commercial s'ajoute avec « Ajouter un appel ».</p>
            ) : (
              <ul className="flex flex-col divide-y divide-border rounded-[6px] border border-border bg-card">
                {f.calls.map((c) => <CallRow key={c.id} c={c} busy={busy === c.id} onOpen={() => setOpenRecord(c.id)} onAnalyse={() => analyse(c.id)} />)}
              </ul>
            )}
          </Section>
          <Section title="Ce qui a changé" count={f.changelog.length || undefined}>
            {f.changelog.length === 0 ? (
              <p className="text-[12.5px] leading-[18px] text-muted-foreground">Rien encore : la fiche part des notes de la maison et des chiffres de l'ERP.</p>
            ) : (
              <ul className="flex flex-col divide-y divide-border rounded-[6px] border border-border bg-card">
                {f.changelog.map((e, n) => <ChangeEntry key={e.version} e={e} open={n === 0} onOpenRecord={setOpenRecord} />)}
              </ul>
            )}
          </Section>
        </aside>
      </div>
      {importing ? <ImportCallPanel type={type} id={id} name={f.name} onClose={() => setImporting(false)} onDone={refresh} /> : null}
      {openRecord ? <RecordPanel id={openRecord} onClose={() => setOpenRecord(null)} /> : null}
    </>
  );
}

/** The fiche in a side panel, for a call in progress: it opens over the page, so the call goes on (leaving the Voice page
 *  closes the line). Read-only: what to know, the figures, every section. « Nouvel onglet » opens the full fiche beside. */
export function FichePanel({ type, id, onClose }: { type: PartyType; id: string; onClose: () => void }) {
  const { data: f, isLoading } = useFiche(type, id);
  const [openRecord, setOpenRecord] = useState<string | null>(null);
  if (openRecord) return <RecordPanel id={openRecord} onClose={() => setOpenRecord(null)} />;
  const sections = (f?.sections ?? [])
    .map((s) => ({ ...s, items: [...s.items].sort((a, b) => RANK[familyOf(a.origin)] - RANK[familyOf(b.origin)]) }))
    .filter((s) => s.items.length > 0);
  return (
    <SidePanel id="fiche-live" title={f?.name ?? "Fiche relation"} subtitle="Fiche relation · l'appel continue" onClose={onClose} width={560}
      actions={
        <a href={`/${type === "client" ? "clients" : "suppliers"}/${id}?tab=fiche`} target="_blank" rel="noreferrer"
          className="mr-1 inline-flex h-[26px] items-center gap-1 rounded-[4px] px-2 text-[12px] text-muted-foreground hover:bg-muted hover:text-foreground">
          <ExternalLink size={13} strokeWidth={1.75} />Nouvel onglet
        </a>
      }>
      {isLoading || !f ? <div className="flex flex-col gap-2">{Array.from({ length: 8 }).map((_, i) => <Skeleton key={i} className="h-7 w-full" />)}</div> : (
        <div className="flex flex-col gap-5">
          {f.briefSource === "call" ? (
            <div className="border-l-2 border-l-violet pl-3">
              <div className="mb-0.5 flex items-center gap-1.5 text-[10.5px] font-semibold uppercase tracking-[.08em] text-violet"><PhoneCall size={12} strokeWidth={2} />Depuis le dernier appel</div>
              <p className="text-[13.5px] font-medium leading-[20px]">{f.brief}</p>
            </div>
          ) : null}
          <Essentials f={f} narrow />
          <dl className="grid grid-cols-3 gap-x-4 gap-y-3 rounded-[6px] border border-border bg-card px-3 py-2.5">
            {f.kpis.map((k) => (
              <div key={k.label} className="min-w-0">
                <dt className="truncate text-[11.5px] text-muted-foreground">{k.label}</dt>
                <dd className={cn("num text-[14px] font-semibold leading-[20px]", k.tone ? TEXT[k.tone] : undefined)}>{k.value}</dd>
                {k.hint ? <dd className="truncate text-[11.5px] text-muted-foreground" title={k.hint}>{k.hint}</dd> : null}
              </div>
            ))}
          </dl>
          {sections.map((s) => <SectionCard key={s.id} id={s.id} items={s.items} fresh={() => false} onOpenRecord={setOpenRecord} />)}
        </div>
      )}
    </SidePanel>
  );
}

function SectionCard({ id, items, fresh, onRetire, onOpenRecord }: {
  id: FicheSectionId; items: FicheItem[]; fresh: (i: FicheItem) => boolean; onRetire?: (i: FicheItem) => void; onOpenRecord: (id: string) => void;
}) {
  const s = SECTION[id];
  const [all, setAll] = useState(false);
  const shown = all ? items : items.slice(0, SHOWN);
  return (
    <section className="min-w-0 rounded-[6px] border border-border bg-card">
      <header className="flex items-center gap-2 border-b border-border px-3 py-2">
        <span className={cn("flex h-6 w-6 shrink-0 items-center justify-center rounded-[4px]", TINT[s.tone])}><s.icon size={14} strokeWidth={1.9} /></span>
        <h3 className="text-[13.5px] font-semibold">{s.label}</h3>
        <span className="num text-[11.5px] text-muted-foreground">{items.length}</span>
      </header>
      <ul className="flex flex-col divide-y divide-border">
        {shown.map((i) => <ItemRow key={i.id} item={i} fresh={fresh(i)} onOpenRecord={onOpenRecord} onRetire={!onRetire || i.origin === "computed" ? undefined : () => onRetire(i)} />)}
      </ul>
      {items.length > SHOWN ? (
        <button type="button" onClick={() => setAll(!all)} className="flex w-full items-center gap-1 border-t border-border px-3 py-1.5 text-[12px] text-muted-foreground hover:bg-muted/50 hover:text-foreground">
          <ChevronDown size={13} className={cn("transition-transform", all && "rotate-180")} />
          {all ? "Réduire" : `Afficher les ${items.length - SHOWN} autres`}
        </button>
      ) : null}
    </section>
  );
}

function ItemRow({ item: i, fresh, onRetire, onOpenRecord }: { item: FicheItem; fresh: boolean; onRetire?: () => void; onOpenRecord: (id: string) => void }) {
  const o = ORIGIN[i.origin] ?? ORIGIN.context;
  const learned = familyOf(i.origin) === "learned";
  const proof = [...(i.evidence ?? [])].reverse().find((e) => e.quote);
  let detail: ReactNode = null;
  if (proof) {
    detail = (
      <>
        <span className="italic">« {proof.quote} »</span>
        {proof.kind === "call" && proof.ref ? <button type="button" onClick={() => onOpenRecord(proof.ref!)} className="ml-1.5 underline underline-offset-2 hover:text-foreground">voir l'appel</button> : null}
      </>
    );
  } else if (i.why) detail = i.why;
  return (
    <li className={cn("group flex items-start gap-2.5 px-3 py-2", fresh && "animate-flash")}>
      <span title={o.title} className={cn("mt-[3px] shrink-0", o.cls)}><o.icon size={13} strokeWidth={2} /></span>
      <div className="min-w-0 flex-1">
        <div className={cn("text-[13px] leading-[19px]", learned && "font-medium")}>{i.text}</div>
        {detail ? <div className="mt-0.5 text-[12px] leading-[17px] text-muted-foreground">{detail}</div> : null}
        {i.previousText ? <div className="mt-0.5 text-[11.5px] text-muted-foreground line-through">{i.previousText}</div> : null}
      </div>
      {fresh ? <Badge tone="violet">nouveau</Badge> : null}
      {(i.seen ?? 1) > 1 ? <span title={`Confirmé ${i.seen} fois`} className="num mt-0.5 shrink-0 text-[11.5px] text-muted-foreground">×{i.seen}</span> : null}
      {onRetire ? <IconButton icon={X} size="sm" label="Retirer de la fiche" className="-my-0.5 opacity-0 focus-visible:opacity-100 group-hover:opacity-100" onClick={onRetire} /> : null}
    </li>
  );
}

function CallRow({ c, busy, onOpen, onAnalyse }: { c: CallRecordSummary; busy: boolean; onOpen: () => void; onAnalyse: () => void }) {
  const Way = c.direction === "outbound" ? PhoneOutgoing : PhoneIncoming;
  const a = c.analysis;
  const learned = a ? a.added + a.revised : 0;
  const title = c.purposeLabel.charAt(0).toUpperCase() + c.purposeLabel.slice(1);
  return (
    <li className="flex flex-col gap-1 px-3 py-2.5">
      <div className="flex items-center gap-1.5">
        <Way size={13} strokeWidth={1.75} className="shrink-0 text-muted-foreground" />
        <button type="button" onClick={onOpen} className="min-w-0 truncate text-[13px] font-medium hover:underline">{title}</button>
        {a?.mood && a.mood !== "neutral" ? <Badge tone={MOOD[a.mood].tone}>{MOOD[a.mood].label}</Badge> : null}
        {c.status === "live" ? <Badge tone="violet">en cours</Badge> : null}
        {learned ? <span className="ml-auto shrink-0 text-[11.5px] font-medium text-violet">+{learned} appris</span> : null}
      </div>
      <div className="text-[11.5px] text-muted-foreground">{fmtDateTime(c.startedAt)} · {c.byAgent ? "agent vocal" : c.agent}</div>
      {a?.summary ? <p className="line-clamp-3 text-[12.5px] leading-[18px] text-secondary-foreground">{a.summary}</p> : null}
      {c.status === "ended" ? <Button size="sm" variant="ghost" icon={Sparkles} loading={busy} className="self-start" onClick={onAnalyse}>Analyser cet appel</Button> : null}
    </li>
  );
}

function ChangeEntry({ e, open: initial, onOpenRecord }: { e: FicheChangelogEntry; open: boolean; onOpenRecord: (id: string) => void }) {
  const [open, setOpen] = useState(initial);
  const rows: { sign: string; tone: string; text: string; sub?: string }[] = [
    ...e.added.map((c) => ({ sign: "+", tone: "text-success", text: c.text ?? "" })),
    ...e.reinforced.map((c) => ({ sign: "✓", tone: "text-info", text: c.text ?? "" })),
    ...e.revised.map((c) => ({ sign: "~", tone: "text-violet", text: c.text ?? "", sub: c.before ? `avant : ${c.before}` : undefined })),
    ...e.retired.map((c) => ({ sign: "−", tone: "text-muted-foreground", text: c.text ?? "", sub: c.reason })),
    ...e.rejected.map((c) => ({ sign: "✗", tone: "text-warning", text: c.text ?? c.id ?? "opération", sub: `refusé : ${c.reason}${c.quote ? ` (« ${c.quote} »)` : ""}` })),
  ];
  const counts = [
    e.added.length ? `+${e.added.length} appris` : "", e.reinforced.length ? `${e.reinforced.length} confirmé${e.reinforced.length > 1 ? "s" : ""}` : "",
    e.revised.length ? `${e.revised.length} revu${e.revised.length > 1 ? "s" : ""}` : "", e.retired.length ? `${e.retired.length} retiré${e.retired.length > 1 ? "s" : ""}` : "",
    e.rejected.length ? `${e.rejected.length} refusé${e.rejected.length > 1 ? "s" : ""}` : "",
  ].filter(Boolean).join(" · ");
  return (
    <li className="px-3 py-2">
      <button type="button" onClick={() => setOpen(!open)} className="flex w-full items-center gap-1.5 text-left">
        <ChevronRight size={13} className={cn("shrink-0 text-muted-foreground transition-transform", open && "rotate-90")} />
        <span className="shrink-0 text-[13px] font-medium">{e.title}</span>
        <span className="min-w-0 truncate text-[11.5px] text-muted-foreground">{counts || "rien de nouveau"}</span>
        <span className="ml-auto shrink-0 text-[11.5px] text-muted-foreground">{fmtRelative(e.at)}</span>
      </button>
      {open ? (
        <div className="mt-1.5 pl-[19px]">
          {rows.length ? (
            <ul className="flex flex-col gap-1">
              {rows.map((r, n) => (
                <li key={n} className="flex gap-1.5 text-[12px] leading-[17px]">
                  <span className={cn("num w-3 shrink-0 text-center font-semibold", r.tone)}>{r.sign}</span>
                  <span className="min-w-0"><span className={r.sign === "✗" || r.sign === "−" ? "text-muted-foreground" : undefined}>{r.text}</span>{r.sub ? <span className="block text-[11.5px] text-muted-foreground">{r.sub}</span> : null}</span>
                </li>
              ))}
            </ul>
          ) : <p className="text-[12px] text-muted-foreground">Rien de durable à retenir.</p>}
          {e.recordId ? <button type="button" onClick={() => onOpenRecord(e.recordId!)} className="mt-1.5 text-[11.5px] text-muted-foreground underline underline-offset-2 hover:text-foreground">voir l'appel</button> : null}
        </div>
      ) : null}
    </li>
  );
}

function AddLine({ type, id, onAdded }: { type: PartyType; id: string; onAdded: () => void }) {
  const [section, setSection] = useState<FicheSectionId>("talk");
  const [text, setText] = useState("");
  const [busy, setBusy] = useState(false);
  async function add() {
    if (text.trim().length < 8) return;
    setBusy(true);
    try {
      await call(API_BASE, "POST", `/fiches/${type}/${id}/insights`, { section, text: text.trim() });
      setText("");
      onAdded();
    } catch { /* toasted */ } finally { setBusy(false); }
  }
  return (
    <Section title="Ajouter ce que vous savez">
      <form className="flex flex-wrap items-center gap-2" onSubmit={(e) => { e.preventDefault(); void add(); }}>
        <Select className="w-[210px]" value={section} onChange={(v) => setSection(v as FicheSectionId)} options={SECTION_OPTIONS} />
        <Input className="min-w-[240px] flex-1" value={text} onChange={(e) => setText(e.target.value)} placeholder="Une phrase utile au prochain appel…" />
        <Button type="submit" icon={Plus} loading={busy} disabled={text.trim().length < 8}>Ajouter</Button>
      </form>
    </Section>
  );
}

/** A call made by a salesperson: paste the transcript (or the notes), it is stored like an agent call, then analysed. */
function ImportCallPanel({ type, id, name, onClose, onDone }: { type: PartyType; id: string; name: string; onClose: () => void; onDone: () => void }) {
  const [agent, setAgent] = useState("");
  const [direction, setDirection] = useState<"outbound" | "inbound">("outbound");
  const [text, setText] = useState("");
  const [busy, setBusy] = useState(false);
  async function save() {
    setBusy(true);
    try {
      const rec = await call<CallRecord>(API_BASE, "POST", "/call-records/import", { partyType: type, partyId: id, direction, text, ...(agent.trim() ? { agent: agent.trim() } : {}) });
      toast.success("Appel enregistré", `${rec.turns.length} prise(s) de parole. Analyse en cours…`);
      onDone();
      onClose();
      const r = await call<Partial<FicheApplyResult> & { skipped?: string; error?: string }>(AI_BASE, "POST", `/call-records/${rec.id}/analyse`);
      if (r.error) toast.error("Analyse impossible", r.error);
      else if (r.skipped) toast.warning("Appel non analysé", r.skipped);
      else toast.success("Fiche mise à jour", `${r.entry?.added.length ?? 0} appris, ${r.entry?.reinforced.length ?? 0} confirmé(s), ${r.entry?.rejected.length ?? 0} refusé(s).`);
      onDone();
    } catch { /* toasted */ } finally { setBusy(false); }
  }
  return (
    <SidePanel id="fiche-import" title="Ajouter un appel" subtitle={name} onClose={onClose} width={560}
      footer={<><Button onClick={onClose}>Annuler</Button><Button variant="primary" loading={busy} disabled={text.trim().length < 20} onClick={save}>Enregistrer et analyser</Button></>}>
      <div className="flex flex-col gap-4">
        <Field label="Qui a passé l'appel" hint="Vide : votre nom d'utilisateur."><Input value={agent} onChange={(e) => setAgent(e.target.value)} placeholder="Claire (commerciale)" /></Field>
        <div className="flex flex-col gap-1">
          <span className="text-[12px] font-medium text-secondary-foreground">Sens de l'appel</span>
          <Segmented value={direction} onChange={setDirection} options={[{ id: "outbound", label: "Nous l'avons appelé" }, { id: "inbound", label: "Il nous a appelés" }]} />
        </div>
        <Field label="Transcription ou notes" hint="Une ligne par prise de parole : « Nous : … » puis « Lui : … » (ou son prénom). Des notes libres marchent aussi : elles sont gardées comme compte rendu.">
          <Textarea rows={16} value={text} onChange={(e) => setText(e.target.value)} placeholder={"Nous : Bonjour Monique, c'est Claire.\nMonique : Bonjour Claire, je voulais vous parler du pavé de cerf…"} />
        </Field>
      </div>
    </SidePanel>
  );
}

/** One recorded call, turn by turn, with what the agent wrote in the ERP during it. */
function RecordPanel({ id, onClose }: { id: string; onClose: () => void }) {
  const { data: r, isLoading } = useQuery({ queryKey: ["fiche", "record", id], queryFn: () => call<CallRecord>(API_BASE, "GET", `/call-records/${id}`) });
  const them = r?.contact ?? r?.partyName ?? "Interlocuteur";
  return (
    <SidePanel id="fiche-record" title={r ? `Appel ${r.direction === "outbound" ? "sortant" : "entrant"} · ${r.purposeLabel}` : "Appel"} subtitle={r ? `${them} · ${fmtDateTime(r.startedAt)} · ${r.agent}` : undefined} onClose={onClose} width={560}>
      {isLoading || !r ? <div className="flex flex-col gap-2">{Array.from({ length: 6 }).map((_, i) => <Skeleton key={i} className="h-8 w-full" />)}</div> : (
        <div className="flex flex-col gap-5">
          <CallSheetCard recordId={id} />
          {r.analysis?.summary ? (
            <Section title="En bref">
              <p className="text-[13px] leading-relaxed">{r.analysis.summary}</p>
              {r.analysis.outcome ? <p className="mt-1 text-[12.5px] text-muted-foreground">Issue : {r.analysis.outcome}</p> : null}
            </Section>
          ) : null}
          <Section title="Conversation" count={r.turns.length}>
            <ol className="flex flex-col gap-2">
              {r.turns.map((t, n) => (
                <li key={n} className={cn("flex flex-col gap-0.5 rounded-[6px] border border-border px-3 py-2", t.speaker === "us" ? "bg-muted/40" : "bg-card")}>
                  <span className="flex items-center gap-1.5 text-[11.5px] text-muted-foreground">
                    {t.speaker === "them" ? <UserRound size={11} /> : null}
                    <span className="font-medium">{t.speaker === "us" ? r.agent : t.speaker === "them" ? them : "Compte rendu"}</span>
                    {t.at ? <span className="ml-auto">{fmtTime(t.at)}</span> : null}
                  </span>
                  <span className="text-[13px] leading-[19px]">{t.text}</span>
                </li>
              ))}
            </ol>
          </Section>
          {r.actions.length ? (
            <Section title="Écrit dans l'ERP pendant l'appel" count={r.actions.length}>
              <ul className="flex flex-col gap-1 text-[12.5px]">
                {r.actions.map((a, n) => <li key={n} className="flex gap-2"><Badge tone={a.ok ? "success" : "warning"}>{a.tool}</Badge><span className="min-w-0 text-secondary-foreground">{a.summary ?? (a.ok ? "fait" : "refusé")}</span></li>)}
              </ul>
            </Section>
          ) : null}
        </div>
      )}
    </SidePanel>
  );
}
