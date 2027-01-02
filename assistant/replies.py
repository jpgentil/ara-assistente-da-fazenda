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


def format_ha(value) -> str:
    number = Decimal(str(value))
    if number == number.to_integral():
        return f"{int(number)} ha"
    text = format(number, "f").replace(".", ",")
    return f"{text} ha"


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


def _scope_suffix(scope) -> str:
    return f" ({', '.join(scope)})" if scope else ""


def expense_total(amount, scope=()) -> str:
    return f"Total das despesas{_scope_suffix(scope)}: {format_money(amount)}."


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
    return f"Certo, {name}. Pode mandar a pesagem, a vacina, o manejo ou a despesa."


def farm_choice_failed(farms) -> str:
    return "Não entendi a fazenda. " + ask_farm(farms)


def empty_message() -> str:
    return "Mande a pesagem, a vacina, o manejo ou a despesa por texto ou áudio."


def audio_failed() -> str:
    return "Não consegui ouvir o áudio. Pode mandar por texto?"


def not_understood() -> str:
    return "Não entendi. Pode contar a pesagem, a vacina, o manejo ou a despesa?"


def extraction_failed() -> str:
    return "Não consegui entender agora. Pode repetir?"


def save_failed() -> str:
    return "Não consegui salvar. Pode repetir?"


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
        "handling": "Salvei o manejo.",
        "pasture": "Salvei o manejo de pasto.",
        "planting": "Salvei o plantio.",
        "harvest": "Salvei a colheita.",
        "expense": "Salvei a despesa.",
    }
    return labels.get(intent, "Salvei o registro.")


def lot_missing_on_farm() -> str:
    return "Não achei esse lote nesta fazenda. De qual lote?"


def pasture_missing_on_farm() -> str:
    return "Não achei esse pasto nesta fazenda. Qual o piquete ou pasto?"


def plot_missing_on_farm() -> str:
    return "Não achei esse talhão nesta fazenda. Qual o talhão?"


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
    "kind": "Qual foi o manejo?",
    "done_on": "Qual foi a data do manejo?",
    "work_kind": "Qual foi o manejo do pasto?",
    "worked_on": "Qual foi a data do manejo de pasto?",
    "pasture_name": "Qual o piquete ou pasto?",
    "pasture_confirm": "Foi no {lot_name}?",
    "crop": "Qual foi a cultura?",
    "plot_name": "Qual o talhão?",
    "plot_confirm": "Foi no {lot_name}?",
    "area_ha": "Qual foi a área em hectares?",
    "planted_on": "Qual foi a data do plantio?",
    "harvested_on": "Qual foi a data da colheita?",
    "category": "Qual foi a despesa?",
    "amount": "Qual foi o valor?",
    "spent_on": "Qual foi a data da compra?",
    "paid": "Essa conta já foi paga? Responda sim ou não.",
    "due_on": "Qual o vencimento?",
}


def prompt_for(field: str, lot_name: str = "") -> str:
    template = PROMPTS[field]
    return template.format(lot_name=lot_name)


def confirmation(draft: dict, lot_name: str = "") -> str:
    intent = draft.get("intent")
    fields = draft.get("fields") or {}
    lot_name = fields.get("lot_name") or lot_name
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
    elif intent == "handling":
        body = f"manejo do {lot_name}, {fields['kind']}, {format_date(fields['done_on'])}"
    elif intent == "pasture":
        pasture_name = fields.get("pasture_name") or ""
        lot_bit = f" do {lot_name}" if lot_name else ""
        body = (
            f"manejo de pasto{lot_bit} no {pasture_name}, {fields['work_kind']}, "
            f"{format_date(fields['worked_on'])}"
        )
    elif intent == "planting":
        variety = f", variedade {fields['variety']}" if fields.get("variety") else ""
        body = (
            f"plantio de {fields['crop']} no {fields['plot_name']}, "
            f"{format_ha(fields['area_ha'])}, {format_date(fields['planted_on'])}{variety}"
        )
    elif intent == "harvest":
        body = (
            f"colheita de {fields['crop']} no {fields['plot_name']}, "
            f"{format_date(fields['harvested_on'])}"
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


def parse_decimal_answer(text: str):
    cleaned = (
        text.lower()
        .replace("r$", "")
        .replace("reais", "")
        .replace("kg", "")
        .replace("quilos", "")
        .replace("quilo", "")
        .strip()
    )
    cleaned = cleaned.replace(" ", "")
    if not cleaned:
        return None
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
    digits = "".join(ch for ch in text if ch.isdigit())
    if not digits:
        return None
    value = int(digits)
    if value <= 0:
        return None
    return value
