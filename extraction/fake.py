import re
from datetime import date, timedelta
from decimal import Decimal, InvalidOperation

from extraction.base import Extractor
from extraction.dates import parse_day_only, parse_relative_date
from extraction.numbers import parse_area_ha_number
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
HANDLING_KINDS = (
    (re.compile(r"vermifug"), "vermifugação"),
    (re.compile(r"castr"), "castração"),
    (re.compile(r"desmama"), "desmama"),
    (re.compile(r"marca(?:ção|cao)|\bmarquei\b|\bmarcou\b|\bmarcar\b"), "marcação"),
    (
        re.compile(r"troca(?:r)? de pasto|\btroquei\b.+\bpasto\b|\bmudei\b.+\bpasto\b"),
        "troca de pasto",
    ),
)


def _handling_kind(lowered: str) -> str | None:
    for pattern, kind in HANDLING_KINDS:
        if pattern.search(lowered):
            return kind
    return None


def _is_handling(lowered: str, kind: str | None) -> bool:
    return bool(kind) or bool(re.search(r"\bmanejo\b", lowered))


PASTURE_KINDS = (
    (re.compile(r"ro[cç]agem|\brocei\b|\broçou\b|\brocar\b"), "roçagem"),
    (re.compile(r"aduba(?:ção|cao)|\badubei\b|\badubou\b|\badubar\b"), "adubação"),
    (re.compile(r"\breforma\b"), "reforma"),
    (re.compile(r"\bentrada\b|\bcoloquei\b|\bentrei\b|\bentrar\b"), "entrada"),
    (re.compile(r"\bsa[ií]da\b|\btirei\b|\bsa[ií]\b"), "saída"),
)


def _pasture_kind(lowered: str) -> str | None:
    for pattern, kind in PASTURE_KINDS:
        if pattern.search(lowered):
            return kind
    return None


def _pasture_name(lowered: str) -> str | None:
    match = re.search(r"\b((?:piquete|pasto)\s+[a-z0-9áàâãéêíóôõúç]+)", lowered)
    if not match:
        return None
    if match.group(1).startswith("pasto") and (
        "troca de pasto" in lowered or re.search(r"\b(?:troquei|mudei)\b.+\bpasto\b", lowered)
    ):
        return None
    return match.group(1)


CROP_WORDS = ("soja", "milho", "arroz")


def _crop_name(lowered: str) -> str | None:
    for word in CROP_WORDS:
        if re.search(rf"\b{word}\b", lowered):
            return word
    named = re.search(
        r"\b(?:plantei|plantio|colhi|colheita)\s+(?:a\s+|o\s+)?([a-záàâãéêíóôõúç]+)",
        lowered,
    )
    if named and named.group(1) not in {"no", "na", "do", "da", "hoje", "ontem"}:
        return named.group(1)
    correction = re.search(r"\bfoi\s+([a-záàâãéêíóôõúç]+)\b", lowered)
    if correction and correction.group(1) in CROP_WORDS:
        return correction.group(1)
    return None


def _plot_name(lowered: str) -> str | None:
    match = re.search(r"\b(talh[aã]o\s+[a-z0-9áàâãéêíóôõúç]+)", lowered)
    if not match:
        return None
    return match.group(1).replace("talhao", "talhão")


def _area_ha(lowered: str) -> str | None:
    match = re.search(r"([\d.,]+)\s*(?:ha|hectares?)\b", lowered)
    if not match:
        return None
    return parse_area_ha_number(match.group(1))


def _variety(text: str) -> str | None:
    match = re.search(r"variedade\s+([A-Za-z0-9][A-Za-z0-9 \-]{0,40})", text, re.IGNORECASE)
    if not match:
        return None
    return match.group(1).strip()


def _is_pasture(lowered: str, kind: str | None, name: str | None) -> bool:
    if (
        "troca de pasto" in lowered
        or re.search(r"\btroquei\b.+\bpasto\b", lowered)
        or re.search(r"\bmudei\b.+\bpasto\b", lowered)
    ):
        return False
    if name or re.search(r"\bpiquete\b", lowered):
        return True
    if kind and re.search(r"\bpasto\b", lowered):
        return True
    return bool(kind and re.search(r"\b(rocei|adubei|reforma)\b", lowered))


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
    def extract(
        self, text: str, today: date, lots: list[dict], pastures: list[dict] | None = None
    ) -> Extraction:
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

        crop = _crop_name(lowered)
        plot_name = _plot_name(lowered)
        if intent == "unknown" and re.search(r"\b(colhi|colheita|colhemos)\b", lowered):
            intent = "harvest"
            if crop:
                fields["crop"] = crop
            if plot_name:
                fields["plot_name"] = plot_name
        elif intent == "unknown" and re.search(
            r"\b(plantei|plantio|plantação|plantacao)\b", lowered
        ):
            intent = "planting"
            if crop:
                fields["crop"] = crop
            if plot_name:
                fields["plot_name"] = plot_name
            area = _area_ha(lowered)
            if area:
                fields["area_ha"] = area
            variety = _variety(text)
            if variety:
                fields["variety"] = variety
        elif (
            intent == "unknown" and crop and not re.search(r"\b(comprei|gastei|despesa)\b", lowered)
        ):
            fields["crop"] = crop

        pasture_kind = _pasture_kind(lowered)
        pasture_name = _pasture_name(lowered)
        if pasture_kind and "troca de pasto" not in lowered:
            fields["work_kind"] = pasture_kind
        if intent == "unknown" and _is_pasture(lowered, pasture_kind, pasture_name):
            intent = "pasture"
            if pasture_name:
                fields["pasture_name"] = pasture_name
        elif intent == "unknown" and fields.get("work_kind"):
            intent = "pasture"

        handling_kind = _handling_kind(lowered)
        if intent == "unknown" and _is_handling(lowered, handling_kind):
            intent = "handling"
            if handling_kind:
                fields["kind"] = handling_kind

        lot_code = _affirmed_lot_code(lowered)
        if lot_code is not None:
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
        elif intent == "handling" and event_date:
            fields["done_on"] = event_date.isoformat()
        elif intent == "pasture" and event_date:
            fields["worked_on"] = event_date.isoformat()
        elif intent == "planting" and event_date:
            fields["planted_on"] = event_date.isoformat()
        elif intent == "harvest" and event_date:
            fields["harvested_on"] = event_date.isoformat()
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
        if intent == "unknown" and fields.get("kind"):
            intent = "handling"

        confidence = "high" if intent != "unknown" and not uncertain else "low"
        payload = {
            "intent": intent,
            "confidence": confidence,
            "fields": fields,
            "missing": [],
            "uncertain": uncertain,
        }
        return validate_extraction(payload)
