from datetime import date

from django.test import SimpleTestCase

from extraction.dates import next_day_of_month, parse_day_only, parse_relative_date

TODAY = date(2026, 12, 30)


class DateParsingTests(SimpleTestCase):
    def test_hoje_and_ontem(self):
        self.assertEqual(parse_relative_date("pesei hoje", TODAY), TODAY)
        self.assertEqual(parse_relative_date("vacinei ontem", TODAY), date(2026, 12, 29))

    def test_brazilian_numeric_date(self):
        self.assertEqual(parse_relative_date("foi em 15/11/2026", TODAY), date(2026, 11, 15))
        self.assertEqual(parse_relative_date("foi em 15/11/26", TODAY), date(2026, 11, 15))

    def test_invalid_calendar_date_returns_none(self):
        self.assertIsNone(parse_relative_date("foi em 31/02/2026", TODAY))

    def test_missing_date_returns_none(self):
        self.assertIsNone(parse_relative_date("pesei o lote 1", TODAY))

    def test_day_only_uses_next_occurrence(self):
        self.assertEqual(parse_day_only("vence dia 10", TODAY), date(2027, 1, 10))
        self.assertEqual(next_day_of_month(30, TODAY), TODAY)
        self.assertEqual(next_day_of_month(31, date(2026, 12, 31)), date(2026, 12, 31))

    def test_impossible_day_returns_none(self):
        self.assertIsNone(next_day_of_month(0, TODAY))
        self.assertIsNone(next_day_of_month(32, TODAY))
        self.assertIsNone(parse_day_only("sem dia", TODAY))
