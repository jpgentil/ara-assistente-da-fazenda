from django.test import SimpleTestCase

from extraction.schema import ExtractionError, validate_extraction


class ExtractionSchemaTests(SimpleTestCase):
    def test_valid_payload_normalizes_fields(self):
        extraction = validate_extraction(
            {
                "intent": "weighing",
                "confidence": "high",
                "fields": {
                    "lot_code": "1",
                    "weighed_on": "2026-12-30",
                    "avg_weight_kg": "412,5",
                    "heads_weighed": 50,
                    "ignored": "nope",
                },
                "missing": [],
                "uncertain": [],
            }
        )
        self.assertEqual(extraction.intent, "weighing")
        self.assertEqual(extraction.fields["lot_code"], 1)
        self.assertEqual(extraction.fields["avg_weight_kg"], "412.5")
        self.assertEqual(extraction.fields["heads_weighed"], 50)
        self.assertNotIn("ignored", extraction.fields)

    def test_paid_accepts_portuguese_words(self):
        paid = validate_extraction({"fields": {"paid": "sim"}})
        unpaid = validate_extraction({"fields": {"paid": "não"}})
        self.assertTrue(paid.fields["paid"])
        self.assertFalse(unpaid.fields["paid"])

    def test_rejects_invalid_intent_date_and_amount(self):
        with self.assertRaises(ExtractionError):
            validate_extraction({"intent": "photo"})
        with self.assertRaises(ExtractionError):
            validate_extraction({"fields": {"weighed_on": "30/12/2026"}})
        with self.assertRaises(ExtractionError):
            validate_extraction({"fields": {"amount": "0"}})
        with self.assertRaises(ExtractionError):
            validate_extraction({"fields": {"heads_weighed": -2}})
        with self.assertRaises(ExtractionError):
            validate_extraction({"fields": {"heads_weighed": 0}})
        zero_lot = validate_extraction({"fields": {"lot_code": 0}})
        self.assertEqual(zero_lot.fields["lot_code"], 0)

    def test_rejects_non_object_payload(self):
        with self.assertRaises(ExtractionError):
            validate_extraction(["not", "an", "object"])

    def test_empty_fields_are_omitted_not_invented(self):
        extraction = validate_extraction(
            {"intent": "expense", "fields": {"amount": "1900", "category": ""}}
        )
        self.assertEqual(extraction.fields, {"amount": "1900"})
        self.assertNotIn("lot_code", extraction.fields)
        self.assertNotIn("spent_on", extraction.fields)

    def test_handling_payload_keeps_kind_and_date(self):
        extraction = validate_extraction(
            {
                "intent": "handling",
                "confidence": "high",
                "fields": {
                    "lot_code": 1,
                    "kind": "vermifugação",
                    "done_on": "2026-12-30",
                },
            }
        )
        self.assertEqual(extraction.intent, "handling")
        self.assertEqual(extraction.fields["kind"], "vermifugação")
        self.assertEqual(extraction.fields["done_on"], "2026-12-30")

    def test_pasture_payload_keeps_name_kind_and_date(self):
        extraction = validate_extraction(
            {
                "intent": "pasture",
                "confidence": "high",
                "fields": {
                    "pasture_name": "piquete 1",
                    "work_kind": "roçagem",
                    "worked_on": "2026-12-30",
                },
            }
        )
        self.assertEqual(extraction.intent, "pasture")
        self.assertEqual(extraction.fields["pasture_name"], "piquete 1")
        self.assertEqual(extraction.fields["work_kind"], "roçagem")
        self.assertEqual(extraction.fields["worked_on"], "2026-12-30")

    def test_planting_payload_keeps_crop_area_and_optional_variety(self):
        extraction = validate_extraction(
            {
                "intent": "planting",
                "confidence": "high",
                "fields": {
                    "crop": "soja",
                    "plot_name": "talhão 1",
                    "area_ha": "20,5",
                    "planted_on": "2026-12-30",
                    "variety": "",
                },
            }
        )
        self.assertEqual(extraction.intent, "planting")
        self.assertEqual(extraction.fields["area_ha"], "20.5")
        self.assertNotIn("variety", extraction.fields)
