"""
The live coach: a second agent that listens to a call in progress and tells our side what to do at the next turn.

It never speaks on the line. Each time the other party finishes a sentence it gets the fiche relation of that client or
supplier (GET /api/fiches/{type}/{id}/coach-input: house notes, what earlier calls taught, levers computed from the ERP) and
the conversation so far, and answers with at most two pieces of advice, or nothing. The advice goes two ways:

    to the page    GET /coach/stream?partyType=&partyId=   (Server-Sent Events) → the « Conseiller » panel beside the call
    to the agent   briefing(): the advice of the call so far, put in the agent's own brief before its next answer
                   (« Ce que te glisse un collègue… », agent/voice.py) — COACH_TO_AGENT=0 turns it off;
                   whisper(): the same advice as a note on each sentence of the caller, only with COACH_LIVE=1: measured
                   on the ten scenarios of Le Régulateur, a note per sentence made the model think before almost every
                   answer (median first sound 3,3 s) and pushed it off its mission

Off the voice path: it thinks once our side has spoken (the opening sentence included), while the answer is being said and
the other party talks, and is never awaited by a turn, so it adds no latency. Its advice is therefore written BEFORE the
other party's next sentence: the coach is told so, and asked for what stays true whatever is said next.
The fiche is updated after the call by the analyst (services/fiche_analyst.py); the coach only reads it.

    POST /coach/advise    the same advice for a conversation sent in the request (a salesperson's own call, a test)
"""

import asyncio
import time
import traceback

from app.agent.voice import coach_note
from app.clients import LLMRequest, LLMText
from app.clients.factory import get_coach_llm_client
from app.config import settings
from app.schemas import ChatMessage
from app.tools import ErpClient
from app.tools.erp import enc

KINDS = {"RELATION": "relation", "VENTE": "vente", "NEGOCIATION": "negociation", "NÉGOCIATION": "negociation", "ATTENTION": "attention"}
MAX_TIPS = 2
BRIEF_TIPS = 4  # how many pieces of advice the agent keeps in its brief at a time
MAX_TOKENS = 3000  # the answer is two lines, but a model that thinks first spends its budget before writing

SYSTEM = """Tu es le conseiller d'un commercial de {company}, grossiste alimentaire, pendant un appel téléphonique EN COURS avec {who}. Tu entends la conversation et tu as sa fiche relation sous les yeux. Chaque fois que l'interlocuteur vient de parler, tu souffles au commercial ce qu'il doit faire AU PROCHAIN TOUR pour gagner cette personne : qu'elle se sente connue et bien traitée, et vendre ou négocier au mieux.

{audience}{person}{call}

Réponds par 2 lignes au plus, une par conseil, et rien d'autre :
TYPE | le conseil, à l'impératif, 20 mots au plus | la raison en quelques mots
TYPE vaut RELATION (le ton, reconnaître quelque chose, la façon de lui parler), VENTE (proposer, relancer un produit ou une réservation), NEGOCIATION (prix, volume, contrepartie : quoi tenir, quoi demander en échange) ou ATTENTION (ce qu'il ne faut surtout pas dire ou faire maintenant).
S'il n'y a rien d'utile et de nouveau à dire, écris seulement : RIEN. C'est la bonne réponse quand l'appel se passe bien.

Règles :
- Un conseil s'applique dans la phrase qui vient. Pas de généralité (« soyez à l'écoute »), pas de résumé de la fiche.
- Appuie chaque conseil sur un élément précis : une ligne de la fiche, un chiffre de l'ERP, ou ce que la personne vient de dire. N'invente aucun fait, aucun chiffre.
- Ne répète pas un conseil déjà donné pendant cet appel.
- Tu parles au commercial (« Dis-lui… », « Ne propose pas… », « Rappelle-lui… »), jamais à l'interlocuteur.

# Fiche relation de {name}
{fiche}"""

AUDIENCE = {
    "agent": "Celui que tu conseilles est l'agent vocal de la maison. Il ne peut ni accorder ni promettre une remise, un prix, un avoir, un geste "
    "commercial, ni un stock ou une date que l'ERP n'a pas confirmés : quand le sujet vient, conseille-lui de le transmettre à {rep} avec "
    "l'information utile pour négocier. Ne lui conseille jamais de proposer un produit à la place d'un autre, sauf ceux que l'appel prévoit (« Cet appel », plus bas). Tes conseils NEGOCIATION disent "
    "quoi tenir, quoi faire préciser et quoi transmettre, pas quoi accorder.\n"
    "Ton conseil lui est soufflé juste avant sa PROCHAINE réponse, quand l'interlocuteur aura reparlé : donne ce qui restera vrai quoi qu'il "
    "dise, ou un conseil conditionnel (« S'il reparle du prix : … »). Ne commente pas ce que l'agent vient de dire.\n"
    "Ce qu'il fait déjà seul, inutile de le lui dire : saluer la personne par son prénom, la tutoyer ou la vouvoyer, vérifier le stock et la "
    "date dans l'ERP avant de s'engager, demander le numéro de bon, relire la commande et attendre un oui avant de valider, ne proposer aucun "
    "remplacement qui n'est pas prévu, transmettre une demande de remise au commercial.\n"
    "Ce que tu lui apportes, c'est ce qui rend l'appel PERSONNEL et qu'il ne peut pas deviner : ce à quoi cette personne tient, ce qui l'agace "
    "et qu'un mot désamorce, un engagement ou un dossier en cours à évoquer, une habitude de la maison (réservation de fêtes, produit pris "
    "d'ordinaire et absent aujourd'hui), le rythme et le ton qui lui conviennent. Donne l'élément précis à glisser, pas la phrase toute faite, jamais de phrase entre guillemets. "
    "Si seule la phrase d'accueil a été dite, ne parle pas de l'accueil : dis ce qu'il faut avoir en tête pour cet appel.",
    "sales": "Celui que tu conseilles est un commercial de la maison, qui peut négocier. Sers-toi des chiffres de la fiche (marge de manœuvre, "
    "plancher, alternatives, historique des négociations) pour lui dire jusqu'où aller et quoi demander en échange.",
}


def system_prompt(fiche: dict, audience: str = "agent") -> str:
    """fiche["person"] = who is actually on the line ({name, role, speaks}), when the session knows it (caller ID, the
    contact of an outbound call): the fiche is the house's, and its first contact is not always the one who phones."""
    who = fiche.get("name") or "un interlocuteur"
    on_line = fiche.get("person") or {}
    contact, role = (on_line.get("name"), on_line.get("role")) if on_line.get("name") else (fiche.get("contact"), fiche.get("role"))
    if contact:
        who = f"{contact}{', ' + role if role else ''} ({who})"
    person = ""
    if on_line.get("name"):
        person = (f"\n\nLa personne en ligne est {on_line['name']}{', ' + role if role else ''}."
                  + (f" Sa façon de parler : {on_line['speaks']}" if on_line.get("speaks") else "")
                  + " La fiche est celle de sa maison : ce qui y est dit d'une autre personne ne vaut pas pour elle, et on ne la prend pas pour une autre.")  # fmt: skip
    call = ""
    if on_line.get("call"):
        call = (f"\n\n# Cet appel, tel que l'agent l'a sous les yeux\n{on_line['call']}\n\nCe qui précède vient de l'ERP : l'agent doit le proposer et "
                "l'annoncer tel quel. Ne lui conseille jamais le contraire, ne lui interdis pas ce que cet appel prévoit, et ne lui fais pas renvoyer "
                "au commercial ce qu'il peut régler lui-même. Tes conseils rendent cet appel personnel, ils n'en changent pas le but.")  # fmt: skip
    return SYSTEM.format(company=fiche.get("company") or "la maison", who=who, name=fiche.get("name") or "l'interlocuteur", fiche=fiche.get("text") or "(fiche vide)",
                         audience=AUDIENCE.get(audience, AUDIENCE["agent"]).format(rep=fiche.get("salesRep") or "son commercial"), person=person, call=call)  # fmt: skip


def user_prompt(turns: list[dict], given: list[dict]) -> str:
    label = {"us": "NOUS", "them": "EUX", "note": "NOTE"}
    out = ["# La conversation jusqu'ici"] + [f"{label.get(t['speaker'], 'NOTE')} : {t['text']}" for t in turns[-12:]]
    if given:
        out += ["# Conseils déjà donnés pendant cet appel"] + [f"- {t['text']}" for t in given[-8:]]
    if any(t["speaker"] == "them" for t in turns):
        out.append("Que doit faire le commercial à sa prochaine prise de parole ?")
    else:  # only our greeting so far: nothing to say about the greeting itself
        out.append("L'appel commence, seule notre première phrase a été dite. Que doit-il avoir en tête pour cet appel (rien sur l'accueil, déjà fait) ?")
    return "\n".join(out)


def parse_tips(text: str) -> list[dict]:
    """« TYPE | conseil | raison » lines → tips. Anything else (RIEN, chatter) gives nothing."""
    tips = []
    for raw in (text or "").splitlines():
        parts = [p.strip(" *-•\t") for p in raw.split("|")]
        kind = KINDS.get(parts[0].upper()) if parts else None
        if kind and len(parts) >= 2 and len(parts[1]) > 5:
            tips.append({"kind": kind, "text": parts[1], **({"why": parts[2]} if len(parts) > 2 and parts[2] else {})})
    return tips[:MAX_TIPS]


async def advise(fiche: dict, turns: list[dict], given: list[dict] | None = None, audience: str = "agent") -> list[dict]:
    """One coach answer for this point of the conversation (no state)."""
    llm = get_coach_llm_client()
    if llm.provider == "mock":
        return []
    request = LLMRequest(system=system_prompt(fiche, audience), messages=[ChatMessage(role="user", content=user_prompt(turns, given or []))], max_tokens=MAX_TOKENS)
    text = ""
    async for ev in llm.stream(request):
        if isinstance(ev, LLMText):
            text += ev.delta
    return parse_tips(text)


async def load_fiche(party_type: str, party_id: str) -> dict:
    return await ErpClient("ai_chat", "Conseiller").get(f"/api/fiches/{enc(party_type)}/{enc(party_id)}/coach-input")


# ── Live feed to the page: one stream per client / supplier ──

_live: dict[str, dict] = {}  # "client|cli_0001" → {"tips": [...], "live": bool}
_subscribers: dict[str, set[asyncio.Queue]] = {}
_tasks: set[asyncio.Task] = set()


def _key(party_type: str, party_id: str) -> str:
    return f"{party_type}|{party_id}"


def state(party_type: str, party_id: str) -> dict:
    cur = _live.get(_key(party_type, party_id)) or {}
    return {"type": "state", "live": bool(cur.get("live")), "tips": list(cur.get("tips") or [])}


def subscribe(party_type: str, party_id: str) -> asyncio.Queue:
    q: asyncio.Queue = asyncio.Queue()
    _subscribers.setdefault(_key(party_type, party_id), set()).add(q)
    return q


def unsubscribe(party_type: str, party_id: str, q: asyncio.Queue) -> None:
    _subscribers.get(_key(party_type, party_id), set()).discard(q)


def _publish(key: str, event: dict) -> None:
    for q in _subscribers.get(key, ()):
        q.put_nowait(event)


class Coach:
    """The coach of one conversation (held by its CallRecorder). listen() each time our side has spoken."""

    def __init__(self) -> None:
        self.key: str | None = None  # who the call is with ("client|cli_0001"); None until known
        self.fiche: dict | None = None
        self.tips: list[dict] = []  # everything said during this call
        self.pending: list[dict] = []  # not yet whispered to the agent
        self._task: asyncio.Task | None = None

    def listen(self, who: dict, turns: list[dict], person: dict | None = None) -> None:
        """A turn just ended. Think in the background; a newer turn makes the older thought pointless.
        person = who is on the line and what the call is ({name, role, speaks, call}), as far as the session knows."""
        if not settings.coach or not who.get("partyId") or get_coach_llm_client().provider == "mock":
            return
        if self._task and not self._task.done():
            self._task.cancel()
        self._task = asyncio.create_task(self._think(who["partyType"], who["partyId"], [dict(t) for t in turns], person))
        _tasks.add(self._task)
        self._task.add_done_callback(_tasks.discard)

    async def _think(self, party_type: str, party_id: str, turns: list[dict], person: dict | None = None) -> None:
        key, t0 = _key(party_type, party_id), time.perf_counter()
        try:
            if key != self.key or self.fiche is None:  # first sentence of this call (or the caller was just recognised)
                self.end()
                self.fiche = await load_fiche(party_type, party_id)
                self.key = key
                _live[key] = {"live": True, "tips": []}
                _publish(key, {"type": "state", "live": True, "tips": []})
            if person:
                self.fiche = {**self.fiche, "person": person}
            tips = await advise(self.fiche, turns, self.tips)
            ms = int((time.perf_counter() - t0) * 1000)
            said = next((t["text"] for t in reversed(turns) if t["speaker"] == "them"), "")
            tips = [{**t, "ms": ms, "turn": len(turns), "after": said[:160]} for t in tips]
            if not tips:
                _publish(key, {"type": "heard", "ms": ms})  # the page shows the coach listened and had nothing to add
                return
            self.tips += tips
            self.pending = (self.pending + tips)[-MAX_TIPS - 1 :]  # advice not whispered yet (the caller was quicker) is not lost
            _live[key]["tips"] = list(self.tips)
            _publish(key, {"type": "tips", "tips": tips})
        except asyncio.CancelledError:
            raise
        except Exception:
            print("[coach] conseil impossible :", flush=True)
            traceback.print_exc()

    def briefing(self) -> list[dict]:
        """What the agent keeps in mind for the rest of this call: the latest advice, newest last (COACH_TO_AGENT=0: nothing)."""
        return list(self.tips[-BRIEF_TIPS:]) if settings.coach_to_agent else []

    def whisper(self, heard: str) -> str:
        """What the agent's model reads as the caller's sentence: the sentence, plus the coach's note when there is one.
        The note is consumed: each piece of advice is whispered once."""
        if not settings.coach_to_agent or not settings.coach_live or not self.pending:
            return heard
        note = coach_note(self.pending)
        self.pending = []
        return f"{heard}\n\n{note}"

    def end(self) -> None:
        """The call is over (or the caller changed): the page is told, the next call starts clean."""
        if self._task and not self._task.done() and self._task is not asyncio.current_task():
            self._task.cancel()
        if self.key:
            _live[self.key] = {"live": False, "tips": list(self.tips)}
            _publish(self.key, {"type": "end"})
        self.key, self.fiche, self.tips, self.pending = None, None, [], []
