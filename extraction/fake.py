import re
from datetime import date, timedelta
from decimal import Decimal, InvalidOperation

from assistant.records import UNKNOWN_INTENT
from extraction.base import Extractor
from extraction.dates import next_day_of_month, parse_expected_date, parse_past_date
from extraction.schema import Extraction, validate_extraction

NUMBER = r"\d+(?:[.,]\d+)*"
EXPECTED_CLAUSE_RE = re.compile(
    r"\b(?:vence|vencimento|pagar"
    r"|refor[cç]o(?=\s+(?:(?:em|no|para|pra|o|dia)\s+)*(?:\d|daqui|amanhã)))\b"
    r"(?:(?!\b(?:comprei|gastei|paguei|vacinei)\b)[^,;])*"
)

CATEGORY_WORDS = (
    "sal",
    "ração",
    "racao",
    "milho",
    "farelo",
    "vacina",
    "frete",
    "medicamento",
    "combustível",
    "combustivel",
    "diesel",
)


def _affirmed_lot_code(lowered: str):
    affirmed = []
    for match in re.finditer(r"\blote\s*(\d+)\b", lowered):
        prefix = lowered[: match.start()]
        if re.search(r"n(?:ão|ao)\s+(?:é|e)\s+d[oa]\s+$", prefix):
            continue
        affirmed.append(int(match.group(1)))
    if not affirmed:
        return None
    return affirmed[-1]


def _br_number(raw: str) -> str | None:
    text = raw.strip()
    if re.fullmatch(r"\d{1,3}(?:\.\d{3})+,\d{1,2}", text):
        text = text.replace(".", "").replace(",", ".")
    elif re.fullmatch(r"\d{1,3}(?:\.\d{3})+", text):
        text = text.replace(".", "")
    elif re.fullmatch(r"\d+,\d{1,2}", text):
        text = text.replace(",", ".")
    try:
        value = Decimal(text)
    except (InvalidOperation, ValueError):
        return None
    if value <= 0:
        return None
    return format(value, "f")


EVENT_FIELDS = {
    "weighing": "weighed_on",
    "vaccination": "applied_on",
    "expense": "spent_on",
    UNKNOWN_INTENT: "weighed_on",
}


def _stated_intent(lowered: str) -> str:
    if re.search(r"\b(comprei|gastei|despesa|paguei)\b|reais|r\$", lowered):
        return "expense"
    if re.search(r"\b(vacinei|vacina|vacinação|vacinacao|reforço|reforco)\b", lowered):
        return "vaccination"
    if re.search(r"\b(pesei|pesagem|pesou|peso)\b|média|media", lowered):
        return "weighing"
    return UNKNOWN_INTENT


def _implied_intent(fields: dict) -> str:
    for name, intent in (
        ("avg_weight_kg", "weighing"),
        ("amount", "expense"),
        ("product", "vaccination"),
    ):
        if fields.get(name):
            return intent
    return UNKNOWN_INTENT


def _expected_date(lowered: str, today: date) -> date | None:
    clause = EXPECTED_CLAUSE_RE.search(lowered)
    if clause is None:
        return None
    due_day = re.search(r"\bvence(?:\s+no)?\s+(\d{1,2})\b(?!/)", clause.group(0))
    parsed = parse_expected_date(clause.group(0), today)
    if parsed is None and due_day:
        return next_day_of_month(int(due_day.group(1)), today)
    return parsed


def _first_number(lowered: str, *patterns: str) -> str | None:
    for pattern in patterns:
        match = re.search(pattern, lowered)
        if match:
            return _br_number(match.group(1))
    return None


def _heads(lowered: str, intent: str) -> int | None:
    match = re.search(rf"({NUMBER})\s*cabeças", lowered)
    if match:
        heads = match.group(1)
        whole = re.fullmatch(r"\d+|\d{1,3}(?:\.\d{3})+", heads)
        return int(heads.replace(".", "")) if whole else None
    if intent == UNKNOWN_INTENT and re.fullmatch(r"\d+", lowered.strip()):
        return int(lowered.strip())
    return None


def _product(lowered: str, intent: str) -> str | None:
    match = re.search(r"contra\s+([a-záàâãéêíóôõúç]+)", lowered)
    if match:
        return match.group(1)
    if intent != "vaccination":
        return None
    named = re.search(r"vacina(?:\s+de)?\s+([a-záàâãéêíóôõúç]+)", lowered)
    if named and named.group(1) not in {"o", "a", "do", "da", "lote"}:
        return named.group(1)
    return None


def _category(lowered: str) -> str | None:
    word = next((item for item in CATEGORY_WORDS if re.search(rf"\b{item}\b", lowered)), None)
    return {"racao": "ração", "combustivel": "combustível"}.get(word or "", word)


def _paid(lowered: str) -> bool | None:
    if re.search(r"\b(já paguei|ja paguei|foi paga)\b", lowered):
        return True
    if re.search(r"\b(não paguei|nao paguei|a pagar)\b", lowered):
        return False
    return None


class FakeExtractor(Extractor):
    def extract(self, text: str, today: date, lots: list[dict]) -> Extraction:
        lowered = text.lower()
        intent = _stated_intent(lowered)
        event_date = parse_past_date(EXPECTED_CLAUSE_RE.sub(" ", lowered), today)
        expected_date = _expected_date(lowered, today)
        boost = re.search(r"daqui a\s+(\d+)\s+dias", lowered)
        applied_on = event_date if intent == "vaccination" else None

        found: dict = {
            "lot_code": _affirmed_lot_code(lowered),
            EVENT_FIELDS[intent]: event_date,
            "heads_weighed": _heads(lowered, intent),
            "product": _product(lowered, intent),
            "amount": _first_number(lowered, rf"({NUMBER})\s*reais", rf"r\$\s*({NUMBER})"),
            "category": _category(lowered),
            "paid": _paid(lowered),
        }
        if intent in {"weighing", UNKNOWN_INTENT}:
            found["avg_weight_kg"] = _first_number(
                lowered,
                rf"(?:média|media|peso)\s*(?:de\s*)?({NUMBER})\s*(?:kg|quilos?)?",
                rf"({NUMBER})\s*(?:kg|quilos)\b",
            )
        if intent != "vaccination":
            found["due_on"] = expected_date
        elif not boost:
            found["next_dose_on"] = expected_date
        if boost and applied_on:
            found["next_dose_on"] = applied_on + timedelta(days=int(boost.group(1)))

        uncertain = ["next_dose_on"] if boost and not applied_on else []
        fields = {name: value for name, value in found.items() if value is not None}
        intent = _implied_intent(fields) if intent == UNKNOWN_INTENT else intent
        payload = {
            "intent": intent,
            "confidence": "high" if intent != UNKNOWN_INTENT and not uncertain else "low",
            "fields": fields,
            "missing": [],
            "uncertain": uncertain,
        }
        return validate_extraction(payload, today)
