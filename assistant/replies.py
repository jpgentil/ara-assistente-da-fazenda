from datetime import date
from decimal import Decimal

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


def expense_list(rows, count: int, total, scope=()) -> str:
    if not count and scope:
        return f"Não achei despesas{_scope_suffix(scope)}."
    if not count:
        return "Não há despesas nesta fazenda."
    header = f"Despesas desta fazenda{_scope_suffix(scope)}:"
    footer = f"Total: {format_money(total)}."
    shown: list[str] = []
    for index, (category, amount) in enumerate(rows):
        line = f"{category}, {format_money(amount)}"
        leftover = count - index - 1
        extra = [_leftover_expenses(leftover)] if leftover else []
        candidate = "\n".join([header, *shown, line, *extra, footer])
        if len(candidate) > 4096:
            break
        shown.append(line)
    leftover = count - len(shown)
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


def lot_missing_on_farm() -> str:
    return "Não achei esse lote nesta fazenda. De qual lote?"


def ask_lot_or_general() -> str:
    return "De qual lote é, ou é despesa geral da fazenda?"


def ask_lot_confirm(lot_name: str) -> str:
    return f"Foi no {lot_name}?"


def confirmation(description: str) -> str:
    return f"Entendi: {description}. Confirma? Responda sim ou não."
