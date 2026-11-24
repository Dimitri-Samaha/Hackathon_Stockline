/** Le conseiller en direct — the band under the conversation of a call. A second agent listens to the call, reads each
 *  sentence of the other party against his fiche relation and says what to do at the next turn.
 *  Before anything is said: the three or four things to know before picking up (the same « essentials » as on the fiche).
 *  During the call: the advice of the last turn as large cards, one colour and one icon per kind; earlier advice stays
 *  one line each underneath. Fed by Server-Sent Events from the AI service (GET /ai/coach/stream), see services/coach.py.
 *  The coach may speak before the other party does (it prepares the first answer while the greeting is said). */
import { useEffect, useState } from "react";
import { AlertTriangle, Headset, Heart, Scale, ShoppingBag, type LucideIcon } from "lucide-react";
import type { PartyType } from "@kit/shared";
import { AI_BASE } from "@/lib/api";
import { cn } from "@/lib/cn";
import { Dot, SECTION_LABEL, type Tone } from "@/ui";
import { Essentials, FichePanel, TEXT, useFiche } from "./fiche";

export interface CoachTip { kind: "relation" | "vente" | "negociation" | "attention"; text: string; why?: string; after?: string; ms?: number; turn?: number }
type CoachEvent = { type: "state"; live: boolean; tips: CoachTip[] } | { type: "tips"; tips: CoachTip[] } | { type: "heard"; ms: number } | { type: "end" };

const KIND: Record<CoachTip["kind"], { label: string; tone: Tone; icon: LucideIcon; bar: string }> = {
  relation: { label: "Relation", tone: "info", icon: Heart, bar: "border-l-info" },
  vente: { label: "Vente", tone: "success", icon: ShoppingBag, bar: "border-l-success" },
  negociation: { label: "Négociation", tone: "violet", icon: Scale, bar: "border-l-violet" },
  attention: { label: "Attention", tone: "warning", icon: AlertTriangle, bar: "border-l-warning" },
};

/** Live advice for the call in progress with this client / supplier (empty until the coach has something to say). */
export function useCoach(type?: PartyType, id?: string) {
  const [tips, setTips] = useState<CoachTip[]>([]);
  const [live, setLive] = useState(false);
  useEffect(() => {
    setTips([]);
    setLive(false);
    if (!type || !id) return;
    const es = new EventSource(`${AI_BASE}/coach/stream?partyType=${type}&partyId=${encodeURIComponent(id)}`);
    es.onmessage = (m) => {
      let ev: CoachEvent;
      try { ev = JSON.parse(m.data) as CoachEvent; } catch { return; }
      if (ev.type === "state") { setTips(ev.tips); setLive(ev.live); }
      else if (ev.type === "tips") { setTips((old) => [...old, ...ev.tips]); setLive(true); }
      else if (ev.type === "heard") setLive(true);
      else if (ev.type === "end") setLive(false);
    };
    return () => es.close();
  }, [type, id]);
  return { tips, live };
}

export function CoachBand({ type, id }: { type?: PartyType; id?: string }) {
  const { tips, live } = useCoach(type, id);
  const fiche = useFiche(type ?? "client", id ?? "");
  const [open, setOpen] = useState(false); // his fiche, in a panel over the page: navigating away would close the line
  const turn = tips.length ? Math.max(...tips.map((t) => t.turn ?? 0)) : 0;
  const now = tips.filter((t) => (t.turn ?? 0) === turn);
  const earlier = tips.filter((t) => (t.turn ?? 0) !== turn).reverse().slice(0, 2);
  return (
    <div className="shrink-0 border-t border-border bg-card px-5 py-3">
      <div className="mb-2 flex items-center gap-2">
        <Headset size={14} strokeWidth={1.9} className={live ? "text-violet" : "text-muted-foreground"} />
        <span className={SECTION_LABEL}>{now.length ? "Conseiller · à faire au prochain tour" : "Conseiller · à savoir avant de décrocher"}</span>
        {live ? <span className="flex items-center gap-1.5 text-[11.5px] text-violet"><Dot tone="violet" pulse />écoute l'appel</span> : null}
        {type && id ? <button type="button" onClick={() => setOpen(true)} className="ml-auto text-[11.5px] text-muted-foreground underline underline-offset-2 hover:text-foreground">sa fiche relation</button> : null}
      </div>
      {now.length ? (
        <>
          <ul className={cn("grid grid-cols-1 gap-2.5", now.length > 1 && "xl:grid-cols-2")}>
            {now.map((t, n) => <TipCard key={`${turn}-${n}`} tip={t} />)}
          </ul>
          {earlier.length ? (
            <ul className="mt-2 flex flex-col gap-0.5">
              {earlier.map((t, n) => {
                const k = KIND[t.kind] ?? KIND.relation;
                return (
                  <li key={n} className="flex items-center gap-1.5 text-[12px] text-muted-foreground">
                    <k.icon size={11} strokeWidth={2} className={cn("shrink-0", TEXT[k.tone])} />
                    <span className="shrink-0">Plus tôt :</span>
                    <span className="min-w-0 truncate" title={t.text}>{t.text}</span>
                  </li>
                );
              })}
            </ul>
          ) : null}
        </>
      ) : fiche.data && id ? (
        <Essentials f={fiche.data} compact />
      ) : (
        <p className="text-[12.5px] text-muted-foreground">
          {id ? "Chargement de sa fiche…" : "Dès que l'appelant est reconnu, le conseiller lit sa fiche et suit l'appel."}
        </p>
      )}
      {open && type && id ? <FichePanel type={type} id={id} onClose={() => setOpen(false)} /> : null}
    </div>
  );
}

/** One piece of advice: what to do in large type, why underneath, the kind as a coloured bar, icon and label. */
function TipCard({ tip: t }: { tip: CoachTip }) {
  const k = KIND[t.kind] ?? KIND.relation;
  return (
    <li className={cn("animate-flash rounded-[6px] border border-l-[3px] border-border bg-card px-3 py-2", k.bar)}>
      <div className={cn("flex items-center gap-1.5 text-[10.5px] font-semibold uppercase tracking-[.08em]", TEXT[k.tone])}>
        <k.icon size={12} strokeWidth={2} />{k.label}
      </div>
      <div className="mt-1 text-[14px] font-semibold leading-[20px]">{t.text}</div>
      {t.why ? <div className="mt-1 text-[12px] leading-[17px] text-muted-foreground">Pourquoi : {t.why}</div> : null}
    </li>
  );
}
