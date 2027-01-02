import re
from dataclasses import dataclass

NUMBER = r"\d++(?:[.,]\d++)*+"
DIGITS_RE = re.compile(r"\d+")
NUMBER_RE = re.compile(NUMBER)
COUNT_RE = re.compile(r"[1-9]\d{0,2}(?:\.\d{3})+|\d+")
GROUPED_RE = re.compile(r"[1-9]\d{0,2}(?:\.\d{3})+(?:,\d{1,2})?")
PLAIN_RE = re.compile(r"\d+(?:[.,]\d{1,2})?")
ALONE_BEFORE = r"(?<![-\d.,])(?<!\d\s)"
ALONE_AFTER = r"(?!\s+(?:mil\b|\d))"
MONEY_PATTERNS = (
    rf"{ALONE_BEFORE}({NUMBER})\s*reais\b(?!\s+e\s+\d+\s+centavos)",
    rf"r\$\s*({NUMBER}){ALONE_AFTER}",
)
WEIGHT_PATTERNS = (
    rf"(?:média|media|peso)\s*(?:de\s*)?({NUMBER}){ALONE_AFTER}",
    rf"{ALONE_BEFORE}({NUMBER})\s*(?:kg|quilos)\b",
)
HEADS_PATTERNS = (rf"{ALONE_BEFORE}({NUMBER})\s*cabeças",)
AMOUNT_RE = re.compile(r"r\$\s*\d|\d\s*(?:mil\s+)?reais\b|,\s*\d|\b(?:gastei|comprei|paguei)\s+\d")
NOT_A_COUNT_RE = re.compile(r"[-%/~]")
UNIT_RE = re.compile(r"r\$|reais|quilo?s?|kg|cabe[cç]as?")
HEADS_WORDS = frozenset(
    [
        "foi",
        "foram",
        "deu",
        "pesei",
        "pesamos",
        "eram",
        "são",
        "cabeça",
        "cabeças",
        "cabeca",
        "cabecas",
        "animal",
        "animais",
        "boi",
        "bois",
        "vaca",
        "vacas",
        "gado",
        "novilho",
        "novilhos",
        "novilha",
        "novilhas",
        "bezerro",
        "bezerros",
    ]
)

NOT_A_LOT = r"(?!\d|[.,/]\d|\s*(?:mil|kg|cabe|\w+s\b))"
NEXT_LOT = rf"\s+(?:e|ou|a)\s+(?:(?:[dn]?o|lote)\s+)*\d+{NOT_A_LOT}"
LOT_RE = re.compile(
    rf"\blote\s*(?P<codes>\d+\b(?:(?:\s*,\s*\d+)*{NEXT_LOT}|(?:(?:\s*,\s*\d+)+|(?:[/-]\d+)+)(?=[\s.;!?]*$))*)"
)
DENIED_BEFORE_RE = re.compile(
    r"\bn[ãa]o\s+(?:(?:(?:é|e|foi|era)\s+)?(?:de|d?[oa]|n[oa])\s+|sei\b[^,;.]*)$"
)
DENIED_AFTER_RE = re.compile(r"[\s,?]*\bn[ãa]o(?:\s+(?:é|e|foi))?\s*(?:[,.;!?]|$)")


def _normalized(token: str) -> str | None:
    if GROUPED_RE.fullmatch(token):
        text = token.replace(".", "").replace(",", ".")
    elif PLAIN_RE.fullmatch(token):
        text = token.replace(",", ".")
    else:
        return None
    whole, dot, cents = text.partition(".")
    value = f"{int(whole)}{dot}{cents}"
    return value if value.strip("0.") else None


def _count(token: str) -> int | None:
    return int(token.replace(".", "")) or None if COUNT_RE.fullmatch(token) else None


def _only_token(text: str) -> tuple[str, str] | None:
    lowered = (text or "").strip().lower()
    tokens = NUMBER_RE.findall(lowered)
    if len(tokens) != 1:
        return None
    rest = NUMBER_RE.sub(" ", lowered)
    return None if NOT_A_COUNT_RE.search(rest) else (tokens[0], rest)


def read_decimal_answer(text: str) -> str | None:
    found = _only_token(text)
    if found is None or re.search(r"[^\W\d_]", UNIT_RE.sub(" ", found[1])):
        return None
    return _normalized(found[0])


def read_count_answer(text: str) -> int | None:
    found = _only_token(text)
    if found is None or set(re.findall(r"\w+", found[1])) - HEADS_WORDS:
        return None
    return _count(found[0])


def _first_token(lowered: str, patterns: tuple[str, ...]) -> str | None:
    matches = (re.search(pattern, lowered) for pattern in patterns)
    return next((match.group(1) for match in matches if match), None)


def read_money(lowered: str) -> str | None:
    return _normalized(_first_token(lowered, MONEY_PATTERNS) or "")


def read_weight(lowered: str) -> str | None:
    return _normalized(_first_token(lowered, WEIGHT_PATTERNS) or "")


def read_heads(lowered: str) -> int | None:
    return _count(_first_token(lowered, HEADS_PATTERNS) or "")


def mentions_amount(lowered: str) -> bool:
    return bool(AMOUNT_RE.search(lowered))


@dataclass(frozen=True)
class Lots:
    affirmed: frozenset[int]
    denied: frozenset[int]
    rest: str

    @property
    def only(self) -> int | None:
        return (next(iter(self.affirmed)) or None) if len(self.affirmed) == 1 else None

    @property
    def unclear(self) -> bool:
        cited = self.affirmed or self.denied
        return bool(cited) and self.only is None


def read_lots(text: str) -> Lots:
    lowered = (text or "").lower()
    affirmed: set[int] = set()
    denied: set[int] = set()
    for match in LOT_RE.finditer(lowered):
        codes = {int(code) for code in DIGITS_RE.findall(match["codes"])}
        before, after = lowered[: match.start()], lowered[match.end() :]
        is_denied = DENIED_BEFORE_RE.search(before) or DENIED_AFTER_RE.match(after)
        (denied if is_denied else affirmed).update(codes)
    return Lots(frozenset(affirmed), frozenset(denied), LOT_RE.sub(" ; ", lowered))


def read_lot_answer(text: str) -> int | None:
    bare = (text or "").strip()
    return int(bare) or None if re.fullmatch(r"\d+", bare) else read_lots(text).only
