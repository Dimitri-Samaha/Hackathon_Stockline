/** Fiche relation — the tab shown on a client page and on a supplier page.
 *  What to know before picking up, six figures from the ERP, then the fiche by section. Each line says where it comes from:
 *  learned from a call (with the sentence that was said), read in the history, written by the house, or computed from the ERP.
 *  On the right: the recorded calls and what each one changed. Refreshes by itself when the analyst updates the fiche.
 *  API: FICHES.md (GET /api/fiches/{type}/{id}, /api/call-records, POST /ai/fiches/…/history, POST /ai/call-records/…/analyse). */
import { useCallback, useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { BookOpenCheck, PhoneIncoming, PhoneOutgoing, Plus, Sparkles, UserRound, X } from "lucide-react";
import type {
  CallMood, CallRecord, CallRecordSummary, Fiche, FicheApplyResult, FicheChangelogEntry, FicheItem, FicheOrigin, FicheSectionId, PartyType,
} from "@kit/shared";
import { AI_BASE, API_BASE, ApiRequestError } from "@/lib/api";
import { cn } from "@/lib/cn";
import { fmtDateTime, fmtRelative, fmtTime } from "@/lib/format";
import { useOnActivity } from "@/lib/queries";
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

const ORIGIN: Record<FicheOrigin, { label: string; tone: Tone; title: string }> = {
  call: { label: "Appel", tone: "violet", title: "Appris pendant un appel : la phrase citée a été dite, l'ERP l'a vérifiée" },
  history: { label: "Historique", tone: "info", title: "Lu dans l'historique de la relation" },
  manual: { label: "Équipe", tone: "success", title: "Ajouté à la main" },
  context: { label: "Maison", tone: "muted", title: "Notes de la maison (table de contexte, notes CRM)" },
  computed: { label: "Calculé", tone: "foreground", title: "Calculé à partir de l'ERP à chaque ouverture, sans modèle" },
};
const MOOD: Record<CallMood, { label: string; tone: Tone }> = {
  satisfied: { label: "Satisfait", tone: "success" },
  neutral: { label: "Neutre", tone: "muted" },
  irritated: { label: "Agacé", tone: "warning" },
  angry: { label: "En colère", tone: "destructive" },
};
const SECTION_OPTIONS: { value: FicheSectionId; label: string }[] = [
  { value: "talk", label: "Comment lui parler" },
  { value: "values", label: "Ce qui compte pour lui" },
  { value: "irritants", label: "Ce qui l'agace" },
  { value: "negotiation", label: "Négocier" },
  { value: "commitments", label: "Engagements en cours" },
  { value: "opportunities", label: "Opportunités" },
  { value: "risks", label: "Vigilance" },
];

export function FicheTab({ type, id }: { type: PartyType; id: string }) {
  const qc = useQueryClient();
  const { data: f, isLoading, isError, refetch } = useFiche(type, id);
  const [importing, setImporting] = useState(false);
  const [openRecord, setOpenRecord] = useState<string | null>(null);
  const [busy, setBusy] = useState<string | null>(null);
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

  const fresh = (i: FicheItem) => !!f.updatedAt && i.lastSeenAt === f.updatedAt && i.origin !== "context" && i.origin !== "computed";
  const sections = f.sections.filter((s) => s.items.length > 0);
  return (
    <>
      <div className="border-b border-border px-5 py-4">
        <div className="mb-1.5 flex flex-wrap items-center gap-2">
          <h2 className={SECTION_LABEL}>À savoir avant de décrocher</h2>
          <Badge tone={f.briefSource === "call" ? "violet" : "muted"}>{f.briefSource === "call" ? "Réécrit après le dernier appel" : "Composé à partir de la fiche"}</Badge>
          <span className="text-[11.5px] text-muted-foreground">
            version {f.version} · {f.basis.calls} appel{f.basis.calls > 1 ? "s" : ""} enregistré{f.basis.calls > 1 ? "s" : ""} · {f.basis.learned} ligne{f.basis.learned > 1 ? "s" : ""} apprise{f.basis.learned > 1 ? "s" : ""} · {f.basis.events} événements d'historique
            {f.updatedAt ? ` · mise à jour ${fmtRelative(f.updatedAt)}` : ""}
          </span>
          <div className="ml-auto flex items-center gap-1.5">
            {!f.historyPassAt ? <Button size="sm" icon={Sparkles} loading={busy === "history"} onClick={readHistory}>Lire l'historique</Button> : null}
            <Button size="sm" icon={Plus} onClick={() => setImporting(true)}>Ajouter un appel</Button>
          </div>
        </div>
        <p className="max-w-[920px] text-[14px] leading-[21px]">{f.brief}</p>
      </div>

      <StatGrid className="md:grid-cols-6">
        {f.kpis.map((k) => <Stat key={k.label} label={k.label} value={k.value} hint={k.hint} tone={k.tone} />)}
      </StatGrid>

      <div className="grid grid-cols-1 gap-8 px-5 py-5 xl:grid-cols-[minmax(0,1fr)_360px]">
        <div className="flex min-w-0 flex-col gap-7">
          {sections.map((s) => (
            <Section key={s.id} title={s.label} count={s.items.length}>
              <ul className="flex flex-col divide-y divide-border rounded-[6px] border border-border bg-card">
                {s.items.map((i) => <ItemRow key={i.id} item={i} fresh={fresh(i)} onOpenRecord={setOpenRecord} onRetire={i.origin === "computed" ? undefined : () => retire(i)} />)}
              </ul>
            </Section>
          ))}
          <AddLine type={type} id={id} onAdded={refresh} />
        </div>
        <aside className="flex min-w-0 flex-col gap-7">
          <Section title="Appels enregistrés" count={f.basis.calls}>
            {f.calls.length === 0 ? (
              <p className="text-[12.5px] text-muted-foreground">Aucun appel enregistré pour l'instant. Chaque appel de l'agent vocal est gardé ici et sert à mettre la fiche à jour ; un appel passé par un commercial s'ajoute avec « Ajouter un appel ».</p>
            ) : (
              <ul className="flex flex-col divide-y divide-border rounded-[6px] border border-border bg-card">
                {f.calls.map((c) => <CallRow key={c.id} c={c} busy={busy === c.id} onOpen={() => setOpenRecord(c.id)} onAnalyse={() => analyse(c.id)} />)}
              </ul>
            )}
          </Section>
          <Section title="Ce qui a changé" count={f.changelog.length || undefined}>
            {f.changelog.length === 0 ? (
              <p className="text-[12.5px] text-muted-foreground">Rien encore : la fiche part des notes de la maison et des chiffres de l'ERP.</p>
            ) : (
              <div className="flex flex-col gap-3">{f.changelog.map((e) => <ChangeEntry key={e.version} e={e} onOpenRecord={setOpenRecord} />)}</div>
            )}
          </Section>
        </aside>
      </div>
      {importing ? <ImportCallPanel type={type} id={id} name={f.name} onClose={() => setImporting(false)} onDone={refresh} /> : null}
      {openRecord ? <RecordPanel id={openRecord} onClose={() => setOpenRecord(null)} /> : null}
    </>
  );
}

function ItemRow({ item: i, fresh, onRetire, onOpenRecord }: { item: FicheItem; fresh: boolean; onRetire?: () => void; onOpenRecord: (id: string) => void }) {
  const o = ORIGIN[i.origin] ?? ORIGIN.context;
  const proof = [...(i.evidence ?? [])].reverse().find((e) => e.quote);
  return (
    <li className={cn("group flex items-start gap-2.5 px-3 py-2", fresh && "animate-flash border-l-2 border-l-violet")}>
      <span title={o.title} className="mt-px shrink-0"><Badge tone={o.tone}>{o.label}</Badge></span>
      <div className="min-w-0 flex-1">
        <div className="text-[13px] leading-[19px]">{i.text}</div>
        {proof ? (
          <div className="mt-0.5 text-[12px] leading-[17px] text-muted-foreground">
            <span className="italic">« {proof.quote} »</span>
            {proof.kind === "call" && proof.ref ? (
              <button type="button" onClick={() => onOpenRecord(proof.ref!)} className="ml-1.5 underline underline-offset-2 hover:text-foreground">voir l'appel</button>
            ) : null}
          </div>
        ) : i.why ? <div className="mt-0.5 text-[12px] leading-[17px] text-muted-foreground">{i.why}</div> : null}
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
  return (
    <li className="flex flex-col gap-1 px-3 py-2.5">
      <div className="flex items-center gap-1.5 text-[12.5px]">
        <Way size={13} strokeWidth={1.75} className="shrink-0 text-muted-foreground" />
        <button type="button" onClick={onOpen} className="min-w-0 truncate font-medium hover:underline">{c.purposeLabel.charAt(0).toUpperCase() + c.purposeLabel.slice(1)}</button>
        <Badge tone={c.byAgent ? "violet" : "muted"}>{c.byAgent ? "Agent vocal" : c.agent}</Badge>
        {a?.mood ? <Badge tone={MOOD[a.mood].tone}>{MOOD[a.mood].label}</Badge> : null}
      </div>
      {a?.summary ? <p className="text-[12.5px] leading-[18px] text-secondary-foreground">{a.summary}</p> : null}
      <div className="flex flex-wrap items-center gap-x-2 gap-y-0.5 text-[11.5px] text-muted-foreground">
        <span>{fmtDateTime(c.startedAt)} · {c.turnCount} prises de parole</span>
        {c.status === "live" ? <Badge tone="violet">en cours</Badge> : null}
        {a ? <span>{learned ? `· ${learned} ligne${learned > 1 ? "s" : ""} apprise${learned > 1 ? "s" : ""}` : "· rien de nouveau"}{a.reinforced ? ` · ${a.reinforced} confirmée${a.reinforced > 1 ? "s" : ""}` : ""}{a.rejected ? ` · ${a.rejected} refusée${a.rejected > 1 ? "s" : ""}` : ""}</span> : null}
        {c.status === "ended" ? <Button size="sm" variant="ghost" icon={Sparkles} loading={busy} className="ml-auto" onClick={onAnalyse}>Analyser</Button> : null}
      </div>
    </li>
  );
}

function ChangeEntry({ e, onOpenRecord }: { e: FicheChangelogEntry; onOpenRecord: (id: string) => void }) {
  const rows: { sign: string; tone: string; text: string; sub?: string }[] = [
    ...e.added.map((c) => ({ sign: "+", tone: "text-success", text: c.text ?? "" })),
    ...e.reinforced.map((c) => ({ sign: "✓", tone: "text-info", text: c.text ?? "" })),
    ...e.revised.map((c) => ({ sign: "~", tone: "text-violet", text: c.text ?? "", sub: c.before ? `avant : ${c.before}` : undefined })),
    ...e.retired.map((c) => ({ sign: "−", tone: "text-muted-foreground", text: c.text ?? "", sub: c.reason })),
    ...e.rejected.map((c) => ({ sign: "✗", tone: "text-warning", text: c.text ?? c.id ?? "opération", sub: `refusé : ${c.reason}${c.quote ? ` (« ${c.quote} »)` : ""}` })),
  ];
  return (
    <div className="rounded-[6px] border border-border bg-card px-3 py-2.5">
      <div className="flex items-center gap-1.5 text-[12.5px]">
        <span className="font-medium">{e.title}</span>
        <span className="num text-[11.5px] text-muted-foreground">v{e.version}</span>
        {e.recordId ? <button type="button" onClick={() => onOpenRecord(e.recordId!)} className="text-[11.5px] text-muted-foreground underline underline-offset-2 hover:text-foreground">l'appel</button> : null}
        <span className="ml-auto text-[11.5px] text-muted-foreground">{fmtDateTime(e.at)}</span>
      </div>
      {e.summary ? <p className="mt-1 text-[12.5px] leading-[18px] text-secondary-foreground">{e.summary}</p> : null}
      {rows.length ? (
        <ul className="mt-1.5 flex flex-col gap-1">
          {rows.map((r, n) => (
            <li key={n} className="flex gap-1.5 text-[12px] leading-[17px]">
              <span className={cn("num w-3 shrink-0 text-center font-semibold", r.tone)}>{r.sign}</span>
              <span className="min-w-0"><span className={r.sign === "✗" || r.sign === "−" ? "text-muted-foreground" : undefined}>{r.text}</span>{r.sub ? <span className="block text-[11.5px] text-muted-foreground">{r.sub}</span> : null}</span>
            </li>
          ))}
        </ul>
      ) : <p className="mt-1 text-[12px] text-muted-foreground">Rien de durable à retenir.</p>}
    </div>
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
