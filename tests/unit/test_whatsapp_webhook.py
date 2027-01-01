from django.test import SimpleTestCase, override_settings


@override_settings(WHATSAPP_VERIFY_TOKEN="verify-me")
class WhatsAppWebhookVerificationTests(SimpleTestCase):
    def get_webhook(self, **params):
        return self.client.get("/webhooks/whatsapp", params, HTTP_HOST="localhost")

    def test_verification_echoes_challenge_as_plain_text(self):
        challenge = "1158201444"
        response = self.get_webhook(
            **{
                "hub.mode": "subscribe",
                "hub.verify_token": "verify-me",
                "hub.challenge": challenge,
            }
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.content.decode("utf-8"), challenge)
        content_type = response["Content-Type"]
        self.assertTrue(content_type.startswith("text/plain"))
        self.assertNotIn("html", content_type.lower())

    def test_verification_response_cannot_be_interpreted_as_html(self):
        challenge = "<script>alert(1)</script>"
        response = self.get_webhook(
            **{
                "hub.mode": "subscribe",
                "hub.verify_token": "verify-me",
                "hub.challenge": challenge,
            }
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.content.decode("utf-8"), challenge)
        content_type = response["Content-Type"]
        self.assertTrue(content_type.startswith("text/plain"))
        self.assertNotIn("html", content_type.lower())

    def test_wrong_verify_token_is_forbidden(self):
        response = self.get_webhook(
            **{
                "hub.mode": "subscribe",
                "hub.verify_token": "wrong-token",
                "hub.challenge": "1158201444",
            }
        )
        self.assertEqual(response.status_code, 403)
        self.assertEqual(response.content.decode("utf-8"), "forbidden")

    def test_wrong_mode_is_forbidden(self):
        response = self.get_webhook(
            **{
                "hub.mode": "unsubscribe",
                "hub.verify_token": "verify-me",
                "hub.challenge": "1158201444",
            }
        )
        self.assertEqual(response.status_code, 403)
        self.assertEqual(response.content.decode("utf-8"), "forbidden")
