from unittest.mock import patch
from urllib.request import Request

from django.test import SimpleTestCase, TestCase

from assistant.http import urlopen_https

REQUEST = Request("https://example.com/")


class ExternalCallTests(TestCase):
    def test_external_call_inside_a_transaction_is_refused(self):
        with patch("assistant.http.urlopen") as mocked, self.assertRaises(RuntimeError) as caught:
            urlopen_https(REQUEST, timeout=1)
        mocked.assert_not_called()
        self.assertIn("transaction", str(caught.exception))


class ExternalCallOutsideTransactionTests(SimpleTestCase):
    databases = ["default"]

    def test_external_call_outside_a_transaction_goes_through(self):
        with patch("assistant.http.urlopen", return_value="ok"):
            self.assertEqual(urlopen_https(REQUEST, timeout=1), "ok")
