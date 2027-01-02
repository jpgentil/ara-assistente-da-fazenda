from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal, InvalidOperation
from typing import Any

from assistant.http import ProviderUnavailable
from assistant.records import FIELD_KINDS, RECORDS, UNKNOWN_INTENT, Kind

CONFIDENCE = {"high", "low"}


class ExtractionError(Exception):
    pass


class ExtractionUnavailable(ExtractionError, ProviderUnavailable):
    pass


@dataclass
class Extraction:
    intent: str = UNKNOWN_INTENT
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


def _parse_date(value: Any) -> str:
    if isinstance(value, date):
        return value.isoformat()
    try:
        return date.fromisoformat(str(value).strip()).isoformat()
    except ValueError as exc:
        raise ExtractionError(f"invalid date: {value}") from exc


def _parse_decimal(value: Any) -> str:
    try:
        number = Decimal(str(value).replace(",", "."))
    except (InvalidOperation, ValueError) as exc:
        raise ExtractionError(f"invalid number: {value}") from exc
    if number <= 0:
        raise ExtractionError(f"number must be positive: {value}")
    return format(number, "f")


def _parse_int(value: Any) -> int:
    try:
        number = int(value)
    except (TypeError, ValueError) as exc:
        raise ExtractionError(f"invalid integer: {value}") from exc
    if number <= 0:
        raise ExtractionError(f"integer must be positive: {value}")
    return number


def _parse_yes_no(value: Any) -> bool:
    if isinstance(value, bool):
        return value
    flag = str(value).strip().lower()
    if flag in {"true", "sim", "1"}:
        return True
    if flag in {"false", "nao", "não", "0"}:
        return False
    raise ExtractionError("invalid paid flag")


READERS: dict[Kind, Callable[[Any], Any]] = {
    Kind.LOT: _parse_int,
    Kind.PAST_DATE: _parse_date,
    Kind.EXPECTED_DATE: _parse_date,
    Kind.DECIMAL: _parse_decimal,
    Kind.COUNT: _parse_int,
    Kind.TEXT: lambda value: str(value).strip(),
    Kind.YES_NO: _parse_yes_no,
}


def _read_fields(raw_fields: dict, today: date | None) -> dict[str, Any]:
    fields = {}
    for name, value in raw_fields.items():
        kind = FIELD_KINDS.get(name)
        if kind is None or value in (None, ""):
            continue
        parsed = READERS[kind](value)
        not_yet = kind is Kind.PAST_DATE and today and date.fromisoformat(parsed) > today
        if parsed != "" and not not_yet:
            fields[name] = parsed
    return fields


def validate_extraction(payload: dict, today: date | None = None) -> Extraction:
    if not isinstance(payload, dict):
        raise ExtractionError("extraction must be an object")

    intent = str(payload.get("intent") or UNKNOWN_INTENT)
    if intent != UNKNOWN_INTENT and intent not in RECORDS:
        raise ExtractionError("invalid intent")

    confidence = str(payload.get("confidence") or "low")
    if confidence not in CONFIDENCE:
        raise ExtractionError("invalid confidence")

    raw_fields = payload.get("fields") or {}
    if not isinstance(raw_fields, dict):
        raise ExtractionError("fields must be an object")

    missing = payload.get("missing") or []
    uncertain = payload.get("uncertain") or []
    if not isinstance(missing, list) or not isinstance(uncertain, list):
        raise ExtractionError("missing and uncertain must be lists")

    return Extraction(
        intent=intent,
        confidence=confidence,
        fields=_read_fields(raw_fields, today),
        missing=[str(item) for item in missing],
        uncertain=[str(item) for item in uncertain],
    )
