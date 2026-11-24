/** The inbound side of the Voice page: who is phoning (« Qui appelle ? », by phone number like a real line's caller ID),
 *  what the agent knows about him before he speaks (the caller brief), the order of the call updating live, and the
 *  voice the agent speaks with. API: /api/intake/* (apps/backend/app/services/intake.py), /ai/tts/voices. */
import { useCallback, useRef, useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { Volume2 } from "lucide-react";
import type { ClientRule } from "@kit/shared";
import { regulateur } from "@/features/regulateur/calls";
import { VOICE_KEY } from "@/features/assistant/useVoiceSession";
import { AI_BASE } from "@/lib/api";
import { fmtNumber, fmtQty } from "@/lib/format";
import { useOnActivity } from "@/lib/queries";
import { Badge, IconButton, KeyValue, Mono, Section, Select, type Tone } from "@/ui";

interface Contact { name?: string; role?: string; phone?: string }
interface Caller { type: "client" | "supplier"; clientId?: string; supplierId?: string; name: string; contact?: string; city?: string; status: string; contacts: Contact[] }
interface BriefLine { productId: string; name: string; qty: number; unit: string; available?: number; short?: boolean }
interface BriefOrder {
  orderId: string; number: string; status: "draft" | "to_validate" | "confirmed" | "prepared"; deliveryLabel: string; routeName?: string;
  pendingChanges?: string[];
  lines: BriefLine[]; totalHt: number; belowMinimum?: { minimum: number; missing: number; deliveryFee: number };
}
export interface CallerBrief {
  client: { id: string; name: string; contact?: string; role?: string; city?: string; register: "tu" | "vous"; rules: ClientRule[]; salesRep?: string; speaks?: string };
  account: { canOrder: boolean; blocked?: string; watch?: boolean };
  delivery: { defaultLabel: string; slots: { date: string; label: string }[]; minimumHt: number };
  orders: BriefOrder[];
  usual: BriefLine[];
  openIssues?: string[];
  callerNumber?: string;
}
export interface SupplierBrief {
  supplier: { id: string; name: string; city?: string; contact?: string; role?: string; speaks?: string; notes?: string };
  buyer: string;
  purchaseOrders: { number: string; expected: string; lines: string[] }[];
  openCallId?: string;
  callerNumber?: string;
}

const RULE: Record<ClientRule, { label: string; tone: Tone }> = {
  no_substitution: { label: "Refuse les substitutions", tone: "destructive" },
  accepts_equivalent: { label: "Équivalent si prévenu", tone: "info" },
  substitution_unknown: { label: "Substitution : demander d'abord", tone: "warning" },
  quote_bon_number: { label: "Numéro de bon", tone: "muted" },
  no_frozen: { label: "Jamais de surgelé", tone: "muted" },
  origin_matters: { label: "Attentif à l'origine", tone: "muted" },
};
const ORDER_STATUS: Record<BriefOrder["status"], { label: string; tone: Tone }> = {
  draft: { label: "En cours de prise", tone: "violet" },
  to_validate: { label: "Enregistrée, à valider", tone: "warning" },
  confirmed: { label: "Validée", tone: "success" },
  prepared: { label: "Préparée, non modifiable", tone: "muted" },
};
const digits = (phone?: string | null) => (phone ?? "").replace(/\D/g, "");

/** Any write of the agent (a line added, an order confirmed) changes the brief: refetch on every ERP event. */
function useRefreshOnActivity() {
  const qc = useQueryClient();
  useOnActivity(useCallback(() => { void qc.invalidateQueries({ queryKey: ["commande"] }); }, [qc]));
}

export function useCallerBrief(clientId: string | null | undefined, contact?: string, number?: string) {
  useRefreshOnActivity();
  const query = new URLSearchParams({ ...(contact ? { contact } : {}), ...(number ? { number } : {}) }).toString();
  return useQuery({
    queryKey: ["commande", "brief", clientId, contact ?? "", number ?? ""],
    queryFn: () => regulateur<CallerBrief>("GET", `/intake/clients/${clientId}${query ? `?${query}` : ""}`), enabled: !!clientId, retry: false,
  });
}

export function useSupplierBrief(supplierId: string | null | undefined, contact?: string, number?: string) {
  useRefreshOnActivity();
  const query = new URLSearchParams({ ...(contact ? { contact } : {}), ...(number ? { number } : {}) }).toString();
  return useQuery({
    queryKey: ["commande", "supplier", supplierId, contact ?? "", number ?? ""],
    queryFn: () => regulateur<SupplierBrief>("GET", `/intake/suppliers/${supplierId}${query ? `?${query}` : ""}`), enabled: !!supplierId, retry: false,
  });
}

/** « Qui appelle ? » — a real phone line shows the calling number, and the ERP knows whose it is. Here the juror picks
 *  the person he plays; the page sends that person's number, exactly like a line would (or none: the agent asks). */
export function CallerPicker({ number, clientId }: { number: string | null; clientId: string | null }) {
  const callers = useQuery({ queryKey: ["commande", "callers"], queryFn: () => regulateur<Caller[]>("GET", "/intake/callers"), staleTime: 60_000 });
  const options = (callers.data ?? []).flatMap((c) => {
    const group = c.type === "supplier" ? "Fournisseurs" : "Clients";
    const flag = c.status === "blocked" ? " · compte bloqué" : c.status === "prospect" ? " · prospect" : "";
    if (!c.contacts.length) return c.clientId ? [{ value: `client:${c.clientId}`, label: c.name, hint: `sans numéro${flag}`, group }] : [];
    return c.contacts.map((p) => ({ value: digits(p.phone), label: `${p.name ?? "?"} — ${c.name}`, hint: `${p.phone}${flag}`, group }));
  });
  const value = number ? digits(number) : clientId ? `client:${clientId}` : "";
  // Full page load on purpose: the voice session reads the caller once, when it connects.
  return (
    <Select
      size="sm" filterable value={options.some((o) => o.value === value) ? value : ""} options={options}
      placeholder="Numéro inconnu : l'agent demande qui appelle"
      onChange={(v) => location.assign(!v ? "/voice" : v.startsWith("client:") ? `/voice?client=${v.slice(7)}` : `/voice?from=${v}`)} className="w-full"
    />
  );
}

interface TtsVoice { id: string; name?: string; category?: string; french: boolean; labels: Record<string, string>; previewUrl?: string }
interface TtsVoices { provider: string; current?: string; model?: string; voices: TtsVoice[] }
const SAMPLE = "Gibiers de Sologne, bonjour. Alors, j'ai bien vos six faisans, et deux kilos et demi de filet de chevreuil à cinquante-quatre euros le kilo, livrés demain avant sept heures. Ah, et le lièvre, j'en ai plus du tout. Il vous faut autre chose ?";

/** How the voice is rendered: the model, how lively it is, and the sound of the line. Each one is a suffix of the voice
 *  spec the AI service understands ("<voice id>|model=…|stability=…|effect=…", apps/ai/app/clients/elevenlabs.py). */
const RENDERINGS = [
  { value: "", label: "Rendu par défaut", hint: "celui du .env (expressif)" },
  { value: "model=eleven_v4_turbo", label: "Expressif", hint: "joue le texte, rythme parlé" },
  { value: "model=eleven_v4_turbo|stability=0.35", label: "Expressif, vivant", hint: "intonation plus libre" },
  { value: "model=eleven_v4_turbo|stability=0.7", label: "Expressif, posé", hint: "plus régulier" },
  { value: "model=eleven_v4_turbo|effect=phone", label: "Expressif, ligne téléphonique", hint: "son d'un combiné" },
  { value: "model=eleven_v4_turbo|stability=0.35|effect=phone", label: "Vivant, ligne téléphonique", hint: "" },
  { value: "model=eleven_flash_v2_5", label: "Rapide", hint: "ancien réglage, plus lu" },
  { value: "model=eleven_flash_v2_5|speed=1.08", label: "Rapide, débit soutenu", hint: "" },
];

/** The voice the agent speaks with, for this browser: every voice of the TTS account (French ones first) and how it is
 *  rendered, with a button to hear the pair on a sentence of the trade. The choice goes in the "start" message as a
 *  voice spec; TTS_VOICE and TTS_MODEL in .env make it the default for everyone. */
export function VoicePicker() {
  const list = useQuery({
    queryKey: ["tts-voices"], staleTime: 300_000, retry: false,
    queryFn: async () => { const r = await fetch(`${AI_BASE}/tts/voices`); if (!r.ok) throw new Error(String(r.status)); return (await r.json()) as TtsVoices; },
  });
  const [spec, setSpec] = useState(() => { try { return localStorage.getItem(VOICE_KEY) ?? ""; } catch { return ""; } });
  const [playing, setPlaying] = useState(false);
  const audio = useRef<HTMLAudioElement>();
  if (!list.data?.voices.length) return null;
  const bar = spec.indexOf("|");
  const voice = bar < 0 ? spec : spec.slice(0, bar);
  const rendering = bar < 0 ? "" : spec.slice(bar + 1);
  const shown = voice || list.data.current || "";
  const options = list.data.voices.map((v) => ({
    value: v.id, label: v.name ?? v.id, group: v.french ? "Voix françaises" : "Autres voix",
    hint: [v.labels.gender, v.labels.age, v.labels.accent, v.labels.descriptive, v.labels.use_case].filter(Boolean).join(" · "),
  }));
  const choose = (nextVoice: string, nextRendering: string) => {
    const next = nextRendering ? `${nextVoice}|${nextRendering}` : nextVoice;
    try { if (next) localStorage.setItem(VOICE_KEY, next); else localStorage.removeItem(VOICE_KEY); } catch { /* private mode */ }
    setSpec(next);
    location.reload(); // the voice session reads the voice once, when it connects
  };
  const listen = async () => {
    audio.current?.pause();
    setPlaying(true);
    try {
      const r = await fetch(`${AI_BASE}/tts`, { method: "POST", headers: { "content-type": "application/json" }, body: JSON.stringify({ text: SAMPLE, voice: spec || undefined }) });
      const a = new Audio(URL.createObjectURL(await r.blob()));
      audio.current = a;
      a.onended = () => setPlaying(false);
      await a.play();
    } catch { setPlaying(false); }
  };
  return (
    <div className="flex items-center gap-1.5">
      <Select size="sm" filterable value={options.some((o) => o.value === shown) ? shown : ""} options={options} placeholder="Voix par défaut" onChange={(v) => choose(v, rendering)} className="w-[170px]" />
      <Select size="sm" value={RENDERINGS.some((o) => o.value === rendering) ? rendering : ""} options={RENDERINGS} placeholder="Rendu par défaut" onChange={(v) => choose(voice, v)} className="w-[170px]" />
      <IconButton icon={Volume2} label="Écouter cette voix avec ce rendu" variant="default" disabled={playing} onClick={() => void listen()} />
    </div>
  );
}

const lines = (ls: BriefLine[]) => (
  <ul className="flex flex-col gap-1">
    {ls.map((l) => (
      <li key={l.productId} className="flex items-baseline justify-between gap-3 text-[12.5px] leading-snug">
        <span className="min-w-0 truncate">{l.name}</span>
        <span className="num shrink-0 text-muted-foreground">
          {fmtQty(l.qty, l.unit)}
          {l.available != null ? <span className="ml-1.5 text-destructive">{l.available > 0 ? `${fmtQty(l.available, l.unit)} dispo` : "rupture"}</span> : null}
          {l.short ? <span className="ml-1.5 text-warning">en rupture, à rappeler</span> : null}
        </span>
      </li>
    ))}
  </ul>
);

/** What the agent knows when this client phones, and the order the call is writing. */
export function CallerCard({ brief: b, orderId }: { brief: CallerBrief; orderId?: string }) {
  const c = b.client;
  const current = b.orders.find((o) => o.orderId === orderId) ?? b.orders.find((o) => o.status !== "prepared");
  const others = b.orders.filter((o) => o !== current);
  return (
    <div className="flex flex-col gap-5">
      <div className="flex flex-col gap-1.5">
        <div className="text-[13px]">
          <span className="font-medium">{c.contact ?? c.name}</span>
          {c.role ? <span className="text-muted-foreground"> · {c.role}</span> : null}
          <span className="text-muted-foreground"> · {c.name}</span>
        </div>
        {b.callerNumber ? <div className="text-[12px] text-muted-foreground">Reconnu à son numéro <Mono>{b.callerNumber}</Mono></div> : null}
        <div className="flex flex-wrap gap-1">
          {b.account.blocked ? <Badge tone="destructive">Compte bloqué</Badge> : null}
          {c.rules.map((r) => <Badge key={r} tone={RULE[r]?.tone ?? "muted"}>{RULE[r]?.label ?? r}</Badge>)}
          <Badge>{c.register === "tu" ? "On se tutoie" : "Vouvoiement"}</Badge>
        </div>
        {c.speaks ? <p className="text-[12.5px] leading-snug text-muted-foreground">Sa façon de parler : {c.speaks}</p> : null}
        {b.account.blocked ? <p className="text-[12.5px] leading-snug text-destructive">Aucune commande n'est prise : l'ERP la refuse, l'agent transmet à la comptabilité.</p> : null}
      </div>

      {current ? (
        <Section title="Commande de l'appel" count={current.lines.length}>
          <div className="mb-2 flex flex-wrap items-center gap-1.5 text-[12px] text-muted-foreground">
            <Badge tone={ORDER_STATUS[current.status].tone}>{ORDER_STATUS[current.status].label}</Badge>
            <span>livraison {current.deliveryLabel}</span>
            <span className="num ml-auto text-foreground">{fmtNumber(current.totalHt)} € HT</span>
          </div>
          {lines(current.lines)}
          {current.belowMinimum ? (
            <p className="mt-2 text-[12px] text-warning">Sous le minimum de {fmtNumber(current.belowMinimum.minimum)} € : {fmtNumber(current.belowMinimum.deliveryFee)} € de port.</p>
          ) : null}
        </Section>
      ) : null}

      <Section title="Ce que l'agent sait">
        <KeyValue
          labelWidth={112}
          items={[
            { label: "Livraison", value: `${b.delivery.defaultLabel} par défaut` },
            { label: "Autres jours", value: b.delivery.slots.map((s) => s.label).join(", ") || "—" },
            { label: "Minimum", value: `${fmtNumber(b.delivery.minimumHt)} € HT` },
            ...(c.salesRep ? [{ label: "Commercial", value: c.salesRep }] : []),
            ...(b.openIssues?.length ? [{ label: "Dossier ouvert", value: b.openIssues[0] }] : []),
          ]}
        />
      </Section>

      {b.usual.length ? (
        <Section title="« Comme d'habitude »" count={b.usual.length}>
          {lines(b.usual)}
          <p className="mt-2 text-[12px] text-muted-foreground">Chaque ligne est vérifiée contre le stock promis avant d'être écrite.</p>
        </Section>
      ) : null}

      {others.length ? (
        <Section title="Autres commandes" count={others.length}>
          <ul className="flex flex-col gap-1 text-[12.5px]">
            {others.map((o) => (
              <li key={o.orderId} className="flex items-baseline justify-between gap-3">
                <span>Livraison {o.deliveryLabel}</span>
                <span className="text-muted-foreground">{ORDER_STATUS[o.status].label} · {o.lines.length} ligne{o.lines.length > 1 ? "s" : ""}</span>
              </li>
            ))}
          </ul>
        </Section>
      ) : null}
    </div>
  );
}

/** A supplier phones: who he is, what we have on order with him, who calls him back. */
export function SupplierCard({ brief: b }: { brief: SupplierBrief }) {
  const s = b.supplier;
  return (
    <div className="flex flex-col gap-5">
      <div className="flex flex-col gap-1.5">
        <div className="text-[13px]">
          <span className="font-medium">{s.contact ?? s.name}</span>
          {s.role ? <span className="text-muted-foreground"> · {s.role}</span> : null}
          <span className="text-muted-foreground"> · {s.name}</span>
        </div>
        {b.callerNumber ? <div className="text-[12px] text-muted-foreground">Reconnu à son numéro <Mono>{b.callerNumber}</Mono></div> : null}
        <div className="flex flex-wrap gap-1">
          <Badge tone="violet">Fournisseur</Badge>
          {b.openCallId ? <Badge tone="warning">On cherchait à le joindre</Badge> : null}
        </div>
        {s.speaks ? <p className="text-[12.5px] leading-snug text-muted-foreground">Sa façon de parler : {s.speaks}</p> : null}
      </div>
      <Section title="En commande chez lui" count={b.purchaseOrders.length}>
        {b.purchaseOrders.length ? (
          <ul className="flex flex-col gap-2 text-[12.5px] leading-snug">
            {b.purchaseOrders.map((p) => (
              <li key={p.number}><Mono>{p.number}</Mono> <span className="text-muted-foreground">· attendue {p.expected}</span><br />{p.lines.join(" ; ")}</li>
            ))}
          </ul>
        ) : <p className="text-[12.5px] text-muted-foreground">Rien en cours.</p>}
      </Section>
      <p className="text-[12px] text-muted-foreground">
        {b.openCallId ? "Il rappelle : l'agent reprend l'appel de la cellule rupture là où il l'attendait." : `L'agent prend le message pour ${b.buyer} et ne s'engage sur rien.`}
      </p>
    </div>
  );
}
