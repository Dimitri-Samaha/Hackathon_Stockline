"""
Text → what the TTS should say. A French voice reads "19,5 kg" or "34 €/kg" badly; "dix-neuf kilos et demi" and
"trente-quatre euros le kilo" sound like a person. `speakable()` is applied to every sentence just before the TTS
(services/voice_session.py, Speaker), so the model can keep writing plain digits and the transcript stays readable.
Deterministic code: no model call, no latency.
"""

import re

_UNITS = ["zéro", "un", "deux", "trois", "quatre", "cinq", "six", "sept", "huit", "neuf", "dix",
          "onze", "douze", "treize", "quatorze", "quinze", "seize"]  # fmt: skip
_TENS = {20: "vingt", 30: "trente", 40: "quarante", 50: "cinquante", 60: "soixante"}


def _below_100(n: int) -> str:
    if n < 17:
        return _UNITS[n]
    if n < 20:
        return "dix-" + _UNITS[n - 10]
    if n < 70:
        tens, unit = n // 10 * 10, n % 10
        return _TENS[tens] if unit == 0 else f"{_TENS[tens]} et un" if unit == 1 else f"{_TENS[tens]}-{_UNITS[unit]}"
    if n < 80:
        return "soixante et onze" if n == 71 else "soixante-" + _below_100(n - 60)
    return "quatre-vingts" if n == 80 else "quatre-vingt-" + _below_100(n - 80)


def number_words(n: int) -> str:
    """0 … 999 999 in French words: 21 → "vingt et un", 80 → "quatre-vingts", 1 250 → "mille deux cent cinquante"."""
    if n < 0:
        return "moins " + number_words(-n)
    if n < 100:
        return _below_100(n)
    if n < 1000:
        hundreds, rest = divmod(n, 100)
        head = "cent" if hundreds == 1 else f"{_UNITS[hundreds]} cent"
        return (head + ("s" if hundreds > 1 else "")) if rest == 0 else f"{head} {_below_100(rest)}"
    if n < 1_000_000:
        thousands, rest = divmod(n, 1000)
        head = "mille" if thousands == 1 else re.sub(r"(vingt|cent)s$", r"\1", number_words(thousands)) + " mille"
        return head if rest == 0 else f"{head} {number_words(rest)}"
    return str(n)


def decimal_words(whole: str, frac: str | None) -> str:
    """"19", "5" → "dix-neuf virgule cinq"."""
    out = number_words(int(whole))
    if frac and int(frac) != 0:
        out += " virgule " + (number_words(int(frac)) if not frac.startswith("0") else " ".join(number_words(int(d)) for d in frac))
    return out


def _kilos(m: re.Match) -> str:
    whole, frac = int(m[1]), (m[2] or "").ljust(1, "0")
    grams = round(float(f"0.{frac}") * 1000) if m[2] else 0
    unit = "kilo" if whole < 2 else "kilos"
    if grams == 0:
        return f"{number_words(whole)} {unit}"
    if whole == 0:
        return f"{number_words(grams)} grammes"
    if grams == 500:
        return f"{number_words(whole)} {unit} et demi"
    return f"{number_words(whole)} {unit} {number_words(grams)}"


def _euros(m: re.Match) -> str:
    whole, cents = int(m[1]), int((m[2] or "0").ljust(2, "0")[:2])
    out = f"{number_words(whole)} euro{'s' if whole >= 2 else ''}"
    return out if cents == 0 else f"{out} {number_words(cents)}"


def feminine(words: str) -> str:
    """"un" → "une", "vingt et un" → "vingt et une" (before a feminine noun: une faisane, vingt et une pièces)."""
    return words + "e" if words == "un" or words.endswith((" et un", "-un")) else words


def _time(m: re.Match) -> str:
    hour, minutes = int(m[1]), int(m[2] or 0)
    if hour > 23 or minutes > 59:
        return m[0]
    out = "midi" if hour == 12 and not minutes else "minuit" if hour == 0 and not minutes else f"{feminine(number_words(hour))} heure{'s' if hour >= 2 else ''}"
    return out if not minutes else f"{out} {number_words(minutes)}"


_MONTHS = ["janvier", "février", "mars", "avril", "mai", "juin", "juillet", "août", "septembre", "octobre", "novembre", "décembre"]  # fmt: skip


def _day_month(day: int, month: int, original: str) -> str:
    if not (1 <= day <= 31 and 1 <= month <= 12):
        return original
    return f"{'premier' if day == 1 else number_words(day)} {_MONTHS[month - 1]}"


def _range(m: re.Match) -> str:
    """"15-20 kg" → "quinze à vingt kilos"; "1,2-1,8 kg" → "un kilo deux cents à un kilo huit cents"."""
    a, b, unit = m[1], m[2], m[3]
    if unit == "kg" and ("," in a + b or "." in a + b):
        say = lambda v: _kilos(re.match(r"(\d+)(?:[.,](\d+))?", v))  # noqa: E731
        return f"{say(a)} à {say(b)}"
    return f"{a} à {b} {unit}"  # the unit rules below finish the job


def _measure(singular: str, plural: str):
    def say(m: re.Match) -> str:
        return f"{decimal_words(m[1], m[2])} {singular if m[1] in ('0', '1') and not m[2] else plural}"

    return say


# Nouns that take "une": the number before them is said in the feminine.
_FEMININE = (
    r"(?:faisanes?|pièces?|poules?|poulardes?|pintades?|cailles?|canettes?|selles?|gigues?|bêtes?|bouteilles?|terrines?|barquettes?|"
    r"boîtes?|douzaines?|biches?|perdrix|palombes?|oies?|tranches?|livraisons?|commandes?|caisses?|lignes?|tournées?|semaines?|"
    r"fois|poches?|épaules?|noix|bécasses?|minutes?)"
)
# Containers written without "de" on a label: "bocal 350 g" is said "bocal de trois cent cinquante grammes".
_CONTAINERS = r"(bocal|bocaux|bouteilles?|pots?|sacs?|sachets?|seaux?|lobes?|barquettes?|boîtes?|terrines?|verrines?|poches?|marcassins?)"

_RULES: list[tuple[re.Pattern, object]] = [
    # document numbers: say the last three digits only ("commande 534")
    (re.compile(r"\b(?:CMD|ACH|FAC)-\d{4}-\d*?(\d{1,3})\b"), lambda m: number_words(int(m[1]))),
    (re.compile(r"\b[a-z]{2,4}_\d{3,}\b"), ""),  # technical ids are never said
    # dates: "2026-11-25", "24/11", "24/11/2026" → "vingt-cinq novembre" (the year is never said)
    (re.compile(r"\b20\d{2}-(\d{2})-(\d{2})\b"), lambda m: _day_month(int(m[2]), int(m[1]), m[0])),
    (re.compile(r"\b(\d{1,2})/(\d{1,2})(?:/(?:\d{4}|\d{2}))?\b"), lambda m: _day_month(int(m[1]), int(m[2]), m[0])),
    # trade shorthand that is written but never said
    (re.compile(r"\bJ\s?\+\s?1\b"), "le lendemain"),
    (re.compile(r"\bJ\s?\+\s?(\d)\b"), lambda m: f"{number_words(int(m[1]))} jours après"),
    (re.compile(r"(\w+)\s+PAC\b"), lambda m: f"{m[1]} {'prêts' if m[1][-1:] in 'sx' else 'prêt'} à cuire"),
    (re.compile(r"\bPAC\b"), "prêt à cuire"),
    (re.compile(r"\bHT\b"), "hors taxes"),
    (re.compile(r"\bTTC\b"), "toutes taxes comprises"),
    (re.compile(r"(?<![\w\d])[-−]\s?(\d+)(?:[.,](\d+))?\s?%"), lambda m: "moins " + decimal_words(m[1], m[2]) + " pour cent"),
    (re.compile(r"\b(\d+)\+(?!\d)"), r"calibre \1 et plus"),
    (re.compile(rf"\b{_CONTAINERS}\s+(?=\d)", re.I), r"\1 de "),
    (re.compile(r"(\d+(?:[.,]\d+)?)\s?[-–]\s?(\d+(?:[.,]\d+)?)\s?(kg|g|cl|pièces?)\b"), _range),
    (re.compile(r"\b(\d{1,2})\s?(?:h|:)(?:\s?(\d{2}))?(?![\d€])\b"), _time),
    (re.compile(r"(\d+)(?:[.,](\d+))?\s?(?:kg|kilogrammes?|kilos?)\b"), _kilos),
    (re.compile(r"(\d+)(?:[.,](\d+))?\s?(?:g|grammes?)\b"), _measure("gramme", "grammes")),
    (re.compile(r"(\d+)(?:[.,](\d+))?\s?cl\b"), _measure("centilitre", "centilitres")),
    (re.compile(r"(\d+)(?:[.,](\d+))?\s?ml\b"), _measure("millilitre", "millilitres")),
    (re.compile(r"(\d+)(?:[.,](\d+))?\s?(?:L|litres?)\b"), _measure("litre", "litres")),
    (re.compile(r"(\d+)(?:[.,](\d{1,2}))?\s?(?:€|euros?\b)"), _euros),
    (re.compile(r"\s*/\s*kg\b"), " le kilo"),
    (re.compile(r"\s*/\s*(?:pièce|pce|pc)\b"), " la pièce"),
    (re.compile(r"\bkg\b"), "kilo"),
    (re.compile(r"(\d+)(?:[.,](\d+))?\s?%"), lambda m: decimal_words(m[1], m[2]) + " pour cent"),
    (re.compile(r"\b1er\b"), "premier"),
    (re.compile(r"\bn°\s?"), "numéro "),
    (re.compile(r"\b0(\d)\b"), lambda m: "zéro " + number_words(int(m[1]))),  # phone numbers said in pairs
    (re.compile(rf"(?<![\w,.])(\d{{1,6}})(\s+)(?={_FEMININE}\b)"), lambda m: feminine(number_words(int(m[1]))) + m[2]),
    (re.compile(r"(?<![\w,.])(\d{1,6})(?:[.,](\d+))?(?![\w€%])"), lambda m: decimal_words(m[1], m[2])),
    (re.compile(r"\s*/\s*(?=kg|kilo)"), " le "),
    (re.compile(r"\s+/\s+"), " ou "),
    (re.compile(r"\s*[(\[]\s*"), ", "),
    (re.compile(r"\s*[)\]]"), ","),
    (re.compile(r"[«»\"*_#`]"), ""),
    (re.compile(r"\s+[—–]\s+"), ", "),
    (re.compile(r"\s*&\s*"), " et "),
    (re.compile(r"\bde (une?)\b"), r"d'\1"),  # "selle de un kilo deux cents" → "selle d'un kilo deux cents"
    (re.compile(r",\s*([.!?…:;,])"), r"\1"),
    (re.compile(r"\s{2,}"), " "),
]


_AUDIO_TAG = re.compile(r"\[([a-z][a-z ,']{1,38})\]")  # « [chuckles] », « [sighs] »: a direction for an expressive voice, not text
_MARK = ""  # private-use character: no rule below touches it


def speakable(text: str) -> str:
    """What to send to the TTS for `text`: numbers, units, prices, times in words; no ids, no symbols.
    Audio tags (« [chuckles] ») are kept as they are: the voice session removes them when the voice cannot act them."""
    tags: list[str] = []

    def keep(m: re.Match) -> str:
        tags.append(m[0])
        return f" {_MARK}{chr(0xE100 + len(tags) - 1)}{_MARK} "

    text = _AUDIO_TAG.sub(keep, text)
    for pattern, repl in _RULES:
        text = pattern.sub(repl, text)  # type: ignore[arg-type]
    text = re.sub(rf"\s*{_MARK}(.){_MARK}\s*", lambda m: f" {tags[ord(m[1]) - 0xE100]} ", text)
    return re.sub(r"\s{2,}", " ", text).strip().rstrip(",").strip()
