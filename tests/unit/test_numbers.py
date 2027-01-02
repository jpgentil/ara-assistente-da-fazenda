from django.test import SimpleTestCase

from extraction.numbers import normalize_area_ha, parse_area_ha_number, parse_brazilian_number


class BrazilianNumberTests(SimpleTestCase):
    def test_accepts_plain_and_brazilian_forms(self):
        self.assertEqual(parse_brazilian_number("12"), "12")
        self.assertEqual(parse_brazilian_number("12,34"), "12.34")
        self.assertEqual(parse_brazilian_number("1.234,56"), "1234.56")
        self.assertEqual(parse_brazilian_number("10.000,5"), "10000.5")
        self.assertEqual(parse_brazilian_number("1.234"), "1234")

    def test_rejects_ambiguous_or_empty_forms(self):
        self.assertIsNone(parse_brazilian_number("12,345"))
        self.assertIsNone(parse_brazilian_number("1.5"))
        self.assertIsNone(parse_brazilian_number("12.34"))
        self.assertIsNone(parse_brazilian_number("12.3456"))
        self.assertIsNone(parse_brazilian_number(""))
        self.assertIsNone(parse_brazilian_number("0"))

    def test_area_parser_strips_unit_and_rejects_out_of_range(self):
        self.assertEqual(parse_area_ha_number("1.234,56 ha"), "1234.56")
        self.assertEqual(parse_area_ha_number("10.000,5 hectares"), "10000.5")
        self.assertIsNone(parse_area_ha_number("12,345 ha"))
        self.assertIsNone(parse_area_ha_number("123456789 ha"))
        self.assertEqual(normalize_area_ha("1234.56"), "1234.56")
        self.assertIsNone(normalize_area_ha("12.3456"))
