/**
 * Voix — two modes, switched in the header (?mode=command):
 *  - Appel (conversation): two-track push-to-talk lab on WS /ai/voice (below).
 *  - Commande (un tour): single-turn voice commands on POST /ai/command, see ./command.tsx.
 *
 * Appel: two-track push-to-talk lab on WS /ai/voice.
 * Hold Space (or the big button) to speak as the caller; the agent answers with streamed text, tool calls and audio.
 * Per-turn latency chips + running average; live ERP writes of the voice agent on the right.
 */
import { useEffect, useRef, useState, type FormEvent, type ReactNode } from "react";
import { useUrlState } from "@/lib/url-state";
import { ArrowLeft, MicOff, Mic, PhoneOutgoing, RotateCcw, Send, VolumeX } from "lucide-react";
import { cn } from "@/lib/cn";
import { Button, Dot, IconButton, Input, Kbd, Page, PageHeader, SECTION_LABEL, Spinner, Tabs } from "@/ui";
import { useVoiceSession, type Activity, type Conn } from "@/features/assistant/useVoiceSession";
import { CallBanner, CallBriefCard, callContact, callWho, isOpen, useCallBrief, useCallQueue } from "@/features/regulateur/calls";
import { CallerCard, CallerPicker, SupplierCard, VoicePicker, useCallerBrief, useSupplierBrief } from "@/features/commande/caller";
import { CommandMode } from "./command";
import { CoachBand } from "@/features/fiche/coach-band";
import { CallSheetBand } from "@/features/fiche/call-sheet";
import { LiveActivity } from "./live-activity";
import { MetricsBar } from "./metrics";
import { LevelBars, Timeline } from "./timeline";

const isTypingTarget = (t: EventTarget | null) => {
  const el = t as HTMLElement | null;
  return !!el && (el.isContentEditable || ["INPUT", "TEXTAREA", "SELECT"].includes(el.tagName));
};

const STATE_LABEL: Record<Activity, string> = { idle: "Prêt", recording: "Enregistrement", thinking: "L'agent réfléchit", speaking: "L'agent parle" };

type Mode = "call" | "command";
const MODES: { id: Mode; label: string }[] = [
  { id: "call", label: "Appel" },
  { id: "command", label: "Commande" },
];

export default function VoicePage() {
  const [modeParam, setModeParam] = useUrlState("mode", "", { keepPage: true });
  const mode: Mode = modeParam === "command" ? "command" : "call";
  // Two modes = two header tabs: "Appel" (conversation over the WS session) and "Commande" (one stateless turn).
  const modeSwitch = <Tabs<Mode> value={mode} items={MODES} onChange={(m) => setModeParam(m === "command" ? m : "")} />;
  // Each mode owns its connection (WS session vs one POST per command): only the visible one is mounted.
  return mode === "command" ? <CommandMode modeSwitch={modeSwitch} /> : <CallMode modeSwitch={modeSwitch} />;
}

function CallMode({ modeSwitch }: { modeSwitch: ReactNode }) {
  const v = useVoiceSession();
  const vRef = useRef(v);
  vRef.current = v;
  const [text, setText] = useState("");
  const spaceDown = useRef(false);
  // /voice?call=call_0003 → outbound call of the Cellule rupture: the brief the agent speaks from is shown beside the timeline.
  const [callId] = useState(() => new URLSearchParams(location.search).get("call"));
  const brief = useCallBrief(callId);
  const queue = useCallQueue();
  const nextCall = callId ? (queue.data ?? []).find((c) => isOpen(c.status) && c.id !== callId) : undefined;
  const callOver = !!brief.data && !isOpen(brief.data.status);
  // No call id = inbound order call (la prise de commande). /voice?client=cli_0013 says who is phoning; otherwise the agent
  // recognises the caller from his first sentence and tells the page ("caller" message). ?agent=general: the kit's general agent.
  const [pickedClient] = useState(() => new URLSearchParams(location.search).get("client"));
  const [general] = useState(() => new URLSearchParams(location.search).get("agent") === "general");
  const desk = !callId && !general;
  // /voice?from=0613655806: the calling number, like a real line's caller ID — the ERP says whose it is (client or supplier).
  const [pickedNumber] = useState(() => new URLSearchParams(location.search).get("from"));
  const callerId = desk ? (v.caller?.clientId ?? pickedClient) : null;
  const caller = useCallerBrief(callerId, v.caller?.contact, v.caller?.number);
  const supplier = useSupplierBrief(desk || callId ? v.caller?.supplierId : null, v.caller?.contact, v.caller?.number);

  // Space = push-to-talk (outside text fields), Esc = stop playback.
  useEffect(() => {
    const down = (e: KeyboardEvent) => {
      if (e.code === "Space" && !isTypingTarget(e.target) && !e.metaKey && !e.ctrlKey && !e.altKey) {
        e.preventDefault();
        if (e.repeat || spaceDown.current) return;
        spaceDown.current = true;
        void vRef.current.startTalking();
      } else if (e.key === "Escape" && !document.querySelector("[data-side-panel]")) {
        // With a panel open over the page (the fiche relation), Échap only closes the panel: the agent keeps speaking.
        vRef.current.stopPlayback();
      }
    };
    const up = (e: KeyboardEvent) => {
      if (e.code !== "Space" || !spaceDown.current) return;
      e.preventDefault();
      spaceDown.current = false;
      vRef.current.stopTalking();
    };
    const blur = () => {
      if (spaceDown.current) { spaceDown.current = false; vRef.current.stopTalking(); }
    };
    window.addEventListener("keydown", down);
    window.addEventListener("keyup", up);
    window.addEventListener("blur", blur);
    return () => {
      window.removeEventListener("keydown", down);
      window.removeEventListener("keyup", up);
      window.removeEventListener("blur", blur);
    };
  }, []);

  const submit = (e: FormEvent) => {
    e.preventDefault();
    if (!text.trim()) return;
    v.sendText(text);
    setText("");
  };

  const ready = v.conn === "ready";

  return (
    <Page>
      <PageHeader
        title="Voix"
        meta={<ConnState conn={v.conn} />}
        tabs={modeSwitch}
        actions={
          <>
            {/* Active providers (not filters): informative chips, only where there is room. */}
            {v.providers ? (
              <div className="hidden items-center gap-1 xl:flex">
                <Provider k="llm" v={v.providers.llm} />
                <Provider k="stt" v={v.providers.stt} />
                <Provider k="tts" v={v.providers.tts} />
              </div>
            ) : null}
            <VoicePicker />
            {v.activity === "speaking" ? <Button size="sm" variant="ghost" icon={VolumeX} kbd="Échap" onClick={v.stopPlayback}>Couper</Button> : null}
            <Button size="sm" icon={RotateCcw} onClick={v.reset} disabled={!ready}>{callId ? "Rejouer l'appel" : "Nouvelle session"}</Button>
          </>
        }
      />
      <div className="flex min-h-0 flex-1">
        <section className="flex min-w-0 flex-1 flex-col">
          {/* Full page loads on purpose: the voice session reads the call id once, when it connects. */}
          {callId && brief.data ? (
            <CallBanner call={brief.data} next={callOver ? nextCall : undefined} onBack={() => location.assign("/shortages")}
              onNext={() => nextCall && location.assign(`/voice?call=${nextCall.id}`)} />
          ) : null}
          <MetricsBar turns={v.turns} />
          <Timeline turns={v.turns} activity={v.activity} level={v.level} over={!!callId && callOver} callerLabel={callId && brief.data ? (callContact(brief.data) ?? callWho(brief.data)) : undefined} />
          {callId || desk ? (
            <CoachBand
              type={callId ? brief.data?.kind : v.caller?.supplierId ? "supplier" : callerId ? "client" : undefined}
              id={callId ? (brief.data?.kind === "supplier" ? brief.data?.supplier?.id : brief.data?.client?.id) : (v.caller?.supplierId ?? callerId ?? undefined)}
            />
          ) : null}
          {callId || desk ? (
            <CallSheetBand
              type={callId ? brief.data?.kind : v.caller?.supplierId ? "supplier" : callerId ? "client" : undefined}
              id={callId ? (brief.data?.kind === "supplier" ? brief.data?.supplier?.id : brief.data?.client?.id) : (v.caller?.supplierId ?? callerId ?? undefined)}
            />
          ) : null}

          {v.mic === "denied" || v.mic === "unsupported" ? (
            <div className="flex shrink-0 items-center gap-2 border-t border-border bg-warning/[.08] px-5 py-2 text-[12px]">
              <MicOff size={14} strokeWidth={1.75} className="shrink-0 text-warning" />
              <span>
                {v.mic === "denied"
                  ? "Micro refusé : autorisez-le dans les réglages du site (icône à gauche de l'adresse), puis réessayez. En attendant, tapez les phrases de l'appelant."
                  : "Micro indisponible dans ce navigateur (il faut localhost ou https). Tapez les phrases de l'appelant."}
              </span>
            </div>
          ) : null}

          <div className="flex shrink-0 items-center gap-4 border-t border-border px-5 py-3">
            <TalkButton activity={v.activity} disabled={!ready} onDown={() => void v.startTalking()} onUp={v.stopTalking} />
            <div className="flex shrink-0 flex-col gap-1 xl:w-[180px]">
              <span className={cn("flex items-center gap-1.5 text-[13px] font-medium", v.activity !== "idle" && "text-violet")}>
                {v.activity === "thinking" ? <Spinner size={12} /> : v.activity !== "idle" ? <Dot tone="violet" pulse /> : null}
                {ready ? STATE_LABEL[v.activity] : v.conn === "connecting" ? "Connexion…" : "Hors ligne"}
              </span>
              {v.activity === "recording" ? (
                <LevelBars level={v.level} />
              ) : (
                <span className="hidden items-center gap-1 text-[11.5px] text-muted-foreground xl:flex"><Kbd>Espace</Kbd> maintenir pour parler</span>
              )}
            </div>
            <form onSubmit={submit} className="flex min-w-0 flex-1 items-center gap-2">
              <Input
                value={text}
                onChange={(e) => setText(e.target.value)}
                onKeyDown={(e) => { if (e.key === "Escape") (e.target as HTMLInputElement).blur(); }}
                placeholder={callId && brief.data ? `Ou tapez la réponse de ${(callContact(brief.data) ?? callWho(brief.data)).split(" ")[0]}…` : "Ou tapez la phrase de l'appelant…"}
                disabled={!ready}
                className="min-w-0 flex-1"
              />
              <IconButton type="submit" icon={Send} label="Envoyer" variant="default" disabled={!ready || !text.trim()} />
            </form>
          </div>
        </section>
        <aside className={cn("flex shrink-0 flex-col border-l border-border bg-card", callId || desk ? "w-[320px] xl:w-[380px] 2xl:w-[420px]" : "w-[280px] xl:w-[320px] 2xl:w-[380px]")}>
          {desk ? (
            <div className="flex max-h-[62%] shrink-0 flex-col border-b border-border">
              <div className="flex h-10 shrink-0 items-center gap-2 border-b border-border px-4">
                <span className={SECTION_LABEL}>Qui appelle ?</span>
                <span className="ml-auto truncate text-[11.5px] text-muted-foreground">
                  {v.caller?.number ? "reconnu à son numéro" : v.caller && !pickedClient ? "reconnu à la voix" : pickedNumber ? "numéro inconnu" : "appel entrant"}
                </span>
              </div>
              <div className="shrink-0 border-b border-border px-4 py-2.5"><CallerPicker number={pickedNumber} clientId={pickedClient} /></div>
              <div className="min-h-0 overflow-y-auto px-4 py-3">
                {supplier.data ? <SupplierCard brief={supplier.data} />
                  : caller.data ? <CallerCard brief={caller.data} orderId={v.caller?.orderId} />
                  : <p className="text-[12.5px] leading-relaxed text-muted-foreground">
                      {callerId || v.caller?.supplierId ? "Chargement de la fiche…" : "Choisissez qui vous jouez, ou parlez directement : l'agent reconnaît l'appelant à sa première phrase (« c'est Monique du Domaine de Sologne »)."}
                    </p>}
              </div>
            </div>
          ) : null}
          {callId ? (
            <div className="flex max-h-[58%] shrink-0 flex-col border-b border-border">
              <div className="flex h-10 shrink-0 items-center gap-2 border-b border-border px-4">
                <span className={SECTION_LABEL}>Fiche d'appel</span>
                <span className="ml-auto truncate text-[11.5px] text-muted-foreground">{brief.data ? callWho(brief.data) : callId}</span>
              </div>
              <div className="min-h-0 overflow-y-auto px-4 py-3">
                {brief.data ? <CallBriefCard call={brief.data} bare />
                  : <p className="text-[12.5px] text-muted-foreground">{brief.isError ? "Appel introuvable : la file a été recalculée. Repartez de la Cellule rupture." : "Chargement de la fiche…"}</p>}
              </div>
            </div>
          ) : null}
          <div className="min-h-0 flex-1"><LiveActivity /></div>
        </aside>
      </div>
    </Page>
  );
}

function ConnState({ conn }: { conn: Conn }) {
  return (
    <span className="flex items-center gap-1.5 text-[12px] text-muted-foreground">
      <Dot tone={conn === "ready" ? "success" : conn === "connecting" ? "warning" : "destructive"} pulse={conn === "connecting"} />
      {conn === "ready" ? "Connecté" : conn === "connecting" ? "Connexion…" : "Service IA injoignable · nouvel essai…"}
    </span>
  );
}

function Provider({ k, v }: { k: string; v: string }) {
  return (
    <span className="inline-flex h-[20px] max-w-[220px] items-center gap-1 truncate rounded-[3px] border border-border px-1.5 font-mono text-[10.5px]" title={`${k} : ${v}`}>
      <span className="text-muted-foreground">{k}</span>
      <span className="truncate text-secondary-foreground">{v}</span>
    </span>
  );
}

function TalkButton({ activity, disabled, onDown, onUp }: { activity: Activity; disabled: boolean; onDown: () => void; onUp: () => void }) {
  const rec = activity === "recording";
  const held = useRef(false);
  return (
    <button
      type="button"
      disabled={disabled}
      aria-label="Maintenir pour parler"
      aria-pressed={rec}
      onPointerDown={(e) => {
        if (e.button !== 0) return;
        e.currentTarget.setPointerCapture(e.pointerId);
        held.current = true;
        onDown();
      }}
      onPointerUp={() => { if (held.current) { held.current = false; onUp(); } }}
      onPointerCancel={() => { if (held.current) { held.current = false; onUp(); } }}
      onKeyDown={(e) => { if (e.key === "Enter") e.preventDefault(); }}
      onContextMenu={(e) => e.preventDefault()}
      className={cn(
        "relative flex h-14 w-14 shrink-0 select-none items-center justify-center rounded-full border transition-[transform,background-color,border-color] duration-100",
        "focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-violet/70 disabled:opacity-40",
        rec
          ? "scale-95 border-violet bg-violet text-primary-foreground"
          : "border-violet/40 bg-violet/10 text-violet hover:border-violet hover:bg-violet/15",
      )}
      style={{ touchAction: "none" }}
    >
      {rec ? <span className="absolute inset-0 animate-ping rounded-full bg-violet/30" aria-hidden /> : null}
      <Mic size={22} strokeWidth={1.75} className="relative" />
    </button>
  );
}
