import re
from datetime import date, timedelta


def parse_relative_date(text: str, today: date) -> date | None:
    lowered = text.lower()
    if re.search(r"\bhoje\b", lowered):
        return today
    if re.search(r"\bontem\b", lowered):
        return today - timedelta(days=1)

    match = re.search(r"\b(\d{1,2})/(\d{1,2})(?:/(\d{2,4}))?\b", lowered)
    if match:
        day = int(match.group(1))
        month = int(match.group(2))
        year = int(match.group(3)) if match.group(3) else today.year
        if year < 100:
            year += 2000
        try:
            return date(year, month, day)
        except ValueError:
            return None
    return None


def next_day_of_month(day: int, today: date) -> date | None:
    if day < 1 or day > 31:
        return None
    year = today.year
    month = today.month
    for _ in range(14):
        try:
            candidate = date(year, month, day)
        except ValueError:
            candidate = None
        if candidate and candidate >= today:
            return candidate
        month += 1
        if month > 12:
            month = 1
            year += 1
    return None


def parse_day_only(text: str, today: date) -> date | None:
    match = re.search(r"\bdia\s+(\d{1,2})\b", text.lower())
    if not match:
        return None
    return next_day_of_month(int(match.group(1)), today)
