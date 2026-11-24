"""
The kinds of call the agent makes or takes. Each one is a subclass of VoiceCall (agent/voice.py) and adds only what
is its own: the mission (rules), the brief (rendered from what the ERP prepared) and the tools.

    ShortageClientCall     Le Régulateur → a client hit by a shortage          brief: GET /api/calls/{id}
    SupplierCall           Le Régulateur → the supplier                        brief: GET /api/calls/{id}
    ForecastSupplierCall   La prévision → the supplier, ahead of the shortage  brief: GET /api/calls/{id} (trigger "forecast")
    OrderDeskCall          a client phones to order, change, ask               brief: GET /api/intake/clients/{id}
    SupplierLineCall       a supplier phones                                   brief: GET /api/intake/suppliers/{id}

`voice_call_for(call, intake)` picks the class from the session state. The mission texts and the brief renderers live
next to each family (call_prompt.py for outbound, intake_prompt.py for inbound).
"""

from . import call_prompt, intake_prompt
from .voice import VoiceCall

# ───────── Outbound: the agent phones ─────────


class OutboundCall(VoiceCall):
    direction = "outbound"
    # An outbound call of Le Régulateur is scripted by the ERP (what to offer, what to accept), and its brief already holds
    # what the fiche says of the person. Measured on the ten scenarios, with the coach's advice in the agent's brief: three
    # scenarios failed (the agent asked a supplier for volumes and prices the mission does not ask for, and never recorded
    # the answer) and the model thought before most answers (median first word 2 s instead of 0,6 s). So: none.
    coach_kinds = ()
    first_line = "(Appel sortant : ton interlocuteur vient de décrocher. « Allô ? »)"
    opening_note = "Tu as déjà dit ta phrase d'ouverture (elle est dans la conversation) : ne te présente pas une deuxième fois."
    purpose = "pour régler une rupture de stock"

    def party(self) -> dict:
        return self.brief.get("client") or self.brief.get("supplier") or {}

    def opening(self, company: str) -> str:
        return self.brief.get("opening") or "Bonjour."

    def label(self) -> str:
        who = self.party()
        if self.brief.get("callback"):  # he phoned back before we reached him (recognised by his number)
            return f"Appel entrant : {who.get('contact') or 'le correspondant'} ({who.get('name', '?')}) rappelle"
        return f"Appel sortant : {who.get('contact') or 'le correspondant'} ({who.get('name', '?')}) décroche"

    def role(self, company: str, today_fr: str) -> str:
        if self.brief.get("callback"):
            return (f"Tu es l'agent vocal de {company}. Ton interlocuteur vient de rappeler la maison : tu cherchais à le joindre "
                    f"{self.purpose}. Tu parles français. Aujourd'hui : {today_fr}.")  # fmt: skip
        return f"Tu es l'agent vocal de {company}. Tu passes un appel téléphonique sortant {self.purpose}. Tu parles français. Aujourd'hui : {today_fr}."

    def closing_note(self) -> str:
        return f"Ta phrase d'ouverture, déjà dite : « {self.brief.get('opening', '')} »"

    def context(self) -> dict:
        return {"call_id": self.brief.get("id")}

    def subject_words(self) -> list[str]:
        s = self.brief.get("shortage") or {}
        return [w for w in (s.get("shortName"), s.get("name")) if w]


class ShortageClientCall(OutboundCall):
    kind = "shortage_client"
    coach_purpose = ("Appel sortant pour une rupture sur sa commande. L'agent DOIT lui proposer les solutions préparées par l'ERP ci-dessous (livraison plus "
                   "tard, produit de remplacement quand il y en a un, retrait de la ligne) et enregistrer son choix : ces solutions, leurs quantités, "
                   "leurs dates et leurs prix sont confirmés par l'ERP.")  # fmt: skip
    mission = call_prompt.CLIENT_RULES
    tool_names = ("resolve_call", "call_outcome", "check_product", "add_to_order")

    def brief_text(self, **resources) -> str:
        return call_prompt._client_brief(self.brief)

    def subject_words(self) -> list[str]:
        options = [o.get("productName") for o in self.brief.get("options") or [] if o.get("productName")]
        return [*super().subject_words(), *options]


class SupplierCall(OutboundCall):
    kind = "shortage_supplier"
    coach_purpose = ("Appel sortant à un fournisseur pour une rupture. L'agent doit obtenir une quantité, une date et une heure fermes, et il peut "
                   "accepter lui-même un prix jusqu'au maximum indiqué ci-dessous.")  # fmt: skip
    mission = call_prompt.SUPPLIER_RULES
    tool_names = ("record_supplier_answer", "call_outcome")

    def brief_text(self, **resources) -> str:
        return call_prompt._supplier_brief(self.brief)


class ForecastSupplierCall(SupplierCall):
    kind = "forecast_supplier"
    coach_purpose = ("Appel sortant à un fournisseur pour commander en avance, avant qu'une rupture arrive. L'agent doit obtenir une quantité, une date "
                   "et un prix fermes, et il peut accepter lui-même un prix jusqu'au maximum indiqué ci-dessous.")  # fmt: skip
    purpose = "pour commander en avance, avant qu’une rupture arrive"


# ───────── Inbound: the agent picks up ─────────


class InboundCall(VoiceCall):
    direction = "inbound"
    # Someone phones: nothing was prepared for this call but his fiche. The coach's advice is what makes it personal
    # (a reservation he makes every year, an open issue to mention, what annoys him), and the ERP checks whatever is written.
    coach_kinds = ("relation", "vente", "negociation", "attention")
    first_line = "(Appel entrant : le téléphone sonne, tu décroches.)"

    def party(self) -> dict:
        return self.brief.get("client") or self.brief.get("supplier") or {}

    def opening(self, company: str) -> str:
        return self.brief.get("opening") or f"{company}, bonjour."

    def label(self) -> str:
        who = self.party()
        if not who:
            return "Appel entrant : numéro inconnu"
        number = f", {self.brief['callerNumber']}" if self.brief.get("callerNumber") else ""
        return f"Appel entrant : {who.get('contact') or 'un contact'} ({who.get('name', '?')}{number})"


class OrderDeskCall(InboundCall):
    kind = "order_desk"
    coach_purpose = ("Appel entrant : un client commande, modifie sa commande ou pose une question. L'agent écrit la commande dans l'ERP, qui vérifie "
                   "le stock et les dates : ce que l'ERP accepte, il peut l'annoncer et l'enregistrer. Il ne valide rien lui-même : la commande attend "
                   "la validation d'une personne de l'équipe, et le client est prévenu à ce moment-là.")  # fmt: skip
    mission = f"{intake_prompt.ORDER_RULES}\n\n{intake_prompt.HOUSE_RULES}"
    tool_names = ("identify_caller", "order_add", "order_change", "order_confirm", "stock_price", "hand_over")

    def role(self, company: str, today_fr: str) -> str:
        return (
            f"Tu es l'agent vocal de {company}. Tu réponds au téléphone : un client appelle pour commander, ajouter, modifier ou "
            f"retirer quelque chose, ou poser une question. Tu parles français. Aujourd'hui : {today_fr}, tôt le matin."
        )

    @property
    def identified(self) -> bool:
        return bool(self.state.get("clientId"))

    def tools(self):
        # once the caller is known, identify_caller is taken out: a fast model calls it again « to be sure »
        return [t for t in super().tools() if not (self.identified and t.name == "identify_caller")]

    def brief_text(self, catalogue: list[dict] | None = None, **resources) -> str:
        who = intake_prompt.caller_section(self.brief) if self.brief else intake_prompt.UNKNOWN_CALLER
        return "\n\n".join(p for p in (who, intake_prompt.catalogue_section(catalogue or [])) if p)

    def context(self) -> dict:
        return {"intake": self.state}

    def subject_words(self) -> list[str]:
        return [l.get("name") for l in self.brief.get("usual") or [] if l.get("name")]


class SupplierLineCall(InboundCall):
    """A supplier phones the house (recognised by his number). The agent listens and takes the message for the buyer:
    it commits to nothing. If we were trying to reach him about a shortage, the session resumes that call instead."""

    kind = "supplier_line"
    coach_purpose = "Appel entrant d'un fournisseur : l'agent prend son message pour l'acheteur et ne s'engage sur rien."
    mission = intake_prompt.SUPPLIER_LINE_RULES
    tool_names = ("take_message",)

    def role(self, company: str, today_fr: str) -> str:
        return f"Tu es l'agent vocal de {company}. Tu réponds au téléphone : un fournisseur appelle. Tu parles français. Aujourd'hui : {today_fr}, tôt le matin."

    def brief_text(self, **resources) -> str:
        return intake_prompt.supplier_section(self.brief)

    def context(self) -> dict:
        return {"intake": self.state}


def voice_call_for(call: dict | None = None, intake: dict | None = None) -> VoiceCall | None:
    """The kind of call a voice session is in, from its state: an outbound call brief, or the inbound desk's state.
    None = the kit's general agent (no call)."""
    if call:
        if call.get("kind") == "client":
            return ShortageClientCall(call)
        return ForecastSupplierCall(call) if call.get("trigger") == "forecast" else SupplierCall(call)
    if intake is not None:
        brief = intake.get("brief") or {}
        return SupplierLineCall(brief, intake) if intake.get("supplierId") else OrderDeskCall(brief, intake)
    return None
