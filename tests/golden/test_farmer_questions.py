import json
from datetime import date
from decimal import Decimal
from pathlib import Path

from django.test import TestCase

from assistant.service import handle_inbound
from herd.models import Expense, Farm, FarmUser, Lot
from messaging.adapters import InternalAdapter

TABLE = json.loads(Path(__file__).with_name("expense_questions.json").read_text(encoding="utf-8"))
TODAY = date.fromisoformat(TABLE["today"])
PHONE = "5595991000001"
QUESTIONS = ("quanto gastei", "total das despesas", "liste as despesas", "resumo financeiro")
UNKNOWN_QUALIFIERS = (
    "bimestre",
    "safra",
    "quinzena",
    "veterinário",
    "cerca nova",
    "sítio do vizinho",
    "acima de tudo",
    "xyzzy",
)
KNOWN_FILTERS = ("", "hoje", "em novembro", "em 2026", "no lote 1", "com diesel")


class FarmerQuestionTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        farm = Farm.objects.create(name="Fazenda Tabela")
        FarmUser.objects.create(farm=farm, name="Dona", phone=PHONE, role=FarmUser.Role.OWNER)
        lots = {
            code: Lot.objects.create(
                farm=farm,
                name=f"Lote {code}",
                code=code,
                head_count=20,
                entry_date=date(2025, 1, 1),
                entry_avg_weight_kg=Decimal("300"),
            )
            for code in TABLE["lots"]
        }
        for item in TABLE["expenses"]:
            Expense.objects.create(
                farm=farm,
                lot=lots.get(item["lot"]),
                category=item["category"],
                amount=Decimal(item["amount"]),
                spent_on=date.fromisoformat(item["spent_on"]),
                paid=True,
            )
        other = Farm.objects.create(name="Fazenda Vizinha")
        Expense.objects.create(
            farm=other, category="diesel", amount=Decimal("9000"), spent_on=TODAY, paid=True
        )

    def ask(self, text, today=TODAY):
        self.count = getattr(self, "count", 0) + 1
        payload = {"external_id": f"golden-{self.count}", "from_phone": PHONE, "text": text}
        return handle_inbound(InternalAdapter.parse(payload), today=today)

    def test_answered_questions_give_the_right_total(self):
        for item in TABLE["answered"]:
            with self.subTest(question=item["question"]):
                last_line = self.ask(item["question"]).splitlines()[-1]
                self.assertTrue(last_line.startswith("Total"), last_line)
                self.assertTrue(last_line.endswith(f": {item['total']}."), last_line)

    def test_questions_it_cannot_answer_never_show_money(self):
        for question in TABLE["not_answered"]:
            with self.subTest(question=question):
                self.assertNotIn("R$", self.ask(question))

    def test_any_unknown_qualifier_never_shows_money(self):
        for question in QUESTIONS:
            for known in KNOWN_FILTERS:
                for unknown in UNKNOWN_QUALIFIERS:
                    text = " ".join(f"{question} {known} de {unknown}?".split())
                    with self.subTest(question=text):
                        self.assertNotIn("R$", self.ask(text))

    def test_filtered_answer_says_what_was_filtered(self):
        self.assertEqual(
            self.ask("quanto gastei com ração no lote 3 em novembro?"),
            "Total de ração, Lote 3, novembro de 2026: R$ 500.",
        )

    def test_yesterday_on_new_year_sums_only_the_previous_day(self):
        self.assertEqual(self.ask("quanto gastei ontem?"), "Total de 31/12/2026: R$ 20.")

    def test_december_asked_in_january_is_last_december(self):
        self.assertEqual(
            self.ask("quanto gastei em dezembro?"),
            "Total de dezembro de 2026: R$ 320.",
        )

    def test_named_month_without_year_uses_the_latest_month_that_started(self):
        self.assertEqual(
            self.ask("quanto gastei em novembro?"),
            "Total de novembro de 2026: R$ 500.",
        )
        self.assertEqual(
            self.ask("quanto gastei novembro passado?"),
            "Total de novembro de 2026: R$ 500.",
        )
        self.assertEqual(
            self.ask("quanto gastei janeiro passado?"),
            "Total de janeiro de 2026: R$ 0.",
        )
        self.assertEqual(
            self.ask("quanto gastei fevereiro passado?", today=date(2027, 2, 15)),
            "Total de fevereiro de 2026: R$ 0.",
        )
        self.assertEqual(
            self.ask("quanto gastei março passado?", today=date(2027, 3, 10)),
            "Total de março de 2026: R$ 0.",
        )
        self.assertEqual(
            self.ask("quanto gastei em março de 2026?"),
            "Total de março de 2026: R$ 0.",
        )

    def test_lot_total_says_which_lot(self):
        self.assertEqual(self.ask("total de despesas do lote 3"), "Total do Lote 3: R$ 507.")

    def test_numeric_date_without_dia_is_a_query_for_that_day(self):
        self.assertEqual(self.ask("quanto gastei 10/11?"), "Total de 10/11/2026: R$ 0.")
        self.assertEqual(self.ask("quanto gastei 10/11/2026?"), "Total de 10/11/2026: R$ 0.")
        self.assertEqual(self.ask("quanto gastei 05/11?"), "Total de 05/11/2026: R$ 500.")

    def test_unknown_period_asks_which_period_and_shows_no_money(self):
        for question in (
            "quanto gastei no trimestre?",
            "quanto gastei desde novembro?",
            "quanto gastei nos últimos 30 dias?",
            "quanto gastei sexta-feira?",
            "quanto gastei de novembro a dezembro?",
            "quanto gastei passado?",
            "quanto gastei no passado?",
            "quanto gastei passada?",
            "quanto gastei mês passado passado?",
        ):
            with self.subTest(question=question):
                reply = self.ask(question)
                self.assertEqual(
                    reply, "De qual período? Diga um dia, uma semana, um mês ou um ano."
                )
                self.assertNotIn("R$", reply)

    def test_passado_is_not_read_as_an_expense_category(self):
        Expense.objects.create(
            farm=Farm.objects.get(name="Fazenda Tabela"),
            lot=Lot.objects.get(code=1),
            category="ração passado",
            amount=Decimal("60"),
            spent_on=TODAY,
            paid=True,
        )
        reply = self.ask("quanto gastei passado?")
        self.assertEqual(reply, "De qual período? Diga um dia, uma semana, um mês ou um ano.")
        self.assertNotIn("R$", reply)

    def test_two_lots_do_not_ask_which_period(self):
        reply = self.ask("quanto gastei no lote 1 e no lote 3?")
        self.assertNotIn("período", reply.lower())
        self.assertNotIn("R$", reply)

    def test_empty_filtered_list_does_not_say_the_farm_has_no_expenses(self):
        self.assertEqual(
            self.ask("liste as despesas de outubro"),
            "Não achei despesas (outubro de 2026).",
        )
