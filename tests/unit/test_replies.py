from datetime import date

from django.test import SimpleTestCase

from assistant.replies import (
    confirmation,
    expense_list,
    format_kg,
    format_money,
    is_no,
    is_yes,
    parse_decimal_answer,
    parse_int_answer,
    prompt_for,
)


class ReplyHelperTests(SimpleTestCase):
    def test_yes_and_no_variants(self):
        self.assertTrue(is_yes("Sim."))
        self.assertTrue(is_yes("pode salvar"))
        self.assertTrue(is_no("Não!"))
        self.assertTrue(is_no("nao"))
        self.assertFalse(is_yes("talvez"))
        self.assertFalse(is_no("sim"))

    def test_money_and_weight_use_brazilian_format(self):
        self.assertEqual(format_money("1900"), "R$ 1.900")
        self.assertEqual(format_money("1900.5"), "R$ 1.900,50")
        self.assertEqual(format_kg("412"), "412 kg")
        self.assertEqual(format_kg("412.5"), "412,5 kg")

    def test_decimal_and_integer_answers(self):
        self.assertEqual(parse_decimal_answer("1.900 reais"), "1900")
        self.assertEqual(parse_decimal_answer("412,5 kg"), "412.5")
        self.assertIsNone(parse_decimal_answer("muito"))
        self.assertIsNone(parse_decimal_answer("0"))
        self.assertEqual(parse_int_answer("50 cabeças"), 50)
        self.assertIsNone(parse_int_answer("nenhuma"))

    def test_confirmation_repeats_understood_fields(self):
        text = confirmation(
            {
                "intent": "weighing",
                "fields": {
                    "weighed_on": date(2026, 12, 30).isoformat(),
                    "avg_weight_kg": "412",
                    "heads_weighed": 50,
                },
            },
            "Lote 1",
        )
        self.assertIn("Lote 1", text)
        self.assertIn("30/12/2026", text)
        self.assertIn("412 kg", text)
        self.assertIn("50 cabeças", text)
        self.assertIn("sim ou não", text)

    def test_lot_prompt_uses_the_farm_lot_name(self):
        self.assertEqual(prompt_for("lot_confirm", "Lote 1"), "Foi no Lote 1?")
        self.assertEqual(
            prompt_for("lot_or_general"),
            "De qual lote é, ou é despesa geral da fazenda?",
        )
        self.assertEqual(prompt_for("heads_weighed"), "Quantas cabeças você pesou?")
        self.assertEqual(prompt_for("kind"), "Qual foi o manejo?")
        self.assertEqual(prompt_for("done_on"), "Qual foi a data do manejo?")
        self.assertEqual(prompt_for("work_kind"), "Qual foi o manejo do pasto?")
        self.assertEqual(prompt_for("pasture_name"), "Qual o piquete ou pasto?")
        self.assertEqual(prompt_for("pasture_confirm", "Piquete 1"), "Foi no Piquete 1?")
        self.assertEqual(prompt_for("crop"), "Qual foi a cultura?")
        self.assertEqual(prompt_for("area_ha"), "Qual foi a área em hectares?")
        self.assertEqual(prompt_for("plot_name"), "Qual o talhão?")
        self.assertEqual(prompt_for("plot_confirm", "Talhão 1"), "Foi no Talhão 1?")
        self.assertEqual(prompt_for("planted_on"), "Qual foi a data do plantio?")
        self.assertEqual(prompt_for("harvested_on"), "Qual foi a data da colheita?")

    def test_expense_confirmation_names_lot_or_general_farm(self):
        fields = {
            "category": "sal",
            "amount": "1900",
            "spent_on": "2026-12-30",
            "due_on": "2027-01-10",
            "paid": False,
        }
        with_lot = confirmation({"intent": "expense", "fields": fields}, "Lote 1")
        general = confirmation({"intent": "expense", "fields": fields}, "")
        self.assertIn("despesa do Lote 1", with_lot)
        self.assertIn("despesa geral da fazenda", general)
        self.assertNotIn("Lote 1", general)
        self.assertIn("sim ou não", with_lot)
        self.assertIn("sim ou não", general)

    def test_handling_confirmation_repeats_lot_kind_and_date(self):
        text = confirmation(
            {
                "intent": "handling",
                "fields": {"kind": "vermifugação", "done_on": "2026-12-30"},
            },
            "Lote 1",
        )
        self.assertIn("manejo do Lote 1", text)
        self.assertIn("vermifugação", text)
        self.assertIn("30/12/2026", text)
        self.assertIn("sim ou não", text)

    def test_pasture_confirmation_repeats_pasture_kind_and_date(self):
        text = confirmation(
            {
                "intent": "pasture",
                "fields": {
                    "pasture_name": "Piquete 1",
                    "work_kind": "roçagem",
                    "worked_on": "2026-12-30",
                },
            },
            "",
        )
        self.assertIn("Piquete 1", text)
        self.assertIn("roçagem", text)
        self.assertIn("30/12/2026", text)
        self.assertIn("sim ou não", text)

    def test_planting_confirmation_repeats_crop_plot_area_and_date(self):
        text = confirmation(
            {
                "intent": "planting",
                "fields": {
                    "crop": "soja",
                    "plot_name": "Talhão 1",
                    "area_ha": "20",
                    "planted_on": "2026-12-30",
                },
            },
            "",
        )
        self.assertIn("soja", text)
        self.assertIn("Talhão 1", text)
        self.assertIn("20 ha", text)
        self.assertIn("30/12/2026", text)
        self.assertNotIn("variedade", text)
        self.assertIn("sim ou não", text)

    def test_expense_list_stays_within_whatsapp_limit(self):
        rows = [(f"item-{index}", "100") for index in range(400)]
        text = expense_list(rows, "40000")
        self.assertLessEqual(len(text), 4096)
        self.assertIn("Total:", text)
        self.assertIn("item-0", text)
        self.assertNotIn("item-399", text)
        self.assertRegex(text, r"Ficaram de fora \d+ despesas\.")

    def test_expense_list_uses_singular_when_one_expense_is_left_out(self):
        long_name = "x" * 2100
        text = expense_list([(long_name, "100"), (long_name, "100")], "200")
        self.assertLessEqual(len(text), 4096)
        self.assertIn("Ficou de fora 1 despesa.", text)
        self.assertNotIn("Ficaram de fora 1 despesas.", text)
