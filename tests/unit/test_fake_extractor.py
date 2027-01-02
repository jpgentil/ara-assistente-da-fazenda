from datetime import date

from django.test import SimpleTestCase

from extraction.fake import FakeExtractor

TODAY = date(2026, 12, 30)
LOTS = [{"code": 1, "name": "Lote 1"}]


class FakeExtractorTests(SimpleTestCase):
    def setUp(self):
        self.extractor = FakeExtractor()

    def extract(self, text):
        return self.extractor.extract(text, TODAY, LOTS)

    def test_weighing_example_does_not_invent_heads(self):
        result = self.extract("Pesei o lote 1 hoje, deu média de 412 quilos")
        self.assertEqual(result.intent, "weighing")
        self.assertEqual(result.fields["lot_code"], 1)
        self.assertEqual(result.fields["weighed_on"], "2026-12-30")
        self.assertEqual(result.fields["avg_weight_kg"], "412")
        self.assertNotIn("heads_weighed", result.fields)

    def test_expense_example_does_not_invent_lot_date_or_paid(self):
        result = self.extract("Comprei 20 sacos de sal, 1.900 reais, vence dia 10")
        self.assertEqual(result.intent, "expense")
        self.assertEqual(result.fields["amount"], "1900")
        self.assertEqual(result.fields["category"], "sal")
        self.assertEqual(result.fields["due_on"], "2027-01-10")
        self.assertNotIn("lot_code", result.fields)
        self.assertNotIn("spent_on", result.fields)
        self.assertNotIn("paid", result.fields)

    def test_expense_keeps_cited_lot(self):
        result = self.extract("Comprei ração para o lote 1 hoje, 800 reais, já paguei")
        self.assertEqual(result.intent, "expense")
        self.assertEqual(result.fields["lot_code"], 1)
        self.assertEqual(result.fields["category"], "ração")
        self.assertEqual(result.fields["amount"], "800")
        self.assertTrue(result.fields["paid"])

    def test_correction_uses_the_affirmed_lot_not_the_denied_one(self):
        result = self.extract("não é do lote 1, é do lote 2")
        self.assertEqual(result.fields["lot_code"], 2)

    def test_denied_lot_without_affirmed_lot_is_omitted(self):
        result = self.extract("não é do lote 1")
        self.assertNotIn("lot_code", result.fields)

    def test_vaccine_example_resolves_relative_dates(self):
        result = self.extract("Vacinei o lote 1 ontem contra clostridiose, reforço daqui a 30 dias")
        self.assertEqual(result.intent, "vaccination")
        self.assertEqual(result.fields["product"], "clostridiose")
        self.assertEqual(result.fields["applied_on"], "2026-12-29")
        self.assertEqual(result.fields["next_dose_on"], "2027-01-28")

    def test_unknown_text_stays_unknown(self):
        result = self.extract("bom dia")
        self.assertEqual(result.intent, "unknown")
        self.assertEqual(result.fields, {})

    def test_missing_lot_is_left_empty(self):
        result = self.extract("Pesei hoje, deu média de 400 quilos")
        self.assertEqual(result.intent, "weighing")
        self.assertNotIn("lot_code", result.fields)
        self.assertEqual(result.fields["avg_weight_kg"], "400")

    def test_generic_handling_does_not_invent_kind(self):
        result = self.extract("Fiz o manejo do lote 1 hoje")
        self.assertEqual(result.intent, "handling")
        self.assertEqual(result.fields["lot_code"], 1)
        self.assertEqual(result.fields["done_on"], "2026-12-30")
        self.assertNotIn("kind", result.fields)
        self.assertNotIn("weighed_on", result.fields)

    def test_named_handling_kinds_are_extracted(self):
        cases = (
            ("Vermifuguei o lote 1 hoje", "vermifugação"),
            ("Castrei o lote 1 ontem", "castração"),
            ("Fiz a desmama do lote 1 hoje", "desmama"),
            ("Marquei o lote 1 hoje", "marcação"),
            ("Troquei o lote 1 de pasto hoje", "troca de pasto"),
        )
        for text, kind in cases:
            result = self.extract(text)
            self.assertEqual(result.intent, "handling", text)
            self.assertEqual(result.fields["kind"], kind, text)
            self.assertEqual(result.fields["lot_code"], 1, text)

    def test_lot_zero_is_kept_and_not_dropped(self):
        result = self.extract("Vermifuguei o lote 0 hoje")
        self.assertEqual(result.intent, "handling")
        self.assertEqual(result.fields["lot_code"], 0)

    def test_handling_without_date_does_not_invent_date(self):
        result = self.extract("Vermifuguei o lote 1")
        self.assertEqual(result.intent, "handling")
        self.assertEqual(result.fields["kind"], "vermifugação")
        self.assertNotIn("done_on", result.fields)

    def test_pasture_mowing_does_not_invent_missing_fields(self):
        result = self.extract("Rocei o piquete 1 hoje")
        self.assertEqual(result.intent, "pasture")
        self.assertEqual(result.fields["pasture_name"], "piquete 1")
        self.assertEqual(result.fields["work_kind"], "roçagem")
        self.assertEqual(result.fields["worked_on"], "2026-12-30")
        self.assertNotIn("lot_code", result.fields)

    def test_pasture_entry_keeps_cited_lot(self):
        result = self.extract("Coloquei o lote 1 no piquete 1 hoje")
        self.assertEqual(result.intent, "pasture")
        self.assertEqual(result.fields["work_kind"], "entrada")
        self.assertEqual(result.fields["lot_code"], 1)
        self.assertEqual(result.fields["pasture_name"], "piquete 1")

    def test_pasture_without_kind_does_not_invent_kind(self):
        result = self.extract("Manejo do piquete 1 hoje")
        self.assertEqual(result.intent, "pasture")
        self.assertEqual(result.fields["pasture_name"], "piquete 1")
        self.assertNotIn("work_kind", result.fields)

    def test_cattle_pasture_change_is_not_pasture_work(self):
        result = self.extract("Troquei o lote 1 de pasto hoje")
        self.assertEqual(result.intent, "handling")
        self.assertEqual(result.fields["kind"], "troca de pasto")
        moved = self.extract("Mudei o lote 1 de pasto hoje")
        self.assertEqual(moved.intent, "handling")
        self.assertEqual(moved.fields["kind"], "troca de pasto")
        self.assertNotIn("pasture_name", moved.fields)

    def test_planting_does_not_invent_area_or_variety(self):
        result = self.extract("Plantei soja no talhão 1 hoje")
        self.assertEqual(result.intent, "planting")
        self.assertEqual(result.fields["crop"], "soja")
        self.assertEqual(result.fields["plot_name"], "talhão 1")
        self.assertEqual(result.fields["planted_on"], "2026-12-30")
        self.assertNotIn("area_ha", result.fields)
        self.assertNotIn("variety", result.fields)

    def test_planting_keeps_area_and_variety_when_said(self):
        result = self.extract("Plantei milho no talhão 1 ontem, 15 ha, variedade AG 1051")
        self.assertEqual(result.intent, "planting")
        self.assertEqual(result.fields["crop"], "milho")
        self.assertEqual(result.fields["area_ha"], "15")
        self.assertEqual(result.fields["variety"], "AG 1051")
        self.assertEqual(result.fields["planted_on"], "2026-12-29")
        thousands = self.extract("Plantei milho no talhão 1 hoje, 1.234,56 ha")
        self.assertEqual(thousands.fields["area_ha"], "1234.56")
        big = self.extract("Plantei milho no talhão 1 hoje, 10.000,5 ha")
        self.assertEqual(big.fields["area_ha"], "10000.5")
        ambiguous = self.extract("Plantei milho no talhão 1 hoje, 12,345 ha")
        self.assertNotIn("area_ha", ambiguous.fields)

    def test_harvest_extracts_crop_and_plot(self):
        result = self.extract("Colhi a soja do talhão 1 hoje")
        self.assertEqual(result.intent, "harvest")
        self.assertEqual(result.fields["crop"], "soja")
        self.assertEqual(result.fields["plot_name"], "talhão 1")
        self.assertEqual(result.fields["harvested_on"], "2026-12-30")

    def test_buying_corn_is_not_planting(self):
        result = self.extract("Comprei milho, 200 reais, já paguei hoje")
        self.assertEqual(result.intent, "expense")
        self.assertNotIn("crop", result.fields)
