from datetime import date

from django.test import SimpleTestCase

from assistant.records import RECORDS, Draft
from extraction.values import read_lot_answer

TODAY = date(2026, 12, 30)


def missing_fields(intent, fields, uncertain):
    return [item.name for item in Draft(intent, fields, uncertain).missing]


class ServiceRuleTests(SimpleTestCase):
    def test_weighing_requires_heads_and_does_not_fill_them(self):
        missing = missing_fields(
            "weighing",
            {"lot_code": 1, "weighed_on": "2026-12-30", "avg_weight_kg": "412"},
            [],
        )
        self.assertEqual(missing, ["heads_weighed"])

    def test_paid_expense_does_not_require_due_date(self):
        missing = missing_fields(
            "expense",
            {
                "lot_code": 1,
                "category": "sal",
                "amount": "1900",
                "spent_on": "2026-12-30",
                "paid": True,
            },
            [],
        )
        self.assertEqual(missing, [])

    def test_unpaid_expense_requires_due_date(self):
        missing = missing_fields(
            "expense",
            {
                "lot_code": 1,
                "category": "sal",
                "amount": "1900",
                "spent_on": "2026-12-30",
                "paid": False,
            },
            [],
        )
        self.assertEqual(missing, ["due_on"])

    def test_expense_without_lot_does_not_require_lot(self):
        missing = missing_fields(
            "expense",
            {
                "category": "diesel",
                "amount": "200",
                "spent_on": "2026-12-30",
                "paid": True,
            },
            [],
        )
        self.assertEqual(missing, [])

    def test_uncertain_field_counts_as_missing(self):
        missing = missing_fields(
            "vaccination",
            {
                "lot_code": 1,
                "product": "clostridiose",
                "applied_on": "2026-12-29",
                "next_dose_on": "2027-01-28",
            },
            ["next_dose_on"],
        )
        self.assertEqual(missing, ["next_dose_on"])

    def test_field_answers_are_parsed_without_guessing(self):
        self.assertEqual(read_lot_answer("lote 1"), 1)
        self.assertEqual(
            RECORDS["expense"].field("spent_on").read_answer("hoje", TODAY), "2026-12-30"
        )
        self.assertEqual(
            RECORDS["expense"].field("due_on").read_answer("dia 10", TODAY), "2027-01-10"
        )
        self.assertEqual(RECORDS["expense"].field("paid").read_answer("não", TODAY), False)
        self.assertIsNone(RECORDS["weighing"].field("heads_weighed").read_answer("não sei", TODAY))
        self.assertIsNone(
            RECORDS["weighing"].field("avg_weight_kg").read_answer("depois eu vejo", TODAY)
        )
