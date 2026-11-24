"""Fiche relation: one living sheet per client and per supplier, to talk to them the way they expect and to negotiate well.

It has three layers, shown together and told apart by their origin:

    computed   figures and levers recomputed from the ERP on every read (services/fiche_signals.py): margin room per product,
               how each past price increase went, payment behaviour, cheaper alternative suppliers…        no model
    context    what the company already wrote down about them (context entries, CRM notes, open files)      no model
    call /     what was LEARNED: after each call the AI service reads the call record against the current fiche and sends
    history    a few operations (add / reinforce / revise / retire). Each one must quote a sentence that was really said:
               `apply` checks the quote against the record and refuses the operation otherwise.

    GET  /api/fiches/{type}/{id}                 the full fiche (figures, sections, last calls, change log)
    GET  /api/fiches/{type}/{id}/brief           the few lines to know before picking up (for a prompt or a screen)
    GET  /api/fiches/{type}/{id}/analysis-input  what the analyst model is given (current fiche + one call, or the history)
    POST /api/fiches/{type}/{id}/apply           the analyst's operations → checked, applied, logged; version + 1
    POST /api/fiches/{type}/{id}/insights        a person adds a line          DELETE …/insights/{insightId}  retires one
"""

from __future__ import annotations

import json
import re

from app import crud
from app.core.activity import Ctx, log_event, now, today
from app.core.db import Doc, get_meta, transactional
from app.core.errors import bad_request, not_found
from app.core.utils import compact, normalize, to_date
from app.services import call_records, client_events, supplier_events
from app.services import fiche_signals as signals
from app.services.fiche_store import PARTY_TYPES, SECTION_IDS, SECTIONS, key, learned_lines, stored

ORIGIN_RANK = {"call": 0, "manual": 0, "history": 1, "context": 2, "computed": 3}
MAX_OPS = 12
MOODS = ("satisfied", "neutral", "irritated", "angry")


def _party(party_type: str, party_id: str) -> Doc:
    if party_type not in PARTY_TYPES:
        raise bad_request("invalid_party", f"Type inconnu : {party_type} (client | supplier)")
    return (crud.clients if party_type == "client" else crud.suppliers).require(party_id)


# ───────── Layer « context »: what is already written about them ─────────


def _lines(body: str) -> list[str]:
    return [l.strip(" -") for l in (body or "").splitlines() if l.strip(" -")]


def _sentences(text: str) -> list[str]:
    # a sentence ends where the next one starts with a capital: « Livré mar., ven. » stays one sentence
    return [s.strip() for s in re.split(r"(?<=[.!?])\s+(?=[A-ZÀ-Ý«])", text or "") if len(s.strip()) > 3]


def seed_insights(party_type: str, party: Doc) -> list[Doc]:
    """The fiche before any call: the company's own notes, sorted into the fiche's sections. Ids are stable
    ("ctx:<entry>:<n>"), so a fiche that is not stored yet and its first stored version name the same lines."""
    out: list[Doc] = []

    def add(entry: Doc, n: int, section: str, text: str, why: str | None = None) -> None:
        text = text.strip()
        if text:
            at = to_date(entry.get("updatedAt") or entry.get("createdAt") or today())
            out.append(compact({
                "id": f"ctx:{entry['id']}:{n}", "section": section, "text": text, "why": why, "origin": "context", "status": "active",
                "strength": 2, "seen": 1, "firstSeenAt": at, "lastSeenAt": at,
                "evidence": [{"kind": "context", "ref": entry["id"], "label": entry["title"]}],
            }))  # fmt: skip

    entries = sorted((e for e in crud.context_entries.rows.values() if e.get("entityType") == party_type and e.get("entityId") == party["id"]), key=lambda e: e["id"])
    for e in entries:
        title, body = e.get("title") or "", e.get("body") or ""
        if title == "Comment leur parler":
            for n, l in enumerate(_lines(body)):
                add(e, n, "talk", l)
        elif title == "Ce qui les agace":
            for n, l in enumerate(_lines(body)):
                add(e, n, "irritants", l)
        elif title == "Négociation":
            for n, l in enumerate(_lines(body)):
                add(e, n, "negotiation", l)
        elif e.get("kind") == "relationship":  # « Les personnes et leur façon de parler »
            person, n, rows = "", 0, body.splitlines()
            for k, raw in enumerate(rows):
                m = re.match(r"^- \*\*(.+?)\*\* — ([^·]+)", raw)
                if m:
                    person = f"{m[1]} ({m[2].strip()})"
                    continue
                how = re.match(r"^\s+- Comment il/elle parle : (.+)", raw)
                if how and person:
                    nxt = rows[k + 1] if k + 1 < len(rows) else ""
                    tics = nxt.split(":", 1)[1].strip() if "Tics" in nxt and ":" in nxt else None
                    add(e, n, "talk", f"{person} : {how[1].strip()}", f"Ses phrases : {tics}" if tics else None)
                    n += 1
        elif title == "Ce qu'ils achètent et comment":
            first = _sentences(body.split("\n\n")[0])
            if first:
                add(e, 0, "talk", first[0])
        elif title == "Dernières notes CRM":
            for n, l in enumerate(_lines(body)):
                m = re.match(r"^(\d{2}/\d{2}/\d{4}), (.+?) : (.+)$", l)
                add(e, n, "values", m[3] if m else l, f"note CRM du {m[1]}, {m[2]}" if m else "note CRM")
        elif title.startswith("Dossier ouvert"):
            paras = [p.strip() for p in body.split("\n\n") if p.strip()]
            what = _sentences(paras[1])[0] if len(paras) > 1 and _sentences(paras[1]) else ""
            add(e, 0, "commitments", f"{title.split(':', 1)[1].strip()} — {what}"[:240] if what else title.split(":", 1)[1].strip(), paras[0] if paras else None)
        elif title == "Qui ils sont" and party_type == "client":
            paras = [p.strip() for p in body.split("\n\n") if p.strip()]
            if len(paras) > 1:
                add(e, 0, "values", f"À se rappeler : {paras[1]}"[:260])
    if party_type == "client" and party.get("preferences"):
        fake = {"id": f"pref_{party['id']}", "title": "Préférences de la fiche client", "createdAt": party.get("createdAt")}
        for n, s in enumerate(_sentences(party["preferences"])):
            add(fake, n, "values", s)
    return out


# ───────── Reading ─────────


def _doc(party_type: str, party: Doc) -> Doc:
    """The stored fiche, or the one it would start from (version 0, nothing written)."""
    cur = stored(party_type, party["id"])
    if cur:
        return cur
    return {"id": key(party_type, party["id"]), "partyType": party_type, "partyId": party["id"], "version": 0, "seq": 0,
            "insights": seed_insights(party_type, party), "changelog": []}  # fmt: skip


def _figures(party_type: str, party: Doc) -> tuple[Doc, list[Doc], list[Doc]]:
    if party_type == "client":
        sig = signals.client_signals(party)
        return sig, signals.client_kpis(sig), signals.client_levers(sig)
    sig = signals.supplier_signals(party)
    return sig, signals.supplier_kpis(sig), signals.supplier_levers(sig)


def _active(doc: Doc) -> list[Doc]:
    return [i for i in doc.get("insights") or [] if i.get("status") == "active"]


def _ordered(items: list[Doc]) -> list[Doc]:
    """Learned from calls first, then from the history, then the house notes; newest first inside each group."""
    rows = sorted(items, key=lambda i: i.get("lastSeenAt") or "", reverse=True)
    return sorted(rows, key=lambda i: ORIGIN_RANK.get(i.get("origin"), 9))


def _auto_brief(party: Doc, sections: dict[str, list[Doc]]) -> str:
    """Two or three sentences built by code when no call has written a brief yet."""
    contact = (party.get("contacts") or [{}])[0]
    parts = []
    for section, lead in (("talk", ""), ("irritants", "À éviter : "), ("negotiation", "Pour négocier : ")):
        first = next(iter(sections.get(section) or []), None)
        if first:
            text = first["text"].rstrip(".")
            parts.append(f"{lead}{text[0].lower() + text[1:] if lead else text}.")
    if contact.get("name") and not (parts and parts[0].startswith(contact["name"])):
        parts.insert(0, f"{contact['name']}, {contact.get('role') or 'contact principal'}.")
    return " ".join(parts)


def get_fiche(party_type: str, party_id: str) -> Doc:
    party = _party(party_type, party_id)
    doc = _doc(party_type, party)
    sig, kpis, levers = _figures(party_type, party)
    by_section: dict[str, list[Doc]] = {s: [] for s in SECTION_IDS}
    for i in _ordered(_active(doc)) + levers:
        by_section.setdefault(i["section"], []).append(i)
    records = call_records.list_records(party_type, party_id, limit=8)
    contact = (party.get("contacts") or [{}])[0]
    learned = [i for i in _active(doc) if i.get("origin") in ("call", "manual", "history")]
    return compact({
        "partyType": party_type, "partyId": party_id, "name": party["name"], "city": party.get("city"),
        "contact": compact({"name": contact.get("name"), "role": contact.get("role"), "phone": contact.get("phone")}) or None,
        "version": doc.get("version", 0), "updatedAt": doc.get("updatedAt"), "historyPassAt": doc.get("historyPassAt"),
        "brief": doc.get("brief") or _auto_brief(party, by_section), "briefSource": "call" if doc.get("brief") else "auto",
        "kpis": [compact(k) for k in kpis], "signals": sig,
        "sections": [{"id": s, "label": label, "items": by_section.get(s) or []} for s, label in SECTIONS],
        "calls": records, "changelog": list(reversed(doc.get("changelog") or []))[:15],
        "basis": {
            "calls": sum(1 for r in crud.call_records.rows.values() if r.get("partyType") == party_type and r.get("partyId") == party_id),
            "events": sig.get("events", 0), "learned": len(learned),
            "orders12m": sig.get("orders12m", 0),
        },
    })  # fmt: skip


def brief(party_type: str, party_id: str, limit: int = 9) -> Doc:
    """What to know before picking up, as a few lines: learned from calls first, then the house notes, then two levers.
    Meant for a prompt (the future live coach, a call brief) or a small screen."""
    f = get_fiche(party_type, party_id)
    lines: list[str] = [f"[appris] {t}" for t in learned_lines(party_type, party_id, 4)]
    seen = {l.split("] ", 1)[1] for l in lines}
    for section, tag, n in (("commitments", "en cours", 2), ("talk", "ton", 2), ("irritants", "à éviter", 2), ("negotiation", "négociation", 3), ("risks", "vigilance", 1)):
        for i in next(s["items"] for s in f["sections"] if s["id"] == section)[:n]:
            if i["text"] not in seen and len(lines) < limit:
                lines.append(f"[{tag}] {i['text']}")
                seen.add(i["text"])
    return {"partyType": party_type, "partyId": party_id, "name": f["name"], "version": f["version"], "headline": f["brief"], "lines": lines,
            "text": f["brief"] + "\n" + "\n".join(f"- {l}" for l in lines)}  # fmt: skip


def coach_input(party_type: str, party_id: str, per_section: int = 6) -> Doc:
    """GET /api/fiches/{type}/{id}/coach-input — the whole fiche as text for the live coach (services/coach.py in the AI
    service): every section with its lines, the numbers behind the computed ones, and the six figures."""
    party = _party(party_type, party_id)
    f = get_fiche(party_type, party_id)
    origin = {"call": "appris en appel", "history": "historique", "manual": "équipe", "context": "maison", "computed": "calculé"}
    out = [f"À savoir : {f['brief']}"]
    for s in f["sections"]:
        if s["items"]:
            out.append(f"## {s['label']}")
            out += [f"- {i['text']}" + (f" ({i['why']})" if i.get("why") and i["origin"] == "computed" else "") + f" [{origin.get(i['origin'], i['origin'])}]"
                    for i in s["items"][:per_section]]  # fmt: skip
    out.append("## Chiffres de l'ERP")
    out.append(signals.digest(f["kpis"]))
    contact = f.get("contact") or {}
    return compact({"partyType": party_type, "partyId": party_id, "name": f["name"], "contact": contact.get("name"), "role": contact.get("role"),
                    "salesRep": party.get("salesRep"), "company": get_meta().get("company") or "le grossiste", "version": f["version"],
                    "headline": f["brief"], "text": "\n".join(out)})  # fmt: skip


_HISTORY_PER_TYPE, _HISTORY_MAX = 8, 40


def _history_events(party_type: str, party_id: str) -> list[Doc]:
    table, owner = (crud.client_events, "clientId") if party_type == "client" else (crud.supplier_events, "supplierId")
    labels = client_events.EVENT_TYPE_LABEL if party_type == "client" else supplier_events.SUPPLIER_EVENT_TYPE_LABEL
    rows = sorted((e for e in table.rows.values() if e[owner] == party_id), key=lambda e: e["at"], reverse=True)
    per_type: dict[str, int] = {}
    out = []
    for e in rows:
        if e.get("channel") == "voice_agent" or "enregistre" in (e.get("tags") or []):
            continue  # written during a recorded call: that call is read on its own, with its transcript as proof
        per_type[e["type"]] = per_type.get(e["type"], 0) + 1
        if per_type[e["type"]] > _HISTORY_PER_TYPE or len(out) >= _HISTORY_MAX:
            continue
        text = f"{e['title']}. {e.get('description') or ''}" + (f" Suite donnée : {e['resolution']}" if e.get("resolution") else "")
        out.append({"ref": e["id"], "at": to_date(e["at"]), "type": labels.get(e["type"], e["type"]), "author": e.get("author"), "text": text.strip()})
    return out


def analysis_input(party_type: str, party_id: str, record_id: str | None = None) -> Doc:
    """Everything the analyst model needs, and nothing else: the current fiche (ids + text), the figures, and either one
    call record or the last events of the history."""
    party = _party(party_type, party_id)
    doc = _doc(party_type, party)
    _, kpis, levers = _figures(party_type, party)
    contact = (party.get("contacts") or [{}])[0]
    out: Doc = {
        "company": get_meta().get("company") or "le grossiste",
        "party": compact({"type": party_type, "id": party_id, "name": party["name"], "contact": contact.get("name"), "role": contact.get("role")}),
        "figures": signals.digest(kpis),
        "levers": [l["text"] for l in levers],
        "insights": [{"id": i["id"], "section": i["section"], "text": i["text"], "origin": i["origin"]} for i in _ordered(_active(doc))],
        "sections": [{"id": s, "label": label} for s, label in SECTIONS],
    }
    if record_id:
        rec = crud.call_records.require(record_id)
        if rec.get("partyType") != party_type or rec.get("partyId") != party_id:
            raise bad_request("record_mismatch", "Cet appel ne concerne pas cette fiche")
        out["record"] = call_records.record_summary(rec)
        out["turns"] = [{"speaker": t["speaker"], "text": t["text"]} for t in rec.get("turns") or []]
        out["actions"] = [compact({"tool": a.get("tool"), "ok": a.get("ok"), "summary": a.get("summary")}) for a in rec.get("actions") or []]
    else:
        out["events"] = _history_events(party_type, party_id)
    return out


# ───────── Writing: the analyst's operations, checked one by one ─────────


def quote_found(quote: str, texts: list[str]) -> bool:
    """Was this really said? Exact match once accents, case and punctuation are ignored; or, for a quote of four words
    and more, at least 85 % of its words inside one single turn (a transcript is never copied perfectly)."""
    q = normalize(quote or "")
    words = q.split(" ")
    if len(words) < 2:
        return False
    normalized = [normalize(t) for t in texts]
    if any(q in t for t in normalized) or q in " ".join(normalized):
        return True
    if len(words) < 4:
        return False
    return any(sum(1 for w in words if w in set(t.split(" "))) / len(words) >= 0.85 for t in normalized)


def _similar(a: str, b: str) -> bool:
    wa, wb = ({w for w in normalize(x).split(" ") if len(w) > 3} for x in (a, b))
    return bool(wa and wb) and len(wa & wb) / len(wa | wb) >= 0.6


def _copy(doc: Doc) -> Doc:
    return json.loads(json.dumps(doc))


@transactional
def apply(ctx: Ctx, party_type: str, party_id: str, input: Doc) -> Doc:
    """Apply a batch of operations to the fiche. Returns the change-log entry (what was added, confirmed, revised, retired
    and refused) and the new version. One call record is applied at most once."""
    party = _party(party_type, party_id)
    source = input.get("source") or "call"
    doc = _copy(_doc(party_type, party))
    at = now()
    record = crud.call_records.require(input["recordId"]) if input.get("recordId") else None
    if record and (record.get("partyType") != party_type or record.get("partyId") != party_id):
        raise bad_request("record_mismatch", "Cet appel ne concerne pas cette fiche")
    if record and any(c.get("recordId") == record["id"] for c in doc.get("changelog") or []):
        raise bad_request("already_applied", f"L'appel {record['id']} a déjà été pris en compte dans cette fiche")
    call_texts = [t["text"] for t in (record or {}).get("turns") or []]
    event_texts = {e["ref"]: e["text"] for e in _history_events(party_type, party_id)} if source == "history" else {}
    by_id = {i["id"]: i for i in doc["insights"]}
    entry: Doc = {"added": [], "reinforced": [], "revised": [], "retired": [], "rejected": []}

    def refuse(op: Doc, reason: str) -> None:
        entry["rejected"].append(compact({"op": op.get("op"), "id": op.get("id"), "text": op.get("text"), "quote": op.get("quote"), "reason": reason}))

    for op in (input.get("ops") or [])[:MAX_OPS]:
        kind, quote = op.get("op"), (op.get("quote") or "").strip()
        if source == "manual":
            evidence = {"kind": "manual", "label": ctx.actor_name or "Équipe", "at": at}
        elif source == "history":
            if op.get("ref") not in event_texts or not quote_found(quote, [event_texts[op["ref"]]]):
                refuse(op, "citation introuvable dans l'historique")
                continue
            evidence = {"kind": "event", "ref": op["ref"], "quote": quote, "at": at}
        else:
            if not record or not quote_found(quote, call_texts):
                refuse(op, "citation introuvable dans l'appel")
                continue
            evidence = {"kind": "call", "ref": record["id"], "quote": quote, "at": at}
        text = re.sub(r"\s+", " ", op.get("text") or "").strip()[:300]
        target = by_id.get(op.get("id") or "")
        if kind in ("reinforce", "revise", "retire") and (not target or target.get("status") != "active"):
            refuse(op, "ligne inconnue (les lignes calculées se recalculent seules)")
            continue
        if kind == "add":
            if op.get("section") not in SECTION_IDS or len(text) < 8:
                refuse(op, "section ou texte invalide")
                continue
            twin = next((i for i in _active(doc) if i["section"] == op["section"] and _similar(i["text"], text)), None)
            if twin:
                kind, target = "reinforce", twin  # already known: the call confirms it
            else:
                doc["seq"] = doc.get("seq", 0) + 1
                new = {"id": f"ins_{doc['seq']:04d}", "section": op["section"], "text": text, "origin": source, "status": "active",
                       "strength": max(1, min(3, int(op.get("strength") or 1))), "seen": 1, "firstSeenAt": at, "lastSeenAt": at, "evidence": [evidence]}  # fmt: skip
                doc["insights"].append(new)
                by_id[new["id"]] = new
                entry["added"].append({"id": new["id"], "section": new["section"], "text": text})
                continue
        assert target is not None
        if kind == "reinforce":
            target.update(seen=(target.get("seen") or 1) + 1, strength=min(3, (target.get("strength") or 1) + 1), lastSeenAt=at)
            target["evidence"] = [*(target.get("evidence") or []), evidence][-5:]
            entry["reinforced"].append({"id": target["id"], "section": target["section"], "text": target["text"]})
        elif kind == "revise":
            if len(text) < 8:
                refuse(op, "texte manquant")
                continue
            entry["revised"].append({"id": target["id"], "section": target["section"], "text": text, "before": target["text"]})
            target.update(previousText=target["text"], text=text, lastSeenAt=at, origin=source)
            target.pop("why", None)
            target["evidence"] = [*(target.get("evidence") or []), evidence][-5:]
        elif kind == "retire":
            target.update(status="retired", retiredAt=at, retiredReason=(op.get("reason") or "").strip()[:200] or None)
            target["evidence"] = [*(target.get("evidence") or []), evidence][-5:]
            entry["retired"].append(compact({"id": target["id"], "section": target["section"], "text": target["text"], "reason": target["retiredReason"]}))
        else:
            refuse(op, "opération inconnue")

    changed = sum(len(entry[k]) for k in ("added", "reinforced", "revised", "retired"))
    new_brief = re.sub(r"\s+", " ", input.get("brief") or "").strip()[:420]
    if new_brief and source != "manual":
        doc["brief"] = new_brief
    if source == "history":
        doc["historyPassAt"] = at
    doc["version"] = doc.get("version", 0) + 1
    doc["updatedAt"] = at
    doc.setdefault("createdAt", at)
    title = {"call": "Après l'appel", "history": "Lecture de l'historique", "manual": "Correction manuelle"}.get(source, source)
    entry = compact({
        "version": doc["version"], "at": at, "source": source, "title": title, "recordId": record["id"] if record else None,
        "summary": (input.get("summary") or "").strip()[:500] or None, "engine": input.get("engine"), "model": input.get("model"), "by": ctx.actor_name,
    }) | entry  # fmt: skip
    doc["changelog"] = [*(doc.get("changelog") or []), entry][-40:]
    crud.fiches.put(doc)

    if record:
        mood = input.get("mood") if input.get("mood") in MOODS else None
        analysis = compact({
            "at": at, "summary": entry.get("summary"), "outcome": (input.get("outcome") or "").strip()[:240] or None, "mood": mood,
            "engine": input.get("engine"), "model": input.get("model"), "ficheVersion": doc["version"],
            "added": len(entry["added"]), "reinforced": len(entry["reinforced"]), "revised": len(entry["revised"]),
            "retired": len(entry["retired"]), "rejected": len(entry["rejected"]),
        })  # fmt: skip
        crud.call_records.put({**record, "status": "analysed", "analysis": analysis})
        if entry.get("summary"):  # the call also lands in the relationship history everyone already reads
            way = "sortant" if record.get("direction") == "outbound" else "entrant"
            event = {
                "type": "call", "title": f"Appel {way} — {call_records.PURPOSE_LABEL.get(record.get('purpose') or 'other', 'appel')}",
                "description": entry["summary"] + (f" Issue : {analysis['outcome']}" if analysis.get("outcome") else ""),
                "channel": "voice_agent" if record.get("byAgent") else "phone", "author": record.get("agent"), "tags": ["enregistre"],
            }  # fmt: skip
            if party_type == "client":
                client_events.create_client_event(ctx, party_id, event)
            else:
                supplier_events.create_supplier_event(ctx, party_id, event)
    parts = [f"{len(entry[k])} {label}" for k, label in (("added", "appris"), ("reinforced", "confirmé(s)"), ("revised", "revu(s)"), ("retired", "retiré(s)")) if entry[k]]
    what = ", ".join(parts) if changed else "rien de nouveau à retenir"
    log_event(ctx, "fiche.updated", party_type, party_id, f"Fiche relation de {party['name']} — {title.lower()} : {what} (version {doc['version']})")
    return {"entry": entry, "version": doc["version"], "changed": changed}


def add_insight(ctx: Ctx, party_type: str, party_id: str, input: Doc) -> Doc:
    return apply(ctx, party_type, party_id, {"source": "manual", "ops": [{"op": "add", "section": input["section"], "text": input["text"], "strength": 3}]})


def retire_insight(ctx: Ctx, party_type: str, party_id: str, insight_id: str, reason: str | None = None) -> Doc:
    if insight_id.startswith("calc:"):
        raise bad_request("computed", "Cette ligne est calculée à partir de l'ERP : elle disparaît quand les chiffres changent")
    doc = _doc(party_type, _party(party_type, party_id))
    if not any(i["id"] == insight_id and i.get("status") == "active" for i in doc["insights"]):
        raise not_found("Ligne de fiche", insight_id)
    return apply(ctx, party_type, party_id, {"source": "manual", "ops": [{"op": "retire", "id": insight_id, "reason": reason or "retirée à la main"}]})
