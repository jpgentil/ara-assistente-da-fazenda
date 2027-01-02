import re
from datetime import date
from decimal import Decimal, InvalidOperation

YES = {"sim", "s", "isso", "confirmo", "pode", "pode salvar", "ok"}
NO = {"não", "nao", "n", "errado"}


def normalize_answer(text: str) -> str:
    return (text or "").strip().lower().strip(".!?")


def is_yes(text: str) -> bool:
    return normalize_answer(text) in YES


def is_no(text: str) -> bool:
    return normalize_answer(text) in NO


def format_date(value: str | date) -> str:
    parsed = value if isinstance(value, date) else date.fromisoformat(str(value))
    return parsed.strftime("%d/%m/%Y")


def format_kg(value) -> str:
    number = Decimal(str(value))
    if number == number.to_integral():
        return f"{int(number)} kg"
    text = format(number, "f").replace(".", ",")
    return f"{text} kg"


def format_money(value) -> str:
    number = Decimal(str(value)).quantize(Decimal("0.01"))
    whole, cents = f"{number:.2f}".split(".")
    grouped = f"{int(whole):,}".replace(",", ".")
    if cents == "00":
        return f"R$ {grouped}"
    return f"R$ {grouped},{cents}"


def unknown_phone() -> str:
    return "Não encontrei este telefone. Fale com o responsável da fazenda."


def permission_denied() -> str:
    return "Você não pode fazer isso nesta fazenda. Fale com o responsável."


def expense_question_unsupported() -> str:
    return (
        "Ainda não sei separar as despesas desse jeito. "
        "Pergunte por um lote, um tipo de despesa, um dia, uma semana, um mês ou um ano."
    )


def expense_period_unknown() -> str:
    return "De qual período? Diga um dia, uma semana, um mês ou um ano."


def cancelled_without_saving() -> str:
    return "Não salvei nada."


def _scope_suffix(scope) -> str:
    return f" ({', '.join(scope)})" if scope else ""


def expense_total(amount, scope=()) -> str:
    if not scope:
        return f"Total das despesas: {format_money(amount)}."
    label = ", ".join(scope)
    preposition = "do" if len(scope) == 1 and scope[0].lower().startswith("lote ") else "de"
    return f"Total {preposition} {label}: {format_money(amount)}."


def _leftover_expenses(count: int) -> str:
    if count == 1:
        return "Ficou de fora 1 despesa."
    return f"Ficaram de fora {count} despesas."


def expense_list(rows, total, scope=()) -> str:
    if not rows and scope:
        return f"Não achei despesas{_scope_suffix(scope)}."
    if not rows:
        return "Não há despesas nesta fazenda."
    header = f"Despesas desta fazenda{_scope_suffix(scope)}:"
    footer = f"Total: {format_money(total)}."
    shown = []
    for index, (category, amount) in enumerate(rows):
        line = f"{category}, {format_money(amount)}"
        leftover = len(rows) - index - 1
        extra = [_leftover_expenses(leftover)] if leftover else []
        candidate = "\n".join([header, *shown, line, *extra, footer])
        if len(candidate) > 4096:
            break
        shown.append(line)
    leftover = len(rows) - len(shown)
    parts = [header, *shown]
    if leftover:
        parts.append(_leftover_expenses(leftover))
    parts.append(footer)
    return "\n".join(parts)[:4096]


def ask_farm(farms) -> str:
    lines = ["Você está em mais de uma fazenda. Responda com o número:"]
    for index, farm in enumerate(farms, start=1):
        lines.append(f"{index}) {farm.name}")
    return "\n".join(lines)


def farm_selected(name: str) -> str:
    return f"Certo, {name}. Pode mandar a pesagem, a vacina ou a despesa."


def farm_choice_failed(farms) -> str:
    return "Não entendi a fazenda. " + ask_farm(farms)


def empty_message() -> str:
    return "Mande a pesagem, a vacina ou a despesa por texto ou áudio."


def audio_failed() -> str:
    return "Não consegui ouvir o áudio. Pode mandar por texto?"


def not_understood() -> str:
    return "Não entendi. Pode contar a pesagem, a vacina ou a despesa?"


def extraction_failed() -> str:
    return "Não consegui entender agora. Pode repetir?"


def ask_to_repeat() -> str:
    return "Não consegui ler uma mensagem sua. Pode mandar de novo?"


def ask_correction() -> str:
    return "Não salvei. O que devo corrigir?"


def ask_yes_or_no() -> str:
    return "Responda sim para salvar ou não para corrigir."


def ask_again(prompt: str) -> str:
    return f"Não entendi. {prompt}"


def saved(intent: str) -> str:
    labels = {
        "weighing": "Salvei a pesagem.",
        "vaccination": "Salvei a vacina.",
        "expense": "Salvei a despesa.",
    }
    return labels.get(intent, "Salvei o registro.")


def lot_missing_on_farm() -> str:
    return "Não achei esse lote nesta fazenda. De qual lote?"


PROMPTS = {
    "lot_code": "De qual lote?",
    "lot_or_general": "De qual lote é, ou é despesa geral da fazenda?",
    "lot_confirm": "Foi no {lot_name}?",
    "weighed_on": "Qual foi a data da pesagem?",
    "avg_weight_kg": "Qual foi o peso médio?",
    "heads_weighed": "Quantas cabeças você pesou?",
    "product": "Qual foi a vacina?",
    "applied_on": "Qual foi a data da vacina?",
    "next_dose_on": "Qual a data do reforço?",
    "category": "Qual foi a despesa?",
    "amount": "Qual foi o valor?",
    "spent_on": "Qual foi a data da compra?",
    "paid": "Essa conta já foi paga? Responda sim ou não.",
    "due_on": "Qual o vencimento?",
}


def prompt_for(field: str, lot_name: str = "") -> str:
    template = PROMPTS[field]
    return template.format(lot_name=lot_name)


def confirmation(draft: dict, lot_name: str) -> str:
    intent = draft.get("intent")
    fields = draft.get("fields") or {}
    if intent == "weighing":
        body = (
            f"pesagem do {lot_name}, {format_date(fields['weighed_on'])}, "
            f"média {format_kg(fields['avg_weight_kg'])}, "
            f"{fields['heads_weighed']} cabeças"
        )
    elif intent == "vaccination":
        body = (
            f"vacina do {lot_name}, {fields['product']}, "
            f"aplicada em {format_date(fields['applied_on'])}, "
            f"reforço em {format_date(fields['next_dose_on'])}"
        )
    elif intent == "expense":
        paid = "já paga" if fields.get("paid") else "ainda não paga"
        due = ""
        if fields.get("due_on"):
            due = f", vence em {format_date(fields['due_on'])}"
        target = f"despesa do {lot_name}" if lot_name else "despesa geral da fazenda"
        body = (
            f"{target}, {fields['category']}, "
            f"{format_money(fields['amount'])}, "
            f"{format_date(fields['spent_on'])}{due}, {paid}"
        )
    else:
        body = "o registro"
    return f"Entendi: {body}. Confirma? Responda sim ou não."


APPROX_RE = re.compile(
    r"\b(?:uns|umas|cerca|aproximadamente|aprox|mais\s+ou\s+menos|por\s+volta|quase)\b|[~]"
)
NUMBER_TOKEN_RE = re.compile(r"\d+(?:[.,]\d+)*")
THOUSANDS_RE = re.compile(r"\d{1,3}(?:\.\d{3})+")
PLAIN_INT_RE = re.compile(r"\d+")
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
UNIT_RE = re.compile(r"r\$|reais|quilo?s?|kg|cabe[cç]as?")


def _plain_answer(text: str) -> str:
    return (text or "").strip().lower()


def _number_tokens(text: str) -> list[str]:
    return NUMBER_TOKEN_RE.findall(text)


def parse_decimal_answer(text: str):
    lowered = _plain_answer(text)
    if not lowered or APPROX_RE.search(lowered):
        return None
    cleaned = UNIT_RE.sub(" ", lowered)
    tokens = _number_tokens(cleaned)
    if len(tokens) != 1:
        return None
    leftover = NUMBER_TOKEN_RE.sub(" ", cleaned)
    if re.search(r"[^\W\d_]", leftover):
        return None
    cleaned = tokens[0]
    if cleaned.count(",") == 1 and cleaned.count(".") >= 1:
        cleaned = cleaned.replace(".", "").replace(",", ".")
    elif cleaned.count(",") == 1:
        cleaned = cleaned.replace(",", ".")
    elif cleaned.count(".") > 1 or (
        cleaned.count(".") == 1
        and len(cleaned.split(".")[-1]) == 3
        and cleaned.split(".")[0].isdigit()
    ):
        cleaned = cleaned.replace(".", "")
    try:
        value = Decimal(cleaned)
    except (InvalidOperation, ValueError):
        return None
    if value <= 0:
        return None
    return format(value, "f")


def parse_int_answer(text: str):
    lowered = _plain_answer(text)
    if not lowered or APPROX_RE.search(lowered):
        return None
    tokens = _number_tokens(lowered)
    if len(tokens) != 1:
        return None
    leftover = NUMBER_TOKEN_RE.sub(" ", lowered)
    if re.search(r"[-%/]", leftover) or set(re.findall(r"\w+", leftover)) - HEADS_WORDS:
        return None
    token = tokens[0]
    if THOUSANDS_RE.fullmatch(token):
        value = int(token.replace(".", ""))
    elif PLAIN_INT_RE.fullmatch(token):
        value = int(token)
    else:
        return None
    if value <= 0:
        return None
    return value
