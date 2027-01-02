import re
from decimal import Decimal, InvalidOperation


def parse_brazilian_number(text: str):
    cleaned = (text or "").strip().replace(" ", "")
    if not cleaned:
        return None
    if re.fullmatch(r"\d{1,3}(?:\.\d{3})+,\d{1,2}", cleaned):
        cleaned = cleaned.replace(".", "").replace(",", ".")
    elif re.fullmatch(r"\d{1,3}(?:\.\d{3})+", cleaned):
        cleaned = cleaned.replace(".", "")
    elif re.fullmatch(r"\d+,\d{1,2}", cleaned):
        cleaned = cleaned.replace(",", ".")
    elif re.fullmatch(r"\d+", cleaned):
        pass
    else:
        return None
    try:
        value = Decimal(cleaned)
    except (InvalidOperation, ValueError):
        return None
    if value <= 0:
        return None
    return format(value, "f")


def parse_area_ha_number(text: str):
    cleaned = (
        (text or "")
        .lower()
        .replace("hectares", "")
        .replace("hectare", "")
        .replace("ha", "")
        .replace(" ", "")
        .strip()
    )
    parsed = parse_brazilian_number(cleaned)
    if parsed is None:
        return None
    return _fit_area(parsed)


def normalize_area_ha(value):
    if value in (None, ""):
        return None
    text = str(value).strip()
    parsed = parse_brazilian_number(text)
    if parsed is None and re.fullmatch(r"\d+(?:\.\d{1,2})?", text):
        parsed = text
    if parsed is None:
        return None
    return _fit_area(parsed)


def _fit_area(parsed: str):
    try:
        value = Decimal(parsed)
    except (InvalidOperation, ValueError):
        return None
    if value <= 0 or value >= Decimal("100000000"):
        return None
    quantized = value.quantize(Decimal("0.01"))
    if value != quantized:
        return None
    return format(value, "f")
