import re
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal
from enum import StrEnum
from typing import Any

from assistant.replies import (
    format_date,
    format_kg,
    format_money,
    is_no,
    is_yes,
    parse_decimal_answer,
    parse_int_answer,
)
from extraction.dates import parse_expected_date, parse_past_date, parse_past_day
from herd.models import Expense, Farm, Lot, Vaccination, Weighing

type Fields = dict[str, Any]
type Record = Weighing | Vaccination | Expense

UNKNOWN_INTENT = "unknown"
LOT_FIELD = "lot_code"


class Kind(StrEnum):
    LOT = "lot"
    PAST_DATE = "past_date"
    EXPECTED_DATE = "expected_date"
    DECIMAL = "decimal"
    COUNT = "count"
    TEXT = "text"
    YES_NO = "yes_no"


def read_lot(text: str) -> int | None:
    lowered = text.lower()
    match = re.search(r"\blote\s*(\d+)\b", lowered)
    if match:
        return int(match.group(1))
    if re.fullmatch(r"\d+", lowered.strip()):
        return int(lowered.strip())
    return None


def _read_past_date(text: str, today: date) -> str | None:
    parsed = parse_past_date(text, today) or parse_past_day(text, today)
    return parsed.isoformat() if parsed else None


def _read_expected_date(text: str, today: date) -> str | None:
    parsed = parse_expected_date(text, today)
    return parsed.isoformat() if parsed else None


def _read_yes_no(text: str) -> bool | None:
    if is_yes(text):
        return True
    return False if is_no(text) else None


ANSWER_READERS: dict[Kind, Callable[[str, date], Any]] = {
    Kind.LOT: lambda text, today: read_lot(text),
    Kind.PAST_DATE: _read_past_date,
    Kind.EXPECTED_DATE: _read_expected_date,
    Kind.DECIMAL: lambda text, today: parse_decimal_answer(text),
    Kind.COUNT: lambda text, today: parse_int_answer(text),
    Kind.TEXT: lambda text, today: text.strip() or None,
    Kind.YES_NO: lambda text, today: _read_yes_no(text),
}

MODEL_VALUES: dict[Kind, Callable[[Any], Any]] = {
    Kind.PAST_DATE: date.fromisoformat,
    Kind.EXPECTED_DATE: date.fromisoformat,
    Kind.DECIMAL: lambda value: Decimal(str(value)),
    Kind.COUNT: int,
    Kind.TEXT: str,
    Kind.YES_NO: bool,
}


def _always(fields: Fields) -> bool:
    return True


def _never(fields: Fields) -> bool:
    return False


@dataclass(frozen=True)
class Field:
    name: str
    kind: Kind
    prompt: str
    required: Callable[[Fields], bool] = _always

    def read_answer(self, text: str, today: date) -> Any:
        return ANSWER_READERS[self.kind](text, today)

    def model_value(self, fields: Fields) -> Any:
        value = fields.get(self.name)
        return None if value in (None, "") else MODEL_VALUES[self.kind](value)


@dataclass(frozen=True)
class RecordType:
    intent: str
    model: type[Record]
    fields: tuple[Field, ...]
    describe: Callable[[Fields, str], str]
    saved_reply: str

    @property
    def requires_lot(self) -> bool:
        return self.field(LOT_FIELD).required({})

    def field(self, name: str) -> Field:
        return next(item for item in self.fields if item.name == name)

    def build(
        self, farm: Farm, lot: Lot | None, fields: Fields
    ) -> Weighing | Vaccination | Expense:
        values = {
            item.name: item.model_value(fields) for item in self.fields if item.kind is not Kind.LOT
        }
        return self.model(farm=farm, lot=lot, **values)


@dataclass
class Draft:
    intent: str = UNKNOWN_INTENT
    fields: Fields = field(default_factory=dict)
    uncertain: list[str] = field(default_factory=list)

    @classmethod
    def load(cls, stored: dict[str, Any]) -> "Draft":
        return cls(
            intent=stored.get("intent") or UNKNOWN_INTENT,
            fields=dict(stored.get("fields") or {}),
            uncertain=list(stored.get("uncertain") or []),
        )

    def dump(self) -> dict[str, Any]:
        return {"intent": self.intent, "fields": self.fields, "uncertain": self.uncertain}

    @property
    def record(self) -> RecordType:
        return RECORDS[self.intent]

    @property
    def missing(self) -> list[Field]:
        return [
            item
            for item in self.record.fields
            if item.required(self.fields)
            and (item.name in self.uncertain or self.fields.get(item.name) in (None, ""))
        ]


def _describe_weighing(fields: Fields, lot_name: str) -> str:
    return (
        f"pesagem do {lot_name}, {format_date(fields['weighed_on'])}, "
        f"média {format_kg(fields['avg_weight_kg'])}, "
        f"{fields['heads_weighed']} cabeças"
    )


def _describe_vaccination(fields: Fields, lot_name: str) -> str:
    return (
        f"vacina do {lot_name}, {fields['product']}, "
        f"aplicada em {format_date(fields['applied_on'])}, "
        f"reforço em {format_date(fields['next_dose_on'])}"
    )


def _describe_expense(fields: Fields, lot_name: str) -> str:
    target = f"despesa do {lot_name}" if lot_name else "despesa geral da fazenda"
    due = f", vence em {format_date(fields['due_on'])}" if fields.get("due_on") else ""
    paid = "já paga" if fields.get("paid") else "ainda não paga"
    return (
        f"{target}, {fields['category']}, {format_money(fields['amount'])}, "
        f"{format_date(fields['spent_on'])}{due}, {paid}"
    )


LOT = Field(LOT_FIELD, Kind.LOT, "De qual lote?")
OPTIONAL_LOT = Field(LOT_FIELD, Kind.LOT, "De qual lote?", required=_never)

RECORDS: dict[str, RecordType] = {
    record.intent: record
    for record in (
        RecordType(
            intent="weighing",
            model=Weighing,
            fields=(
                LOT,
                Field("weighed_on", Kind.PAST_DATE, "Qual foi a data da pesagem?"),
                Field("avg_weight_kg", Kind.DECIMAL, "Qual foi o peso médio?"),
                Field("heads_weighed", Kind.COUNT, "Quantas cabeças você pesou?"),
            ),
            describe=_describe_weighing,
            saved_reply="Salvei a pesagem.",
        ),
        RecordType(
            intent="vaccination",
            model=Vaccination,
            fields=(
                LOT,
                Field("product", Kind.TEXT, "Qual foi a vacina?"),
                Field("applied_on", Kind.PAST_DATE, "Qual foi a data da vacina?"),
                Field("next_dose_on", Kind.EXPECTED_DATE, "Qual a data do reforço?"),
            ),
            describe=_describe_vaccination,
            saved_reply="Salvei a vacina.",
        ),
        RecordType(
            intent="expense",
            model=Expense,
            fields=(
                OPTIONAL_LOT,
                Field("category", Kind.TEXT, "Qual foi a despesa?"),
                Field("amount", Kind.DECIMAL, "Qual foi o valor?"),
                Field("spent_on", Kind.PAST_DATE, "Qual foi a data da compra?"),
                Field("paid", Kind.YES_NO, "Essa conta já foi paga? Responda sim ou não."),
                Field(
                    "due_on",
                    Kind.EXPECTED_DATE,
                    "Qual o vencimento?",
                    required=lambda fields: fields.get("paid") is not True,
                ),
            ),
            describe=_describe_expense,
            saved_reply="Salvei a despesa.",
        ),
    )
}

FIELD_KINDS: dict[str, Kind] = {
    item.name: item.kind for record in RECORDS.values() for item in record.fields
}
