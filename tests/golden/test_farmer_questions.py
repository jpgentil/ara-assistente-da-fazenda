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

    def ask(self, text):
        self.count = getattr(self, "count", 0) + 1
        payload = {"external_id": f"golden-{self.count}", "from_phone": PHONE, "text": text}
        return handle_inbound(InternalAdapter.parse(payload), today=TODAY)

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
            "Total das despesas (ração, Lote 3, novembro de 2026): R$ 500.",
        )

    def test_empty_filtered_list_does_not_say_the_farm_has_no_expenses(self):
        self.assertEqual(
            self.ask("liste as despesas de outubro"),
            "Não achei despesas (outubro de 2026).",
        )
