import re
from datetime import date, timedelta

from assistant.records import UNKNOWN_INTENT
from extraction.base import Extractor
from extraction.dates import (
    find_days,
    read_days_ahead,
    read_expected_date,
    read_past_date,
    split_expected_clause,
)
from extraction.schema import Extraction, validate_extraction
from extraction.values import read_heads, read_lots, read_money, read_weight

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


def _heads(lowered: str, intent: str) -> int | None:
    if intent == UNKNOWN_INTENT and lowered.strip().isdecimal():
        return int(lowered)
    return read_heads(lowered)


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
        cited = read_lots(lowered)
        event_text, expected_text = split_expected_clause(lowered)
        event_date = read_past_date(event_text, today)
        expected_date = read_expected_date(expected_text, today)
        days_ahead = read_days_ahead(lowered)
        applied_on = event_date if intent == "vaccination" else None
        numbers = find_days(cited.rest)[1]

        found: dict = {
            "lot_code": cited.only,
            EVENT_FIELDS[intent]: event_date,
            "heads_weighed": _heads(numbers, intent),
            "product": _product(lowered, intent),
            "amount": read_money(numbers),
            "category": _category(lowered),
            "paid": _paid(lowered),
        }
        if intent in {"weighing", UNKNOWN_INTENT}:
            found["avg_weight_kg"] = read_weight(numbers)
        if intent != "vaccination":
            found["due_on"] = expected_date
        elif days_ahead is None:
            found["next_dose_on"] = expected_date
        if days_ahead is not None and applied_on:
            found["next_dose_on"] = applied_on + timedelta(days=days_ahead)

        uncertain = ["next_dose_on"] if days_ahead is not None and not applied_on else []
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
