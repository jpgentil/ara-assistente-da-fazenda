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
        self.assertEqual(parse_int_answer("30"), 30)
        self.assertEqual(parse_int_answer("30 cabeças"), 30)
        self.assertEqual(parse_int_answer("1.200"), 1200)
        self.assertIsNone(parse_int_answer("nenhuma"))
        self.assertIsNone(parse_int_answer("uns 30, 2 morreram"))
        self.assertIsNone(parse_int_answer("30 e 2"))
        self.assertIsNone(parse_int_answer("12,5"))
        self.assertIsNone(parse_int_answer("uns 30"))
        self.assertIsNone(parse_int_answer("mais ou menos 30"))
        self.assertIsNone(parse_decimal_answer("30 e 2"))
        self.assertIsNone(parse_decimal_answer("uns 30"))
        self.assertIsNone(parse_decimal_answer("mais ou menos 412"))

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

    def test_heads_answer_with_other_meaning_is_not_a_number(self):
        for text in ("do lote 3", "menos de 30", "30 mil", "não sei, 30", "-30", "30%", "dia 30"):
            with self.subTest(text=text):
                self.assertIsNone(parse_int_answer(text))
        for text in ("foram 30", "pesei 30 cabeças", "30 bois", "deu 30.", "30 cabeça"):
            with self.subTest(text=text):
                self.assertEqual(parse_int_answer(text), 30)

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
