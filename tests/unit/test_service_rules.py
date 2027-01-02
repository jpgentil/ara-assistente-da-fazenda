from datetime import date

from django.test import SimpleTestCase

from assistant.service import _missing_fields, _parse_field, _parse_lot_answer

TODAY = date(2026, 12, 30)


class ServiceRuleTests(SimpleTestCase):
    def test_weighing_requires_heads_and_does_not_fill_them(self):
        missing = _missing_fields(
            "weighing",
            {"lot_code": 1, "weighed_on": "2026-12-30", "avg_weight_kg": "412"},
            [],
        )
        self.assertEqual(missing, ["heads_weighed"])

    def test_handling_requires_kind_and_date_and_does_not_fill_them(self):
        missing = _missing_fields("handling", {"lot_code": 1}, [])
        self.assertEqual(missing, ["kind", "done_on"])

    def test_pasture_mowing_does_not_require_lot(self):
        missing = _missing_fields(
            "pasture",
            {"pasture_name": "Piquete 1", "work_kind": "roçagem", "worked_on": "2026-12-30"},
            [],
        )
        self.assertEqual(missing, [])

    def test_planting_requires_crop_plot_area_and_date(self):
        missing = _missing_fields("planting", {"plot_name": "Talhão 1"}, [])
        self.assertEqual(missing, ["crop", "area_ha", "planted_on"])

    def test_harvest_does_not_require_quantity(self):
        missing = _missing_fields(
            "harvest",
            {"crop": "soja", "plot_name": "Talhão 1", "harvested_on": "2026-12-30"},
            [],
        )
        self.assertEqual(missing, [])

    def test_pasture_entry_requires_lot_and_does_not_fill_it(self):
        missing = _missing_fields(
            "pasture",
            {"pasture_name": "Piquete 1", "work_kind": "entrada", "worked_on": "2026-12-30"},
            [],
        )
        self.assertEqual(missing, ["lot_code"])

    def test_paid_expense_does_not_require_due_date(self):
        missing = _missing_fields(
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
        missing = _missing_fields(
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
        missing = _missing_fields(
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
        missing = _missing_fields(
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
        self.assertEqual(_parse_lot_answer("lote 1"), 1)
        self.assertEqual(_parse_field("spent_on", "hoje", TODAY), "2026-12-30")
        self.assertEqual(_parse_field("due_on", "dia 10", TODAY), "2027-01-10")
        self.assertEqual(_parse_field("paid", "não", TODAY), False)
        self.assertIsNone(_parse_field("heads_weighed", "não sei", TODAY))
        self.assertIsNone(_parse_field("avg_weight_kg", "depois eu vejo", TODAY))
        self.assertEqual(_parse_field("done_on", "hoje", TODAY), "2026-12-30")
        self.assertEqual(_parse_field("kind", "vermifugação", TODAY), "vermifugação")
        self.assertIsNone(_parse_field("kind", "   ", TODAY))
        self.assertIsNone(_parse_field("kind", "não", TODAY))
        self.assertIsNone(_parse_field("kind", "sim", TODAY))
        self.assertIsNone(_parse_field("kind", "x" * 130, TODAY))
        self.assertEqual(_parse_lot_answer("lote 0"), 0)
        self.assertEqual(_parse_field("worked_on", "hoje", TODAY), "2026-12-30")
        self.assertEqual(_parse_field("work_kind", "roçagem", TODAY), "roçagem")
        self.assertIsNone(_parse_field("work_kind", "não", TODAY))
        self.assertEqual(_parse_field("pasture_name", "piquete 1", TODAY), "piquete 1")
        self.assertEqual(_parse_field("planted_on", "hoje", TODAY), "2026-12-30")
        self.assertEqual(_parse_field("area_ha", "20 ha", TODAY), "20")
        self.assertEqual(_parse_field("area_ha", "12,34 ha", TODAY), "12.34")
        self.assertEqual(_parse_field("area_ha", "1.234,5 ha", TODAY), "1234.5")
        self.assertEqual(_parse_field("area_ha", "1.234 ha", TODAY), "1234")
        self.assertIsNone(_parse_field("area_ha", "12,345 ha", TODAY))
        self.assertEqual(_parse_field("area_ha", "12.345 ha", TODAY), "12345")
        self.assertEqual(_parse_field("area_ha", "1.234,56 ha", TODAY), "1234.56")
        self.assertEqual(_parse_field("area_ha", "10.000,5 ha", TODAY), "10000.5")
        self.assertIsNone(_parse_field("area_ha", "1.5 ha", TODAY))
        self.assertIsNone(_parse_field("area_ha", "12.3456 ha", TODAY))
        self.assertIsNone(_parse_field("area_ha", "123456789 ha", TODAY))
        self.assertEqual(_parse_field("crop", "soja", TODAY), "soja")
        self.assertIsNone(_parse_field("crop", "não", TODAY))
        self.assertEqual(_parse_field("plot_name", "talhão 1", TODAY), "talhão 1")
