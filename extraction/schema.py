from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal, InvalidOperation

from assistant.http import ProviderUnavailable

INTENTS = {"weighing", "vaccination", "expense", "unknown"}
CONFIDENCE = {"high", "low"}

FIELD_NAMES = {
    "lot_code",
    "weighed_on",
    "avg_weight_kg",
    "heads_weighed",
    "product",
    "applied_on",
    "next_dose_on",
    "category",
    "amount",
    "spent_on",
    "due_on",
    "paid",
}

DATE_FIELDS = {"weighed_on", "applied_on", "next_dose_on", "spent_on", "due_on"}
EXPECTED_DATE_FIELDS = {"next_dose_on", "due_on"}
DECIMAL_FIELDS = {"avg_weight_kg", "amount"}
INT_FIELDS = {"lot_code", "heads_weighed"}


class ExtractionError(Exception):
    pass


class ExtractionUnavailable(ExtractionError, ProviderUnavailable):
    pass


@dataclass
class Extraction:
    intent: str = "unknown"
    confidence: str = "low"
    fields: dict = field(default_factory=dict)
    missing: list = field(default_factory=list)
    uncertain: list = field(default_factory=list)

    def to_dict(self) -> dict:
        return {
            "intent": self.intent,
            "confidence": self.confidence,
            "fields": self.fields,
            "missing": self.missing,
            "uncertain": self.uncertain,
        }


def _parse_date(value):
    if value in (None, ""):
        return None
    if isinstance(value, date):
        return value.isoformat()
    text = str(value).strip()
    try:
        return date.fromisoformat(text).isoformat()
    except ValueError as exc:
        raise ExtractionError(f"invalid date: {value}") from exc


def _parse_decimal(value):
    if value in (None, ""):
        return None
    try:
        number = Decimal(str(value).replace(",", "."))
    except (InvalidOperation, ValueError) as exc:
        raise ExtractionError(f"invalid number: {value}") from exc
    if number <= 0:
        raise ExtractionError(f"number must be positive: {value}")
    return format(number, "f")


def _parse_int(value):
    if value in (None, ""):
        return None
    try:
        number = int(value)
    except (TypeError, ValueError) as exc:
        raise ExtractionError(f"invalid integer: {value}") from exc
    if number <= 0:
        raise ExtractionError(f"integer must be positive: {value}")
    return number


def _is_future_event(key: str, value: str | None, today: date) -> bool:
    return key not in EXPECTED_DATE_FIELDS and bool(value) and date.fromisoformat(value) > today


def validate_extraction(payload: dict, today: date | None = None) -> Extraction:
    if not isinstance(payload, dict):
        raise ExtractionError("extraction must be an object")

    intent = str(payload.get("intent") or "unknown")
    if intent not in INTENTS:
        raise ExtractionError("invalid intent")

    confidence = str(payload.get("confidence") or "low")
    if confidence not in CONFIDENCE:
        raise ExtractionError("invalid confidence")

    raw_fields = payload.get("fields") or {}
    if not isinstance(raw_fields, dict):
        raise ExtractionError("fields must be an object")

    fields = {}
    for key, value in raw_fields.items():
        if key not in FIELD_NAMES or value in (None, ""):
            continue
        if key in DATE_FIELDS:
            parsed = _parse_date(value)
            if today is None or not _is_future_event(key, parsed, today):
                fields[key] = parsed
        elif key in DECIMAL_FIELDS:
            fields[key] = _parse_decimal(value)
        elif key in INT_FIELDS:
            fields[key] = _parse_int(value)
        elif key == "paid":
            if isinstance(value, bool):
                fields[key] = value
            elif str(value).strip().lower() in {"true", "sim", "1"}:
                fields[key] = True
            elif str(value).strip().lower() in {"false", "nao", "não", "0"}:
                fields[key] = False
            else:
                raise ExtractionError("invalid paid flag")
        else:
            text = str(value).strip()
            if text:
                fields[key] = text

    missing = payload.get("missing") or []
    uncertain = payload.get("uncertain") or []
    if not isinstance(missing, list) or not isinstance(uncertain, list):
        raise ExtractionError("missing and uncertain must be lists")

    return Extraction(
        intent=intent,
        confidence=confidence,
        fields=fields,
        missing=[str(item) for item in missing],
        uncertain=[str(item) for item in uncertain],
    )
