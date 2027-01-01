import re
from datetime import date, timedelta
from decimal import Decimal, InvalidOperation

from extraction.base import Extractor
from extraction.dates import parse_day_only, parse_relative_date
from extraction.schema import Extraction, validate_extraction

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


class FakeExtractor(Extractor):
    def extract(self, text: str, today: date, lots: list[dict]) -> Extraction:
        lowered = text.lower()
        fields: dict = {}
        uncertain: list[str] = []

        intent = "unknown"
        if (
            re.search(r"\b(pesei|pesagem|pesou|peso)\b", lowered)
            or "média" in lowered
            or "media" in lowered
        ):
            intent = "weighing"
        if re.search(r"\b(vacinei|vacina|vacinação|vacinacao|reforço|reforco)\b", lowered):
            intent = "vaccination"
        if (
            re.search(r"\b(comprei|gastei|despesa|paguei)\b", lowered)
            or "reais" in lowered
            or "r$" in lowered
        ):
            intent = "expense"

        lot_code = _affirmed_lot_code(lowered)
        if lot_code:
            fields["lot_code"] = lot_code

        event_date = parse_relative_date(text, today)
        due_match = re.search(r"\bvence(?:\s+no)?(?:\s+dia)?\s+(\d{1,2})\b", lowered)
        due_date = None
        if due_match:
            due_date = parse_day_only(f"dia {due_match.group(1)}", today)
        elif intent == "expense":
            due_date = parse_day_only(text, today) if "vence" in lowered else None

        if intent == "weighing" and event_date:
            fields["weighed_on"] = event_date.isoformat()
        elif intent == "vaccination" and event_date:
            fields["applied_on"] = event_date.isoformat()
        elif intent == "expense" and event_date:
            fields["spent_on"] = event_date.isoformat()
        elif event_date and intent == "unknown":
            fields["weighed_on"] = event_date.isoformat()

        weight_match = re.search(
            r"(?:média|media|peso)\s*(?:de\s*)?(\d+(?:[.,]\d+)?)\s*(?:kg|quilos?)?",
            lowered,
        )
        if not weight_match:
            weight_match = re.search(r"(\d+(?:[.,]\d+)?)\s*(?:kg|quilos)\b", lowered)
        if weight_match and intent in {"weighing", "unknown"}:
            parsed = _br_number(weight_match.group(1))
            if parsed:
                fields["avg_weight_kg"] = parsed

        heads_match = re.search(r"(\d+)\s*cabeças", lowered)
        if heads_match:
            fields["heads_weighed"] = int(heads_match.group(1))
        elif intent == "unknown" and re.fullmatch(r"\d+", lowered.strip()):
            fields["heads_weighed"] = int(lowered.strip())

        product_match = re.search(r"contra\s+([a-záàâãéêíóôõúç]+)", lowered)
        if product_match:
            fields["product"] = product_match.group(1)
        elif intent == "vaccination":
            named = re.search(r"vacina(?:\s+de)?\s+([a-záàâãéêíóôõúç]+)", lowered)
            if named and named.group(1) not in {"o", "a", "do", "da", "lote"}:
                fields["product"] = named.group(1)

        boost = re.search(r"daqui a\s+(\d+)\s+dias", lowered)
        if boost and fields.get("applied_on"):
            applied = date.fromisoformat(fields["applied_on"])
            fields["next_dose_on"] = (applied + timedelta(days=int(boost.group(1)))).isoformat()
        elif boost and not fields.get("applied_on"):
            uncertain.append("next_dose_on")

        money_match = re.search(
            r"(?:r\$\s*)?(\d{1,3}(?:\.\d{3})+(?:,\d{1,2})?|\d+(?:,\d{1,2})?)\s*reais",
            lowered,
        )
        if not money_match:
            money_match = re.search(
                r"r\$\s*(\d{1,3}(?:\.\d{3})+(?:,\d{1,2})?|\d+(?:,\d{1,2})?)", lowered
            )
        if money_match:
            parsed = _br_number(money_match.group(1))
            if parsed:
                fields["amount"] = parsed

        for word in CATEGORY_WORDS:
            if re.search(rf"\b{word}\b", lowered):
                fields["category"] = "ração" if word == "racao" else word
                if word == "combustivel":
                    fields["category"] = "combustível"
                break

        if due_date:
            fields["due_on"] = due_date.isoformat()

        if re.search(r"\b(já paguei|ja paguei|foi paga)\b", lowered):
            fields["paid"] = True
        elif re.search(r"\b(não paguei|nao paguei|a pagar)\b", lowered):
            fields["paid"] = False

        if intent == "unknown" and fields.get("avg_weight_kg"):
            intent = "weighing"
        if intent == "unknown" and fields.get("amount"):
            intent = "expense"
        if intent == "unknown" and fields.get("product"):
            intent = "vaccination"

        confidence = "high" if intent != "unknown" and not uncertain else "low"
        payload = {
            "intent": intent,
            "confidence": confidence,
            "fields": fields,
            "missing": [],
            "uncertain": uncertain,
        }
        return validate_extraction(payload)
