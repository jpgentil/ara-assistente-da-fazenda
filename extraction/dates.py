import re
from dataclasses import dataclass
from datetime import date, timedelta

MONTHS = (
    "janeiro",
    "fevereiro",
    "março",
    "abril",
    "maio",
    "junho",
    "julho",
    "agosto",
    "setembro",
    "outubro",
    "novembro",
    "dezembro",
)
PLAIN_MONTHS = tuple(name.replace("ç", "c") for name in MONTHS)
YEAR = r"20\d\d"
NAMED_DAYS = {"hoje": 0, "ontem": -1, "anteontem": -2, "amanhã": 1, "amanha": 1}
DAY_RE = re.compile(
    rf"\b(?P<named>{'|'.join(NAMED_DAYS)})\b"
    r"|(?:\bdia\s+)?\b(?P<day>\d{1,2})/(?P<month>\d{1,2})(?:/(?P<year>\d{4}|\d{2}))?\b(?!/?\d)"
    rf"|(?:\bdia\s+)?\b(?P<spoken_day>\d{{1,2}})[ºo]?\s+de\s+"
    rf"(?P<spoken_month>{'|'.join({*MONTHS, *PLAIN_MONTHS})})"
    rf"(?:\s+(?:de\s+)?(?P<spoken_year>{YEAR}))?\b"
    r"|\bdia\s+(?P<only_day>\d{1,2})[ºo]?\b(?!/)"
)
EXPECTED_CLAUSE_RE = re.compile(
    r"\b(?:vence|vencimento|pagar"
    r"|refor[cç]o(?=\s+(?:(?:em|no|para|pra|o|dia)\s+)*(?:\d|daqui|amanhã)))\b"
    r"(?:(?!\b(?:comprei|gastei|paguei|vacinei)\b)[^,;])*"
)
BARE_DUE_DAY_RE = re.compile(r"\bvence(?:\s+no)?\s+(\d{1,2})\b(?!/|\s+de\s)")
DAYS_AHEAD_RE = re.compile(r"daqui a\s+(\d+)\s+dias")

PAST, NEXT = -1, 1


@dataclass(frozen=True)
class Day:
    day: int = 0
    month: int | None = None
    year: int | None = None
    offset: int | None = None

    def resolve(self, today: date, direction: int) -> date | None:
        if self.offset is not None:
            return today + timedelta(days=self.offset)
        if self.month is None:
            return _nearest_day(self.day, today, direction)
        if self.year is not None:
            return _safe_date(self.year, self.month, self.day)
        years = (today.year + direction * step for step in range(9))
        found = (_safe_date(year, self.month, self.day) for year in years)
        return next((item for item in found if item and (item - today).days * direction >= 0), None)


def _safe_date(year: int, month: int, day: int) -> date | None:
    try:
        return date(year, month, day)
    except ValueError:
        return None


def _nearest_day(day: int, today: date, direction: int) -> date | None:
    for offset in range(14):
        months = today.year * 12 + today.month - 1 + direction * offset
        candidate = _safe_date(months // 12, months % 12 + 1, day)
        if candidate and (candidate - today).days * direction >= 0:
            return candidate
    return None


def _day(match: re.Match[str]) -> Day:
    if match["named"]:
        return Day(offset=NAMED_DAYS[match["named"]])
    if match["only_day"]:
        return Day(int(match["only_day"]))
    if match["spoken_day"]:
        month = PLAIN_MONTHS.index(match["spoken_month"].replace("ç", "c")) + 1
        year = int(match["spoken_year"]) if match["spoken_year"] else None
        return Day(int(match["spoken_day"]), month, year)
    year = int(match["year"]) if match["year"] else None
    if year is not None and year < 100:
        year += 2000
    return Day(int(match["day"]), int(match["month"]), year)


def find_days(text: str) -> tuple[list[Day], str]:
    lowered = (text or "").lower()
    return [_day(match) for match in DAY_RE.finditer(lowered)], DAY_RE.sub(" ; ", lowered)


def _only_date(text: str, today: date, direction: int) -> date | None:
    found = {day.resolve(today, direction) for day in find_days(text)[0]}
    return found.pop() if len(found) == 1 else None


def read_past_date(text: str, today: date) -> date | None:
    found = _only_date(text, today, PAST)
    return found if found and found <= today else None


def read_expected_date(text: str, today: date) -> date | None:
    return _only_date(text, today, NEXT)


def split_expected_clause(lowered: str) -> tuple[str, str]:
    match = EXPECTED_CLAUSE_RE.search(lowered)
    clause = match.group(0) if match else ""
    return EXPECTED_CLAUSE_RE.sub(" ", lowered), BARE_DUE_DAY_RE.sub(r"vence dia \1", clause)


def read_days_ahead(lowered: str) -> int | None:
    match = DAYS_AHEAD_RE.search(lowered)
    return int(match.group(1)) if match else None
