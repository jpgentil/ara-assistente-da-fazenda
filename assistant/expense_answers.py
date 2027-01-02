from datetime import date
from decimal import Decimal

from django.db.models import Count, QuerySet, Sum

from assistant.expense_query import (
    ExpenseQuery,
    UnsupportedQuestion,
    category_matches,
    has_period_reference,
    parse_expense_query,
    question_kind,
)
from assistant.replies import (
    expense_list,
    expense_period_unknown,
    expense_question_unsupported,
    expense_total,
    lot_missing_on_farm,
    permission_denied,
)
from herd.models import Expense, Farm, FarmUser
from herd.permissions import can_view
from messaging.models import InboundMessage

MAX_LISTED = 512


class CannotAnswer(Exception):
    def __init__(self, reply: str):
        super().__init__(reply)
        self.reply = reply


def answer_expense_question(
    user: FarmUser, inbound: InboundMessage, text: str, today: date
) -> str | None:
    kind = question_kind(text)
    if kind is None:
        return None
    if not can_view(user.role, "expense"):
        inbound.status = InboundMessage.Status.REJECTED
        return permission_denied()
    try:
        expenses, scope = _filtered(user.farm, _parse(text, today))
    except CannotAnswer as error:
        inbound.status = InboundMessage.Status.NEEDS_INFO
        return error.reply

    inbound.status = InboundMessage.Status.RECEIVED
    summary = expenses.aggregate(total=Sum("amount"), count=Count("id"))
    total = summary["total"] or Decimal("0")
    if kind == "list":
        rows = expenses.order_by("-spent_on", "-id").values_list("category", "amount")
        return expense_list(rows[:MAX_LISTED], summary["count"], total, scope)
    return expense_total(total, scope)


def _parse(text: str, today: date) -> ExpenseQuery:
    try:
        return parse_expense_query(text, today)
    except UnsupportedQuestion as error:
        if has_period_reference(text):
            raise CannotAnswer(expense_period_unknown()) from error
        raise CannotAnswer(expense_question_unsupported()) from error


def _filtered(farm: Farm, query: ExpenseQuery) -> tuple[QuerySet[Expense], list[str]]:
    expenses = Expense.objects.filter(farm=farm)
    scope = []
    if query.lot_code is not None:
        lot = farm.lots.filter(code=query.lot_code).first()
        if lot is None:
            raise CannotAnswer(lot_missing_on_farm())
        expenses = expenses.filter(lot=lot)
        scope.append(lot.name)
    if query.period:
        expenses = expenses.filter(spent_on__range=(query.period.start, query.period.end))
        scope.append(query.period.label)
    if query.category_words:
        matching = _matching_categories(farm, query.category_words)
        expenses = expenses.filter(category__in=matching)
        many = len(matching) > 3
        scope.insert(0, " ".join(query.category_words) if many else " e ".join(matching))
    return expenses, scope


def _matching_categories(farm: Farm, words: tuple[str, ...]) -> list[str]:
    if has_period_reference("", words):
        raise CannotAnswer(expense_period_unknown())
    known = Expense.objects.filter(farm=farm).order_by().values_list("category", flat=True)
    matching = sorted(name for name in known.distinct() if category_matches(name, words))
    if not matching:
        raise CannotAnswer(expense_question_unsupported())
    return matching
