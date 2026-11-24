"""Fiche relation — the stored part, with no dependency on other services (so the call briefs can read it).

One document per client or supplier, key "client|cli_0001": the insights learned from calls and history, the two-sentence
brief, and the change log. services/fiches.py builds the full fiche (figures, levers, sections) around it.
"""

from __future__ import annotations

from app import crud
from app.core.db import Doc

PARTY_TYPES = ("client", "supplier")
# Section order = reading order of the fiche. `learned` order = what an agent prompt takes first.
SECTIONS: list[tuple[str, str]] = [
    ("talk", "Comment lui parler"),
    ("values", "Ce qui compte pour lui"),
    ("irritants", "Ce qui l'agace"),
    ("negotiation", "Négocier"),
    ("commitments", "Engagements et dossiers en cours"),
    ("opportunities", "Opportunités"),
    ("risks", "Vigilance"),
]
SECTION_IDS = [s for s, _ in SECTIONS]
_LEARNED_ORDER = {s: i for i, s in enumerate(["commitments", "irritants", "talk", "negotiation", "values", "risks", "opportunities"])}


def key(party_type: str, party_id: str) -> str:
    return f"{party_type}|{party_id}"


def stored(party_type: str, party_id: str) -> Doc | None:
    return crud.fiches.get(key(party_type, party_id))


def learned_lines(party_type: str, party_id: str, limit: int = 5) -> list[str]:
    """What calls (or a salesperson's correction) taught us about this party, most useful first: the lines a call
    brief adds to the agent's prompt. Empty until a first call was analysed, so a fresh data pack changes nothing."""
    doc = stored(party_type, party_id)
    if not doc:
        return []
    rows = [i for i in doc.get("insights") or [] if i.get("status") == "active" and i.get("origin") in ("call", "manual")]
    rows.sort(key=lambda i: i.get("lastSeenAt") or "", reverse=True)  # newest first…
    rows.sort(key=lambda i: (_LEARNED_ORDER.get(i["section"], 9), -(i.get("seen") or 1)))  # …inside the most useful sections
    return [i["text"] for i in rows[:limit]]
