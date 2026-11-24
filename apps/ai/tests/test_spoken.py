"""What the TTS is given to say (agent/spoken.py): the writings a French voice reads badly, turned into words by code."""

import pytest

from app.agent.spoken import speakable


@pytest.mark.parametrize("text, said", [
    # weights and volumes written on a label
    ("bocal 350 g", "bocal de trois cent cinquante grammes"),
    ("bouteille 70 cl", "bouteille de soixante-dix centilitres"),
    ("lobe 500 g", "lobe de cinq cents grammes"),
    ("1 g", "un gramme"),
    # dates: day and month, never the year
    ("le 24/11", "le vingt-quatre novembre"),
    ("le 24/11/2026", "le vingt-quatre novembre"),
    ("livraison le 2026-11-25", "livraison le vingt-cinq novembre"),
    ("le 1/12", "le premier décembre"),
    # ranges
    ("selle de 1,2-1,8 kg", "selle d'un kilo deux cents à un kilo huit cents"),
    ("marcassin 15-20 kg", "marcassin de quinze à vingt kilos"),
    # feminine of "un"
    ("1 faisane", "une faisane"),
    ("21 pièces", "vingt et une pièces"),
    ("1 faisan", "un faisan"),
    ("avant 1 h", "avant une heure"),
    ("vers 21 h", "vers vingt et une heures"),
    # trade shorthand
    ("6 faisans PAC", "six faisans prêts à cuire"),
    ("1 faisan PAC", "un faisan prêt à cuire"),
    ("livré J+1", "livré le lendemain"),
    ("délai J+3", "délai trois jours après"),
    ("asperges 22+", "asperges calibre vingt-deux et plus"),
    ("-3 %", "moins trois pour cent"),
    ("240,60 € HT", "deux cent quarante euros soixante hors taxes"),
    ("14,80 €/pièce", "quatorze euros quatre-vingts la pièce"),
    # what already worked must still work
    ("2,5 kg", "deux kilos et demi"),
    ("54,82 € le kilo", "cinquante-quatre euros quatre-vingt-deux le kilo"),
    ("34 €/kg", "trente-quatre euros le kilo"),
    ("5 h 30", "cinq heures trente"),
    ("13 pièces", "treize pièces"),
    ("80 kg", "quatre-vingts kilos"),
    ("jeudi 26 novembre", "jeudi vingt-six novembre"),
])  # fmt: skip
def test_speakable(text, said):
    assert speakable(text) == said
