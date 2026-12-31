from django.test import SimpleTestCase

from herd.phones import normalize_phone


class NormalizePhoneTests(SimpleTestCase):
    def test_keeps_digits_only(self):
        self.assertEqual(normalize_phone("+55 (95) 99100-0001"), "5595991000001")

    def test_empty_value_becomes_empty_string(self):
        self.assertEqual(normalize_phone(""), "")
        self.assertEqual(normalize_phone(None), "")
