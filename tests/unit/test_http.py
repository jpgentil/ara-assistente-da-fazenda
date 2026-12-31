from urllib.request import Request

from django.test import SimpleTestCase

from assistant.http import urlopen_https


class UrlOpenHttpsTests(SimpleTestCase):
    def test_rejects_http_and_file_urls(self):
        with self.assertRaises(ValueError):
            urlopen_https(Request("http://example.test/v1"), timeout=1)
        with self.assertRaises(ValueError):
            urlopen_https(Request("file:///tmp/secret"), timeout=1)
