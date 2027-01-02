from datetime import date

from django.test import SimpleTestCase

from extraction.dates import read_expected_date, read_past_date

TODAY = date(2026, 12, 30)


class DateParsingTests(SimpleTestCase):
    def test_hoje_and_ontem(self):
        self.assertEqual(read_past_date("pesei hoje", TODAY), TODAY)
        self.assertEqual(read_past_date("vacinei ontem", TODAY), date(2026, 12, 29))

    def test_brazilian_numeric_date(self):
        self.assertEqual(read_past_date("foi em 15/11/2026", TODAY), date(2026, 11, 15))
        self.assertEqual(read_past_date("foi em 15/11/26", TODAY), date(2026, 11, 15))

    def test_invalid_calendar_date_returns_none(self):
        self.assertIsNone(read_past_date("foi em 31/02/2026", TODAY))

    def test_missing_date_returns_none(self):
        self.assertIsNone(read_past_date("pesei o lote 1", TODAY))

    def test_day_only_uses_next_occurrence(self):
        self.assertEqual(read_expected_date("vence dia 10", TODAY), date(2027, 1, 10))
        self.assertEqual(read_expected_date("dia 30", TODAY), TODAY)
        self.assertEqual(read_expected_date("dia 31", date(2026, 12, 31)), date(2026, 12, 31))

    def test_impossible_day_returns_none(self):
        self.assertIsNone(read_expected_date("dia 0", TODAY))
        self.assertIsNone(read_expected_date("dia 32", TODAY))
        self.assertIsNone(read_expected_date("sem dia", TODAY))

    def test_event_without_year_is_the_most_recent_one(self):
        january = date(2027, 1, 2)
        self.assertEqual(read_past_date("31/12", january), date(2026, 12, 31))
        self.assertEqual(read_past_date("02/01", january), january)
        self.assertEqual(read_past_date("29/02", january), date(2024, 2, 29))
        self.assertEqual(read_past_date("dia 31", date(2027, 3, 1)), date(2027, 1, 31))
        self.assertEqual(read_past_date("dia 1", january), date(2027, 1, 1))

    def test_event_is_never_in_the_future(self):
        january = date(2027, 1, 2)
        self.assertIsNone(read_past_date("31/12/2027", january))
        self.assertIsNone(read_past_date("amanhã", january))

    def test_expected_date_without_year_is_the_next_one(self):
        december = date(2026, 12, 30)
        self.assertEqual(read_expected_date("10/02", december), date(2027, 2, 10))
        self.assertEqual(read_expected_date("30/12", december), december)
        self.assertEqual(read_expected_date("amanhã", december), date(2026, 12, 31))
        self.assertEqual(read_expected_date("01/12/2026", december), date(2026, 12, 1))
