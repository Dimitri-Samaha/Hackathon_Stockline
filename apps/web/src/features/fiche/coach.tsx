/** Le conseiller en direct — a band under the conversation of a call. A second agent listens to the call, reads each sentence
 *  of the other party against his fiche relation and says what to do at the next turn. Before anything is said it shows what
 *  to know before picking up. Fed by Server-Sent Events from the AI service (GET /ai/coach/stream), see services/coach.py. */
import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { useQuery } from "@tanstack/react-query";
import { Headset } from "lucide-react";
import type { PartyType } from "@kit/shared";
import { AI_BASE, API_BASE } from "@/lib/api";
import { cn } from "@/lib/cn";
import { Badge, Dot, SECTION_LABEL, type Tone } from "@/ui";

export interface CoachTip { kind: "relation" | "vente" | "negociation" | "attention"; text: string; why?: string; after?: string; ms?: number; turn?: number }
type CoachEvent = { type: "state"; live: boolean; tips: CoachTip[] } | { type: "tips"; tips: CoachTip[] } | { type: "heard"; ms: number } | { type: "end" };
interface Brief { name: string; version: number; headline: string; lines: string[] }

const KIND: Record<CoachTip["kind"], { label: string; tone: Tone }> = {
  relation: { label: "Relation", tone: "info" },
  vente: { label: "Vente", tone: "success" },
  negociation: { label: "Négociation", tone: "violet" },
  attention: { label: "Attention", tone: "warning" },
};

/** Live advice for the call in progress with this client / supplier (empty until the coach has something to say). */
export function useCoach(type?: PartyType, id?: string) {
  const [tips, setTips] = useState<CoachTip[]>([]);
  const [live, setLive] = useState(false);
  const [heardAt, setHeardAt] = useState(0);
  useEffect(() => {
    setTips([]);
    setLive(false);
    if (!type || !id) return;
    const es = new EventSource(`${AI_BASE}/coach/stream?partyType=${type}&partyId=${encodeURIComponent(id)}`);
    es.onmessage = (m) => {
      let ev: CoachEvent;
      try { ev = JSON.parse(m.data) as CoachEvent; } catch { return; }
      if (ev.type === "state") { setTips(ev.tips); setLive(ev.live); }
      else if (ev.type === "tips") { setTips((old) => [...old, ...ev.tips]); setLive(true); setHeardAt(Date.now()); }
      else if (ev.type === "heard") { setLive(true); setHeardAt(Date.now()); }
      else if (ev.type === "end") setLive(false);
    };
    return () => es.close();
  }, [type, id]);
  return { tips, live, heardAt };
}

export function CoachBand({ type, id }: { type?: PartyType; id?: string }) {
  const { tips, live } = useCoach(type, id);
  const brief = useQuery({
    queryKey: ["fiche", "brief", type, id],
    queryFn: async () => (await fetch(`${API_BASE}/fiches/${type}/${id}/brief`)).json() as Promise<Brief>,
    enabled: !!type && !!id,
    staleTime: 30_000,
  });
  const last = tips.slice(-2).reverse();
  const turn = last[0]?.turn;
  return (
    <div className="shrink-0 border-t border-border bg-card px-5 py-2.5">
      <div className="mb-1.5 flex items-center gap-2">
        <Headset size={13} strokeWidth={1.75} className={live ? "text-violet" : "text-muted-foreground"} />
        <span className={SECTION_LABEL}>Conseiller</span>
        {live ? <span className="flex items-center gap-1.5 text-[11.5px] text-violet"><Dot tone="violet" pulse />écoute l'appel</span>
          : <span className="text-[11.5px] text-muted-foreground">{id ? "prêt : il parle après chaque prise de parole de l'interlocuteur" : "en attente : l'appelant n'est pas encore reconnu"}</span>}
        {tips.length > 2 ? <span className="num text-[11.5px] text-muted-foreground">{tips.length} conseils depuis le début</span> : null}
        {type && id ? <Link to={`/${type === "client" ? "clients" : "suppliers"}/${id}?tab=fiche`} className="ml-auto text-[11.5px] text-muted-foreground underline underline-offset-2 hover:text-foreground">sa fiche relation</Link> : null}
      </div>
      {last.length ? (
        <ul className="grid grid-cols-1 gap-2 xl:grid-cols-2">
          {last.map((t, n) => (
            <li key={`${t.turn}-${n}-${t.text}`} className={cn("flex items-start gap-2 rounded-[6px] border border-border px-2.5 py-2", t.turn === turn && "animate-flash")}>
              <span className="mt-px shrink-0"><Badge tone={KIND[t.kind]?.tone ?? "muted"}>{KIND[t.kind]?.label ?? t.kind}</Badge></span>
              <div className="min-w-0">
                <div className="text-[13px] font-medium leading-[18px]">{t.text}</div>
                {t.why ? <div className="mt-0.5 text-[12px] leading-[16px] text-muted-foreground">{t.why}</div> : null}
              </div>
            </li>
          ))}
        </ul>
      ) : brief.data ? (
        <div className="text-[12.5px] leading-[18px]">
          <span className="text-secondary-foreground">{brief.data.headline}</span>
          {brief.data.lines.length ? (
            <ul className="mt-1 flex flex-wrap gap-x-4 gap-y-0.5 text-[12px] text-muted-foreground">
              {brief.data.lines.slice(0, 4).map((l) => <li key={l} className="min-w-0 truncate">{l}</li>)}
            </ul>
          ) : null}
        </div>
      ) : (
        <p className="text-[12.5px] text-muted-foreground">Dès que l'interlocuteur est connu, le conseiller lit sa fiche et suit l'appel.</p>
      )}
    </div>
  );
}
