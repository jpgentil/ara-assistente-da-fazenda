from django.test import RequestFactory, SimpleTestCase, override_settings

from messaging.views import _check_token, _tokens_match


class TokenMatchTests(SimpleTestCase):
    def test_compare_digest_accepts_equal_tokens(self):
        self.assertTrue(_tokens_match("abc", "abc"))
        self.assertFalse(_tokens_match("abc", "abd"))
        self.assertFalse(_tokens_match("abc", ""))

    @override_settings(WEBHOOK_TOKEN="secret-token")
    def test_webhook_token_comes_from_the_header_only(self):
        factory = RequestFactory()
        header_request = factory.post(
            "/webhooks/messages",
            HTTP_X_WEBHOOK_TOKEN="secret-token",
        )
        query_request = factory.post("/webhooks/messages?token=secret-token")
        self.assertTrue(_check_token(header_request))
        self.assertFalse(_check_token(query_request))
