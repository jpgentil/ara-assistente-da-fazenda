import re
from datetime import date, timedelta

NUMERIC_DATE_RE = re.compile(r"\b(\d{1,2})/(\d{1,2})(?:/(\d{4}|\d{2}))?\b")
DAY_RE = re.compile(r"\bdia\s+(\d{1,2})\b(?!/)")


def _safe_date(year: int, month: int, day: int) -> date | None:
    try:
        return date(year, month, day)
    except ValueError:
        return None


def _named_day(text: str, today: date) -> date | None:
    lowered = text.lower()
    for word, days in (("hoje", 0), ("ontem", -1), ("anteontem", -2), ("amanhã", 1)):
        if re.search(rf"\b{word}\b", lowered):
            return today + timedelta(days=days)
    return None


def _candidates(text: str, today: date, step: int) -> list[date]:
    match = NUMERIC_DATE_RE.search(text)
    if not match:
        return []
    day, month = int(match.group(1)), int(match.group(2))
    if match.group(3):
        year = int(match.group(3))
        found = [_safe_date(year + 2000 if year < 100 else year, month, day)]
    else:
        found = [_safe_date(today.year + step * offset, month, day) for offset in range(9)]
    return [candidate for candidate in found if candidate]


def parse_past_date(text: str, today: date) -> date | None:
    found = [_named_day(text, today), *_candidates(text, today, -1)]
    return next((item for item in found if item and item <= today), None)


def parse_past_day(text: str, today: date) -> date | None:
    match = DAY_RE.search(text.lower())
    return _nearest_day(int(match.group(1)), today, -1) if match else None


def parse_expected_date(text: str, today: date) -> date | None:
    named = _named_day(text, today)
    if named:
        return named
    match = NUMERIC_DATE_RE.search(text)
    if match:
        explicit_year = bool(match.group(3))
        found = _candidates(text, today, 1)
        return next((item for item in found if explicit_year or item >= today), None)
    match = DAY_RE.search(text.lower())
    return next_day_of_month(int(match.group(1)), today) if match else None


def next_day_of_month(day: int, today: date) -> date | None:
    return _nearest_day(day, today, 1)


def _nearest_day(day: int, today: date, step: int) -> date | None:
    for offset in range(14):
        months = today.year * 12 + today.month - 1 + step * offset
        candidate = _safe_date(months // 12, months % 12 + 1, day)
        if candidate and (candidate - today).days * step >= 0:
            return candidate
    return None
