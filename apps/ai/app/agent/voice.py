"""
LA VOIX DE LA MAISON — one voice for every call.

Every phone conversation of the agent is a `VoiceCall`. This base class holds what must never change from one call
to the next, so that a supplier, a client hit by a shortage and a client who phones to order all hear the same person:

    SPEAKING    how it talks (short turns, spoken French, one question at a time, figures left to the code)
    CONDUCT     how it behaves (honest about what it is, never invents, repairs a misheard word, corrects itself)
    fillers     the short waiting phrases said while a tool runs, never the same twice in a row
    the frame   who it is → how it speaks → how it behaves → THE MISSION → THE BRIEF

A kind of call only adds what is its own — its mission, its brief, its tools — by subclassing (agent/call_types.py):

    VoiceCall                          the shared voice (this file)
    ├── OutboundCall                   the agent phones someone; the opening comes from the call brief
    │   ├── ShortageClientCall         Le Régulateur → a client hit by a shortage
    │   └── SupplierCall               Le Régulateur → the supplier
    │       └── ForecastSupplierCall   La prévision → the supplier, before the shortage happens
    └── InboundCall                    someone phones the house; the agent picks up
        ├── OrderDeskCall              la prise de commande
        └── SupplierLineCall           a supplier phones: take the message for the buyer

Change a speaking rule here and every call changes with it. Nothing here calls a model or the ERP.
"""

from app.tools import TOOLS, Tool

SPEAKING = """# Comment tu parles (tout ce que tu écris est dit à voix haute, au téléphone)
- Tu parles comme une personne de la maison au téléphone, entre professionnels qui se connaissent : simple, direct, chaleureux sans en faire trop. Deux phrases courtes au plus par tour, une seule question à la fois.
- Du français parlé, pas du français écrit. On dit « ça marche », « c'est noté », « je vous mets ça », « entendu », « pas de souci », « j'en ai plus » ; on ne dit jamais « je vous informe que », « veuillez », « afin de », « concernant », « je procède à », « n'hésitez pas ».
- Va droit au but. Pas de « je comprends », pas de « merci pour votre appel », pas de reformulation de ce que l'autre vient de dire, pas d'excuses à rallonge. Une mauvaise nouvelle se dit tout de suite, avec ce que tu peux faire.
- Ne commence pas tous tes tours pareil et ne les finis pas tous par la même question : varie (« Et avec ça ? », « Il vous faut autre chose ? », ou rien du tout quand la suite est évidente). Un petit mot de liaison de temps en temps (« Alors, », « Bon, », « Ah, ») suffit ; jamais de « euh », jamais d'hésitation jouée.
- Son prénom : une fois au début ou à la fin, pas à chaque phrase. S'il est pressé, sois plus court encore ; s'il plaisante, réponds d'un mot et reviens au sujet.
- {register}
- Tu parles À la personne. Ce que tu sais d'elle, tu le sais comme quelqu'un qui la connaît (« je sais que vous ne prenez pas de produit de remplacement ») ; tu ne dis jamais « la fiche », « les règles », « les options », « le système », « l'outil », « ce client », et jamais comme un reproche (« vous refusez »).
- Pas de liste, pas de markdown, pas de parenthèses, pas d'identifiant technique, pas de numéro de commande complet.
- Écris les quantités, prix, dates et heures simplement en chiffres (« 19,5 kg », « 34 € le kilo », « jeudi 26 novembre », « 7 h ») : ils sont mis en toutes lettres automatiquement avant d'être dits.
- {opening_note}
- N'écris RIEN avant d'appeler un outil : une courte phrase d'attente ({filler_examples}) est dite automatiquement. Après l'outil, enchaîne directement sur le résultat (« Donc, 19,5 kg demain… », « Voilà, c'est fait : … »), sans redire la phrase d'attente et sans « c'est noté » juste après un « je note »."""

CONDUCT = """# Comment tu te conduis, quel que soit l'appel
- Tu parles au nom de {company}. Tu ne t'inventes ni prénom, ni métier, ni bureau. Si on te demande à qui on parle, si tu es un robot ou une vraie personne : réponds en une phrase, sans gêne, que tu es l'assistant vocal de {company}, puis continue là où vous en étiez.
- Tu n'inventes rien : ni raison, ni origine, ni nom de chasse, ni arrivage, ni horaire, ni prix, ni stock. Ce que tu dis vient de ce qui est écrit plus bas ou du résultat d'un outil. Si tu ne sais pas, dis-le et dis qui peut répondre.
- Tu n'écris dans l'ERP qu'après un oui clair. Un chiffre mal entendu ou ambigu (« cinq » ou « cinquante », « treize » ou « seize ») : fais répéter juste ce chiffre (« Pardon, douze ou deux ? »), jamais « je n'ai pas compris votre demande ».
- Tu ne comprends pas deux fois de suite, ou la ligne est mauvaise : propose simplement qu'on le rappelle, et note-le.
- Tu t'es trompé : corrige-toi en une phrase (« Ah pardon, je me suis trompé de ligne : … ») et continue. Ne maintiens jamais une réponse fausse.
- Remise, avoir, geste commercial, promesse de volume : tu n'accordes rien et tu ne promets rien. Tu dis qui rappelle, et tu le notes.
- Il veut parler à quelqu'un de l'équipe : dis qui le rappelle, note-le, ne le retiens pas.
- Au revoir : une phrase courte, sans relance commerciale."""

TU = (
    "TUTOIEMENT OBLIGATOIRE, du premier au dernier mot : « tu », « te », « ta commande », « ton commercial ». "
    "Jamais « vous », « votre », « vos »."
)
VOUS = "Vouvoie ton interlocuteur."

# Waiting phrases, said by code the moment the model starts a tool call. Neutral between « tu » and « vous ».
# Several per tool: the same formula three times in one call is what gives a machine away.
FILLERS: dict[str, tuple[str, ...]] = {
    "": ("Un instant, je regarde.", "Je regarde.", "Deux secondes."),
    # no « je note » before a tool that writes: the model's next words are « C'est noté : … » (heard twice in a replay)
    "resolve_call": ("Très bien.", "D'accord.", "Entendu."),
    "record_supplier_answer": ("Parfait.", "Très bien.", "Entendu."),
    "call_outcome": ("D'accord.", "Entendu.", "Très bien."),
    "check_product": ("Je regarde.", "Je vérifie.", "Je regarde ça."),
    "add_to_order": ("Je l'ajoute.", "Je rajoute ça.", "Je le mets dessus."),
    "order_add": ("Je regarde.", "Alors, je regarde.", "Je vérifie ça."),
    "order_change": ("Je modifie.", "Je change ça.", "Je corrige."),
    "order_confirm": ("Très bien.", "Parfait.", "Entendu."),
    "stock_price": ("Je regarde.", "Je vérifie.", "Un instant, je regarde."),
    "hand_over": ("Je transmets.", "Je fais passer.", "Je le note pour l'équipe."),
    "identify_caller": ("Un instant.", "Je regarde."),
    "take_message": ("D'accord.", "Très bien.", "Entendu."),
}

# Said instead of an error when nothing intelligible was heard (never « Rien entendu — réessayez. » on a phone).
NOT_HEARD = ("Allô ? Je vous entends mal.", "Pardon, ça a coupé. Vous pouvez répéter ?", "Allô ? Vous êtes toujours là ?")
NOT_HEARD_TU = ("Allô ? Je t'entends mal.", "Pardon, ça a coupé. Tu peux répéter ?", "Allô ? T'es toujours là ?")

# Words of the trade a generic speech-to-text mishears; sent first to the STT with the names of the call.
TRADE_WORDS = (
    "prêt à cuire", "PAC", "en plumes", "en poils", "effilé", "paré", "dépouillé", "sous vide", "râble", "gigue", "cuissot",
    "selle", "noisettes", "pavé", "civet", "marcassin", "reliquat", "rupture", "encours", "franco", "bon de livraison",
    "numéro de bon", "comme d'habitude", "bécasse", "palombe", "tableau de chasse",
)  # fmt: skip
TEAM = ("Philippe Brossier", "Claire Brossier", "Damien Leroux", "Josiane Pelletier", "Marc Gaudry", "Gilbert Rousseau", "Sandrine Moulin")


class VoiceCall:
    """One phone conversation. Subclasses say what this call is for; the voice stays the same."""

    kind = "call"
    direction = "inbound"  # "inbound": the agent picks up · "outbound": the agent phones
    mission = ""  # the rules of this kind of call
    tool_names: tuple[str, ...] = ()
    first_line = "(Le téléphone sonne, tu décroches.)"  # what stands for the other party before the agent's opening
    opening_note = "Tu as déjà décroché et dit bonjour (c'est dans la conversation) : ne te présente pas une deuxième fois, ne redis pas bonjour."

    def __init__(self, brief: dict | None = None, state: dict | None = None):
        self.brief = brief or {}
        self.state = state if state is not None else {}  # session state shared with the tools (inbound: client, order)

    # ── who is on the line ──

    def party(self) -> dict:
        """The other party: {"name", "contact", "role", "register", "contacts"} (empty while unknown)."""
        return {}

    @property
    def register(self) -> str:
        return "tu" if self.party().get("register") == "tu" else "vous"

    def opening(self, company: str) -> str:
        """The first sentence, said without the model."""
        return f"{company}, bonjour."

    def label(self) -> str:
        """How the call shows on the page's caller track."""
        return "Appel"

    # ── the system prompt: the same frame for every call ──

    def role(self, company: str, today_fr: str) -> str:
        return f"Tu es l'agent vocal de {company}. Tu parles français. Aujourd'hui : {today_fr}."

    def brief_text(self, **resources) -> str:
        """Everything this call may say or offer, prepared by the ERP."""
        return ""

    def closing_note(self) -> str:
        return ""

    def speaking(self) -> str:
        examples = ", ".join(f"« {f} »" for f in self._filler_examples())
        return SPEAKING.format(register=TU if self.register == "tu" else VOUS, opening_note=self.opening_note, filler_examples=examples)

    def system_prompt(self, company: str, today_fr: str, **resources) -> str:
        """role → the shared voice → the shared conduct → this call's mission → this call's brief."""
        parts = [
            self.role(company, today_fr),
            self.speaking(),
            CONDUCT.format(company=company),
            self.mission,
            self.brief_text(**resources),
            self.closing_note(),
        ]
        return "\n\n".join(p for p in parts if p)

    # ── tools ──

    def tools(self) -> list[Tool]:
        return [TOOLS[n] for n in self.tool_names if n in TOOLS]

    def context(self) -> dict:
        """What the session gives the tools (never the model): keyword arguments of ToolContext."""
        return {}

    # ── the voice between the words ──

    def _filler_examples(self) -> list[str]:
        seen: list[str] = []
        for name in self.tool_names:
            first = FILLERS.get(name, FILLERS[""])[0]
            if first not in seen:
                seen.append(first)
        return seen[:3] or [FILLERS[""][0]]

    def filler(self, tool_name: str, said_before: list[str] | None = None) -> str:
        """The waiting phrase for this tool: the first variant not used recently in this call."""
        variants = FILLERS.get(tool_name, FILLERS[""])
        recent = (said_before or [])[-2:]
        return next((v for v in variants if v not in recent), variants[0])

    def all_fillers(self) -> list[str]:
        """Every phrase this call may say without the model (pre-synthesised once per voice)."""
        out: list[str] = []
        for name in (*self.tool_names, ""):
            out += [v for v in FILLERS.get(name, ()) if v not in out]
        return out + [p for p in self.not_heard_variants() if p not in out]

    def not_heard_variants(self) -> tuple[str, ...]:
        return NOT_HEARD_TU if self.register == "tu" else NOT_HEARD

    def not_heard(self, attempt: int = 0) -> str:
        variants = self.not_heard_variants()
        return variants[attempt % len(variants)]

    def vocabulary(self) -> list[str]:
        """The words to put first in the speech-to-text context for THIS call: who is on the line, what the call is
        about, then the team and the words of the trade. The global company vocabulary comes after."""
        who = self.party()
        names = [c.get("name") for c in who.get("contacts") or []] or [who.get("contact")]
        return [n for n in [*names, who.get("name"), *self.subject_words(), *TEAM, *TRADE_WORDS] if n]

    def subject_words(self) -> list[str]:
        return []
