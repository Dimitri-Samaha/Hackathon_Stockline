"""
The analyst: after a call, reads the call record against the current fiche relation and tells the ERP what changes.

    analyse_record(record_id)          one finished call → POST /api/fiches/{type}/{id}/apply (source "call")
    read_history(party_type, party_id) the past events of the relationship → same route (source "history"); run once per
                                       fiche, before its first call is analysed, or on demand from the fiche page

The model never writes the fiche: it returns a few operations (add / reinforce / revise / retire), each with a QUOTE of what
was said. The ERP checks every quote against the record and refuses the operations it cannot find (services/fiches.py in
the backend). The figures and the levers of the fiche are computed by the ERP; the model only reads them.

Off the voice path: this runs in the background once the call is over, so it never adds latency to a turn.
Without a real model (LLM_PROVIDER=mock) the call is still recorded and attached to the fiche; nothing is learned.
"""

import asyncio
import json
import re
import traceback

from app.clients import LLMRequest, LLMText
from app.clients.factory import get_fiche_llm_client
from app.schemas import ChatMessage
from app.tools import ErpClient
from app.tools.erp import enc

ANALYST = "Analyste des fiches"
MAX_TOKENS = 8000
WHO = {"client": ("un client", "ce client"), "supplier": ("un fournisseur", "ce fournisseur")}

OPS = """Opérations possibles :
{"op":"add","section":"…","text":"…","quote":"…","strength":1}     un fait nouveau
{"op":"reinforce","id":"…","quote":"…"}                             une ligne existante est confirmée
{"op":"revise","id":"…","text":"…","quote":"…"}                     une ligne existante est nuancée ou corrigée
{"op":"retire","id":"…","reason":"…","quote":"…"}                   une ligne n'est plus vraie, ou un engagement est tenu"""

SECTIONS = """Sections :
- talk : comment lui parler (tutoiement, rythme, qui décide, quand l'appeler, ce qu'il aime entendre)
- values : ce qui compte pour lui, ce qu'il attend de nous
- irritants : ce qui l'agace, ce qui s'est mal passé pour lui
- negotiation : comment il négocie (ce qu'il demande, ses arguments, le concurrent ou le volume qu'il cite, ce qu'il accepte ou refuse, quand il cède), écrit comme un conseil pour la prochaine négociation
- commitments : ce que nous lui avons promis ou ce qu'il nous a promis, avec l'échéance
- opportunities : un besoin à venir, un produit qui l'intéresse, un événement chez lui
- risks : un signal de départ, de litige, d'impayé, de perte de confiance"""

RULES = """Règles :
- « quote » est obligatoire : un bout de phrase COPIÉ MOT POUR MOT depuis {source} (25 mots au plus). L'ERP vérifie chaque citation et rejette l'opération s'il ne la retrouve pas.
- N'écris que ce qui restera vrai et utile au PROCHAIN appel. Les quantités, les prix et les dates de la commande du jour sont déjà dans l'ERP : ne les recopie pas.
- La fiche le dit déjà ? Utilise reinforce, pas add. Les lignes dont l'identifiant commence par « calc: » sont calculées par l'ERP : n'y touche pas.
- « text » : une seule phrase de 25 mots au plus, concrète, en français. Pas de « il semble » : ce qui a été dit, et ce qu'il faut en faire.
- Seulement la relation commerciale. Rien sur la santé, la famille, les opinions ou la vie privée, même si c'est dit.
- « strength » : 1 = dit en passant, 2 = dit clairement, 3 = dit avec insistance ou plusieurs fois."""

CALL_SYSTEM = """Tu tiens à jour la « fiche relation » d'{a_party} de {company}, un grossiste alimentaire. Le commercial, l'acheteur ou l'agent vocal la lisent avant d'appeler, pour deux choses : que {this_party} soit content de nous, et négocier au mieux avec lui.

Tu reçois la fiche actuelle, quelques chiffres de l'ERP et la transcription d'un appel qui vient de se terminer (NOUS = notre côté, EUX = l'interlocuteur, NOTE = le compte rendu écrit par celui qui a passé l'appel). Dis ce que cet appel change dans la fiche.

Réponds par UN objet JSON et rien d'autre :
{{"summary":"l'appel en deux phrases, factuel","outcome":"ce qui a été décidé, en une phrase","mood":"satisfied|neutral|irritated|angry","brief":null,"ops":[]}}

{ops}
Six opérations au plus ; le plus souvent entre zéro et trois. Un appel qui n'apprend rien de durable donne "ops": [].

{sections}

{rules}
- « brief » : deux phrases « à savoir avant de décrocher la prochaine fois », seulement si cet appel change ce qu'il faut savoir en premier ; sinon null."""

HISTORY_SYSTEM = """Tu construis la « fiche relation » d'{a_party} de {company}, un grossiste alimentaire. Le commercial, l'acheteur ou l'agent vocal la lisent avant d'appeler, pour deux choses : que {this_party} soit content de nous, et négocier au mieux avec lui.

Tu reçois la fiche actuelle (notes de la maison et leviers calculés par l'ERP) et les événements passés de la relation : appels, visites, réclamations, négociations, demandes. Chaque événement a une référence entre crochets. Ajoute ce que cet historique apprend et que la fiche ne dit pas encore.

Réponds par UN objet JSON et rien d'autre : {{"ops":[]}}

Une seule opération possible :
{{"op":"add","section":"…","text":"…","ref":"la référence de l'événement","quote":"…","strength":1}}
Huit au plus. Cherche ce qui se répète : trois réclamations sur le même produit font une ligne, pas trois. Un événement banal (une visite sans contenu, un compliment) ne donne rien.

{sections}

{rules}"""


def render_fiche(inp: dict) -> str:
    who = inp["party"]
    head = f"# Fiche actuelle — {who['name']}" + (f" (contact : {who['contact']}{', ' + who['role'] if who.get('role') else ''})" if who.get("contact") else "")
    out = [head]
    for s in inp.get("sections") or []:
        rows = [i for i in inp.get("insights") or [] if i["section"] == s["id"]]
        out.append(f"## {s['id']} — {s['label']}")
        out += [f"[{i['id']}] {i['text']}" for i in rows] or ["(rien)"]
    if inp.get("levers"):
        out.append("## Leviers calculés par l'ERP (pour mémoire, non modifiables)")
        out += [f"- {l}" for l in inp["levers"]]
    out.append(f"# Chiffres de l'ERP\n{inp.get('figures') or '(aucun)'}")
    return "\n".join(out)


SPEAKER = {"us": "NOUS", "them": "EUX", "note": "NOTE"}


def render_call(inp: dict) -> str:
    rec = inp.get("record") or {}
    way = "sortant" if rec.get("direction") == "outbound" else "entrant"
    out = [f"# L'appel ({way}, {rec.get('purposeLabel') or 'appel'}, mené par {rec.get('agent') or 'nous'})"]
    out += [f"{SPEAKER.get(t['speaker'], 'NOTE')} : {t['text']}" for t in inp.get("turns") or []]
    actions = [a for a in inp.get("actions") or [] if a.get("summary")]
    if actions:
        out.append("# Ce qui a été écrit dans l'ERP pendant l'appel")
        out += [f"- {a['summary']}" for a in actions]
    return "\n".join(out)


def render_history(inp: dict) -> str:
    out = ["# Historique de la relation, du plus récent au plus ancien"]
    out += [f"[{e['ref']}] {e['at']} · {e['type']}" + (f" · {e['author']}" if e.get("author") else "") + f" : {e['text']}" for e in inp.get("events") or []]
    return "\n".join(out)


def parse_json(text: str) -> dict:
    """The model's answer as a dict: tolerates a ```json fence or a sentence around the object."""
    text = re.sub(r"^```(?:json)?\s*|\s*```$", "", (text or "").strip())
    start, end = text.find("{"), text.rfind("}")
    if start < 0 or end <= start:
        raise ValueError("pas d'objet JSON dans la réponse du modèle")
    data = json.loads(text[start : end + 1])
    if not isinstance(data, dict):
        raise ValueError("la réponse du modèle n'est pas un objet JSON")
    return data


OP_FIELDS = ("op", "id", "section", "text", "quote", "ref", "strength", "reason")


def clean_ops(raw) -> list[dict]:
    """Keep well-formed operations only (the ERP validates the rest: ids, sections, quotes)."""
    ops = []
    for op in raw if isinstance(raw, list) else []:
        if not isinstance(op, dict) or op.get("op") not in ("add", "reinforce", "revise", "retire"):
            continue
        row = {k: op[k] for k in OP_FIELDS if isinstance(op.get(k), str) and op[k].strip()}
        if isinstance(op.get("strength"), (int, float)) and not isinstance(op.get("strength"), bool):
            row["strength"] = max(1, min(3, int(op["strength"])))
        ops.append(row)
    return ops[:12]


def _text(value) -> str | None:
    return value.strip() if isinstance(value, str) and value.strip() and value.strip().lower() != "null" else None


async def ask(system: str, user: str) -> tuple[dict, str]:
    """One model call, no tools; returns (parsed JSON, "provider:model")."""
    llm = get_fiche_llm_client()
    # A generous budget: on models that think before answering, the thinking counts in max_tokens. With 1 500 the
    # answer came back empty (the whole budget went into thinking); the JSON itself is a few hundred tokens.
    request = LLMRequest(system=system, messages=[ChatMessage(role="user", content=user)], max_tokens=MAX_TOKENS)
    text = ""
    async for ev in llm.stream(request):
        if isinstance(ev, LLMText):
            text += ev.delta
    if not text.strip():
        raise ValueError(f"le modèle {llm.model} n'a rien répondu (budget de {MAX_TOKENS} tokens épuisé avant la réponse ?)")
    return parse_json(text), f"{llm.provider}:{llm.model}"


def _system(template: str, inp: dict, source: str) -> str:
    a_party, this_party = WHO.get(inp["party"]["type"], WHO["client"])
    return template.format(a_party=a_party, this_party=this_party, company=inp.get("company") or "le grossiste",
                           ops=OPS, sections=SECTIONS, rules=RULES.format(source=source))  # fmt: skip


def has_model() -> bool:
    return get_fiche_llm_client().provider != "mock"


async def read_history(party_type: str, party_id: str, erp: ErpClient | None = None) -> dict:
    """Build the learned part of a fiche from the past of the relationship (events of the last years)."""
    erp = erp or ErpClient("ai_chat", ANALYST)
    path = f"/api/fiches/{enc(party_type)}/{enc(party_id)}"
    inp = await erp.get(f"{path}/analysis-input")
    if not inp.get("events"):
        return await erp.post(f"{path}/apply", {"source": "history", "ops": [], "engine": "none"})
    if not has_model():
        return {"skipped": "aucun modèle configuré (LLM_PROVIDER=mock)"}
    data, model = await ask(_system(HISTORY_SYSTEM, inp, "le texte de l'événement cité"), f"{render_fiche(inp)}\n\n{render_history(inp)}")
    ops = [{**op, "op": "add"} for op in clean_ops(data.get("ops")) if op.get("ref")]
    return await erp.post(f"{path}/apply", {"source": "history", "ops": ops, "engine": "llm", "model": model})


async def catch_up(limit: int = 30) -> None:
    """At start-up: finish and analyse the calls a restart left behind (a call in progress when the service stopped, an
    analysis cut by a reload). A call is analysed at most once (the ERP refuses a second time), so this is safe to repeat."""
    erp = ErpClient("ai_chat", ANALYST)
    for _ in range(10):  # the ERP may still be starting
        try:
            pending = await erp.get("/api/call-records", {"status": "live,ended", "limit": limit})
            break
        except Exception:
            await asyncio.sleep(3)
    else:
        return
    for rec in reversed(pending):  # oldest first: a fiche learns its calls in order
        if rec.get("partyId") and rec.get("turnCount", 0) > 1:
            await analyse_record(rec["id"], erp)


async def analyse_record(record_id: str, erp: ErpClient | None = None, history_first: bool = True) -> dict:
    """A finished call → the fiche of the client / supplier it was with. Never raises: a failure is returned and logged,
    and the call stays recorded."""
    erp = erp or ErpClient("ai_chat", ANALYST)
    try:
        rec = await erp.get(f"/api/call-records/{enc(record_id)}")
        if rec.get("status") == "live":
            rec = await erp.post(f"/api/call-records/{enc(record_id)}/finish")
        if rec.get("status") == "analysed":
            return {"skipped": "déjà analysé"}
        if not rec.get("partyId"):
            return {"skipped": "appelant non identifié : appel enregistré, rattaché à aucune fiche"}
        heard = [t for t in rec.get("turns") or [] if t.get("speaker") in ("them", "note")]
        if not heard:
            return {"skipped": "personne n'a répondu : rien à apprendre"}
        path = f"/api/fiches/{enc(rec['partyType'])}/{enc(rec['partyId'])}"
        if not has_model():
            wrote = "; ".join(a["summary"] for a in rec.get("actions") or [] if a.get("summary"))
            return await erp.post(f"{path}/apply", {"source": "call", "recordId": record_id, "ops": [], "engine": "none",
                                                    "summary": wrote or f"Appel de {len(rec['turns'])} prises de parole, non analysé (aucun modèle configuré)."})  # fmt: skip
        if history_first:  # first analysed call of this fiche: read the past of the relationship once, before the call
            fiche = await erp.get(path)
            if not fiche.get("historyPassAt"):
                try:
                    await read_history(rec["partyType"], rec["partyId"], erp)
                except Exception:
                    print(f"[fiche] lecture de l'historique impossible pour {rec['partyId']} :", flush=True)
                    traceback.print_exc()
        inp = await erp.get(f"{path}/analysis-input", {"recordId": record_id})
        data, model = await ask(_system(CALL_SYSTEM, inp, "la transcription"), f"{render_fiche(inp)}\n\n{render_call(inp)}")
        body = {"source": "call", "recordId": record_id, "ops": clean_ops(data.get("ops")), "engine": "llm", "model": model}
        for field in ("summary", "outcome", "mood", "brief"):
            if value := _text(data.get(field)):
                body[field] = value
        result = await erp.post(f"{path}/apply", body)
        e = result.get("entry") or {}
        print(f"[fiche] {rec.get('partyName')} v{result.get('version')} : +{len(e.get('added') or [])} appris, {len(e.get('reinforced') or [])} confirmé(s), "
              f"{len(e.get('revised') or [])} revu(s), {len(e.get('retired') or [])} retiré(s), {len(e.get('rejected') or [])} refusé(s)", flush=True)  # fmt: skip
        return result
    except Exception as e:
        print(f"[fiche] analyse de l'appel {record_id} impossible :", flush=True)
        traceback.print_exc()
        return {"error": str(e) or type(e).__name__}
