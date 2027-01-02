import re
import unicodedata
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
QUESTION_RE = re.compile(
    r"\bquanto\s+(?:(?:eu|nos|a gente)\s+)?(?:ja\s+)?(?:gastei|gastou|gastamos)\b"
)
TOTAL_MARKERS = (
    "total das despesas",
    "total de despesas",
    "resumo financeiro",
    "relatorio financeiro",
)
LIST_MARKERS = (
    "liste as despesas",
    "lista de despesas",
    "listar despesas",
    "quais despesas",
    "despesas anteriores",
)
AMOUNT_RE = re.compile(r"r\$\s*\d|\d\s*(?:mil\s+)?reais\b|,\s*\d|\b(?:gastei|comprei|paguei)\s+\d")
NUMERIC_DATE_RE = re.compile(r"\b\d{1,2}/\d{1,2}(?:/\d{2,4})?\b")
FILLER_PHRASES_RE = re.compile(
    r"\b(?:bom dia|boa tarde|boa noite|por favor|total geral|qual e o|quais sao as"
    r"|(?:n?esta|n?essa|dessa|desta|da|na|minha) fazenda|despesas anteriores(?!\s+a\b))\b"
)
FILLER_WORDS = frozenset(
    [
        "a",
        "o",
        "as",
        "os",
        "de",
        "da",
        "do",
        "das",
        "dos",
        "em",
        "no",
        "na",
        "nos",
        "nas",
        "com",
        "eu",
        "gente",
        "ja",
        "oi",
        "ola",
        "me",
        "manda",
        "mande",
        "mostra",
        "mostre",
        "quero",
        "saber",
        "ver",
        "qual",
        "quais",
        "total",
        "despesa",
        "despesas",
        "resumo",
        "relatorio",
        "financeiro",
        "liste",
        "lista",
        "listar",
        "reais",
    ]
)
PERIOD_HINTS = frozenset(
    [
        "trimestre",
        "quinzena",
        "bimestre",
        "semestre",
        "safra",
        "retrasado",
        "retrasada",
        "feriado",
        "passado",
        "passada",
        "desde",
        "ate",
        "antes",
        "depois",
        "apos",
        "entre",
        "ultimos",
        "ultimo",
        "ultima",
        "dias",
        "dia",
        "hoje",
        "ontem",
        "anteontem",
        "semana",
        "mes",
        "ano",
        "sexta",
        "segunda",
        "terca",
        "quarta",
        "quinta",
        "sabado",
        "domingo",
        "feira",
        "anteriores",
        "anterior",
        "janeiro",
        "fevereiro",
        "marco",
        "abril",
        "maio",
        "junho",
        "julho",
        "agosto",
        "setembro",
        "outubro",
        "novembro",
        "dezembro",
    ]
)
THIS = r"(?:n?esse|n?este|d?esse|d?este)"
THIS_FEM = r"(?:n?essa|n?esta|d?essa|d?esta)"


class UnsupportedQuestion(ValueError):
    pass


@dataclass(frozen=True)
class Period:
    start: date
    end: date
    label: str


@dataclass(frozen=True)
class ExpenseQuery:
    period: Period | None
    lot_code: int | None
    category_words: tuple[str, ...]


def plain(text: str) -> str:
    decomposed = unicodedata.normalize("NFKD", (text or "").lower())
    return "".join(char for char in decomposed if not unicodedata.combining(char))


def question_kind(text: str) -> str | None:
    lowered = plain(text)
    if AMOUNT_RE.search(NUMERIC_DATE_RE.sub(" ", lowered)):
        return None
    if QUESTION_RE.search(lowered) or any(marker in lowered for marker in TOTAL_MARKERS):
        return "total"
    if any(marker in lowered for marker in LIST_MARKERS):
        return "list"
    return None


def category_matches(category: str, words: tuple[str, ...]) -> bool:
    available = set(re.findall(r"\w+", plain(category)))
    return all(word in available for word in words)


def has_period_reference(text: str, words: tuple[str, ...] = ()) -> bool:
    tokens = set(re.findall(r"\w+", plain(text)))
    tokens.update(words)
    if tokens & PERIOD_HINTS:
        return True
    return bool(NUMERIC_DATE_RE.search(plain(text)))


def _day(value: date) -> Period:
    return Period(value, value, value.strftime("%d/%m/%Y"))


def _month(year: int, month: int) -> Period:
    following = date(year + month // 12, month % 12 + 1, 1)
    return Period(
        date(year, month, 1), following - timedelta(days=1), f"{MONTHS[month - 1]} de {year}"
    )


def _year(year: int) -> Period:
    return Period(date(year, 1, 1), date(year, 12, 31), str(year))


def _week(today: date, weeks_ago: int) -> Period:
    start = today - timedelta(days=today.weekday() + 7 * weeks_ago)
    end = start + timedelta(days=6)
    return Period(start, end, f"{start:%d/%m/%Y} a {end:%d/%m/%Y}")


def _month_ago(today: date) -> Period:
    last = today.replace(day=1) - timedelta(days=1)
    return _month(last.year, last.month)


def _exact_day(day: int, month: int, year: int | None, today: date) -> Period:
    years = [year] if year else range(today.year, today.year - 9, -1)
    for candidate_year in years:
        try:
            candidate = date(candidate_year, month, day)
        except ValueError:
            continue
        if year or candidate <= today:
            return _day(candidate)
    raise UnsupportedQuestion


def _latest_day(day: int, today: date) -> Period:
    year, month = today.year, today.month
    for _ in range(3):
        try:
            candidate = date(year, month, day)
        except ValueError:
            candidate = None
        if candidate and candidate <= today:
            return _day(candidate)
        year, month = (year, month - 1) if month > 1 else (year - 1, 12)
    raise UnsupportedQuestion


def _named_month(match: re.Match, today: date) -> Period:
    month = PLAIN_MONTHS.index(match["month"]) + 1
    if match["year"]:
        return _month(int(match["year"]), month)
    if match["passado"]:
        return _month(today.year if month < today.month else today.year - 1, month)
    return _month(today.year if month <= today.month else today.year - 1, month)


def _named_day(match: re.Match, today: date) -> Period:
    month = PLAIN_MONTHS.index(match["month"]) + 1
    year = int(match["year"]) if match["year"] else None
    return _exact_day(int(match["day"]), month, year, today)


def _numeric_day(match: re.Match, today: date) -> Period:
    year = int(match["year"]) if match["year"] else None
    if year is not None and year < 100:
        year += 2000
    return _exact_day(int(match["day"]), int(match["month"]), year, today)


PLAIN_MONTHS = tuple(plain(name) for name in MONTHS)
MONTH_NAME = rf"(?P<month>{'|'.join(PLAIN_MONTHS)})(?:\s+(?:de\s+)?(?P<year>20\d\d))?"
MONTH_PASSADO = rf"{MONTH_NAME}(?:\s+(?P<passado>passad[oa]))?"
PERIOD_RULES = tuple(
    (re.compile(rf"\b{pattern}\b"), build)
    for pattern, build in (
        (
            r"(?:dia\s+)?(?P<day>\d{1,2})/(?P<month>\d{1,2})(?:/(?P<year>20\d\d|\d\d))?",
            _numeric_day,
        ),
        (rf"(?:dia\s+)?(?P<day>\d{{1,2}})o?\s+de\s+{MONTH_NAME}", _named_day),
        (rf"(?:mes\s+de\s+)?{MONTH_PASSADO}", _named_month),
        (r"dia\s+(?P<day>\d{1,2})", lambda match, today: _latest_day(int(match["day"]), today)),
        (r"anteontem", lambda match, today: _day(today - timedelta(days=2))),
        (r"ontem", lambda match, today: _day(today - timedelta(days=1))),
        (r"hoje", lambda match, today: _day(today)),
        (r"semana passada", lambda match, today: _week(today, 1)),
        (rf"{THIS_FEM}\s+semana", lambda match, today: _week(today, 0)),
        (r"mes passado", lambda match, today: _month_ago(today)),
        (rf"(?:{THIS}|no|do)\s+mes", lambda match, today: _month(today.year, today.month)),
        (r"ano passado", lambda match, today: _year(today.year - 1)),
        (rf"(?:{THIS}|no|do)\s+ano", lambda match, today: _year(today.year)),
        (r"20\d\d", lambda match, today: _year(int(match[0]))),
    )
)
UNTIL_NOW_RE = re.compile(r"\bate\s+(?:hoje|agora)\b")
LOT_RE = re.compile(r"\blote\s*(\d+)\b")


def parse_expense_query(text: str, today: date) -> ExpenseQuery:
    rest = plain(re.sub(r"\bé\b", " ", (text or "").lower()))
    rest = QUESTION_RE.sub(" ", rest)
    rest = FILLER_PHRASES_RE.sub(" ", rest)
    until_now = bool(UNTIL_NOW_RE.search(rest))
    rest = UNTIL_NOW_RE.sub(" ", rest)

    lots = LOT_RE.findall(rest)
    rest = LOT_RE.sub(" ; ", rest)

    periods: list[Period] = []
    for pattern, build in PERIOD_RULES:
        periods.extend(build(match, today) for match in pattern.finditer(rest))
        rest = pattern.sub(" ; ", rest)

    if len(lots) > 1 or len(periods) > 1:
        raise UnsupportedQuestion
    period = periods[0] if periods else None
    if until_now and period and period.end < today:
        raise UnsupportedQuestion

    words = tuple(word for word in re.findall(r"\w+", rest) if word not in FILLER_WORDS)
    return ExpenseQuery(period, int(lots[0]) if lots else None, words)
