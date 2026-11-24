"""La prise de commande (inbound order desk): tool list, prompt and what the model gets back. Offline (no ERP, no model)."""

from app.agent.intake_prompt import build_intake_prompt
from app.tools import all_tools, call_tools, intake_tools
from app.tools.intake import brief_for_model, date_said, slim_order

BRIEF = {
    "client": {"id": "cli_0013", "name": "Domaine de Sologne", "contact": "Monique Robin", "role": "Chef exécutif", "city": "Salbris",
               "register": "vous", "rules": ["no_substitution", "quote_bon_number"], "salesRep": "Claire Brossier", "contacts": []},
    "account": {"canOrder": True},
    "delivery": {"default": "2026-12-01", "defaultLabel": "mardi 1 décembre", "minimumHt": 120.0, "deliveryFee": 18.0,
                 "slots": [{"date": "2026-11-25", "label": "demain mercredi"}, {"date": "2026-12-01", "label": "mardi 1 décembre", "usualDay": True}]},
    "orders": [{"orderId": "ord_1", "number": "CMD-2026-000001", "status": "confirmed", "deliveryLabel": "demain mercredi", "totalHt": 90.0,
                "lines": [{"productId": "prd_0018", "name": "pavé de cerf sous vide", "qty": 19.5, "unit": "kg", "short": True}],
                "belowMinimum": {"minimum": 120.0, "missing": 30.0, "deliveryFee": 18.0}}],
    "usual": [{"productId": "prd_0012", "name": "civet de chevreuil", "qty": 21.0, "unit": "kg"},
              {"productId": "prd_0018", "name": "pavé de cerf sous vide", "qty": 24.0, "unit": "kg", "available": 0}],
    "opening": "Gibiers de Sologne, bonjour Monique.",
}  # fmt: skip
CATALOGUE = [{"productId": "prd_0012", "name": "civet de chevreuil", "unit": "kg", "aliases": ["civet"], "category": "Venaison"}]


def test_order_tools_only_exist_in_an_order_call():
    desk = {t.name for t in intake_tools()}
    assert desk == {"identify_caller", "order_add", "order_change", "order_confirm", "stock_price", "hand_over"}
    assert not desk & {t.name for t in all_tools()}  # the general agent never sees them
    assert not desk & {t.name for t in call_tools("client")}  # nor an outbound call


def test_identify_caller_disappears_once_the_caller_is_known():
    assert "identify_caller" not in {t.name for t in intake_tools(identified=True)}
    assert len(intake_tools(identified=True)) == 5


def test_prompt_carries_the_caller_rules_and_stays_short():
    prompt = build_intake_prompt(BRIEF, "Gibiers de Sologne", "gibier et volaille fine", "mardi 24 novembre 2026 (2026-11-24)", CATALOGUE)
    assert "REFUSE TOUTE SUBSTITUTION" in prompt and "numéro de bon" in prompt
    assert "Vouvoie" in prompt and "TUTOIEMENT" not in prompt
    assert "demain mercredi (2026-11-25)" in prompt and "[jour habituel]" in prompt
    assert "EN RUPTURE" in prompt  # a line Le Régulateur still has to settle is not read back as sure
    assert "prd_0012 · civet de chevreuil · kg · civet" in prompt
    assert len(prompt) < 12_000  # ≈ 3 000 tokens with the full catalogue, against ≈ 27 000 for the general prompt
    unknown = build_intake_prompt(None, "Gibiers de Sologne", "", "mardi 24 novembre 2026", CATALOGUE)
    assert "identify_caller" in unknown and "Fiche de l'appelant" not in unknown


def test_tutoiement_comes_from_the_brief():
    brief = {**BRIEF, "client": {**BRIEF["client"], "register": "tu"}}
    assert "TUTOIEMENT OBLIGATOIRE" in build_intake_prompt(brief, "Gibiers de Sologne", "", "mardi 24 novembre 2026", [])


def test_what_the_model_reads_back():
    order = slim_order(BRIEF["orders"][0])
    assert order["lines"][0].startswith("19,5 kg de pavé de cerf sous vide (EN RUPTURE")
    assert "18 € de frais de port" in order["belowMinimum"] and order["delivery"] == "demain mercredi"
    brief = brief_for_model(BRIEF)
    assert brief["register"] == "vouvoiement" and "no_substitution" in brief["rules"]
    assert brief["usual"][1].endswith("(seulement 0 disponible)")


def test_the_day_the_caller_said_is_read_by_code():
    today = "2026-11-24"  # a Tuesday
    assert date_said("20 kilos de civet de sanglier pour demain, mais vous me faites 10 % dessus", today) == "2026-11-25"
    assert date_said("Pour après-demain, 6 faisans", today) == "2026-11-26"
    assert date_said("livrez-moi ça vendredi", today) == "2026-11-27"
    assert date_said("pour mardi", today) == "2026-12-01"  # never today
    assert date_said("comme mardi dernier", today) is None
    assert date_said("il m'en faut pour ce matin", today) is None
    assert date_said("le lendemain de la chasse", today) is None


def test_the_agent_records_and_a_person_validates():
    """The voice agent never validates an order: it records it, says it waits for validation and that the caller will be told."""
    from app.agent import call_prompt
    from app.agent.intake_prompt import ORDER_RULES

    for rules in (ORDER_RULES, call_prompt.CLIENT_RULES, call_prompt.SUPPLIER_RULES):
        assert "tu ne valides jamais" in rules
    assert "en attente de validation" in ORDER_RULES and "on le prévient dès qu'elle est validée" in ORDER_RULES
    assert "« C'est validé" not in ORDER_RULES and "Je valide ?" not in ORDER_RULES
    waiting = slim_order({"status": "to_validate", "deliveryLabel": "demain mercredi", "lines": [], "totalHt": 10})
    assert "en attente de validation" in waiting["status"]
    changed = slim_order({"status": "confirmed", "deliveryLabel": "demain mercredi", "lines": [], "totalHt": 10, "pendingChanges": ["Ajouté : 2 pièces"]})
    assert changed["status"] == "validée" and "en attente de validation" in changed["toValidate"]
    assert "toValidate" not in slim_order({"status": "confirmed", "deliveryLabel": "demain mercredi", "lines": [], "totalHt": 10})
