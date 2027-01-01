import hashlib
import hmac
import json
import os
import subprocess
import sys

from django.core.management import call_command
from django.test import SimpleTestCase, TestCase, override_settings

from messaging.models import InboundMessage

APP_SECRET = "test-app-secret"
PHONE = "5595991000001"


@override_settings(WEBHOOK_TOKEN="verify-me")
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

    @override_settings(WEBHOOK_TOKEN="verify-me")
    def test_get_compares_the_required_webhook_token(self):
        accepted = self.get_webhook(
            **{
                "hub.mode": "subscribe",
                "hub.verify_token": "verify-me",
                "hub.challenge": "1158201444",
            }
        )
        rejected = self.get_webhook(
            **{
                "hub.mode": "subscribe",
                "hub.verify_token": "wrong-token",
                "hub.challenge": "1158201444",
            }
        )
        self.assertEqual(accepted.status_code, 200)
        self.assertEqual(accepted.content.decode("utf-8"), "1158201444")
        self.assertEqual(rejected.status_code, 403)


def whatsapp_payload(external_id: str, text: str = "bom dia") -> dict:
    return {
        "entry": [
            {
                "changes": [
                    {
                        "value": {
                            "messages": [
                                {
                                    "id": external_id,
                                    "from": PHONE,
                                    "type": "text",
                                    "text": {"body": text},
                                }
                            ]
                        }
                    }
                ]
            }
        ]
    }


def sign_body(raw: bytes, secret: str = APP_SECRET) -> str:
    digest = hmac.new(secret.encode("utf-8"), raw, hashlib.sha256).hexdigest()
    return f"sha256={digest}"


@override_settings(WHATSAPP_APP_SECRET=APP_SECRET)
class WhatsAppWebhookSignatureTests(TestCase):
    def setUp(self):
        call_command("seed_demo", verbosity=0)

    def post_webhook(self, raw: bytes, signature: str | None = None):
        headers = {"HTTP_HOST": "localhost"}
        if signature is not None:
            headers["HTTP_X_HUB_SIGNATURE_256"] = signature
        return self.client.post(
            "/webhooks/whatsapp",
            data=raw,
            content_type="application/json",
            **headers,
        )

    def test_valid_signature_is_accepted(self):
        raw = json.dumps(whatsapp_payload("wamid.sig.ok")).encode("utf-8")
        response = self.post_webhook(raw, sign_body(raw))
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.json()["ok"])
        self.assertEqual(InboundMessage.objects.filter(external_id="wamid.sig.ok").count(), 1)

    def test_invalid_signature_is_forbidden_and_saves_nothing(self):
        raw = json.dumps(whatsapp_payload("wamid.sig.bad")).encode("utf-8")
        response = self.post_webhook(raw, "sha256=" + ("0" * 64))
        self.assertEqual(response.status_code, 403)
        self.assertEqual(InboundMessage.objects.count(), 0)

    def test_missing_signature_is_forbidden_and_saves_nothing(self):
        raw = json.dumps(whatsapp_payload("wamid.sig.missing")).encode("utf-8")
        response = self.post_webhook(raw)
        self.assertEqual(response.status_code, 403)
        self.assertEqual(InboundMessage.objects.count(), 0)

    def test_malformed_signature_is_forbidden_and_saves_nothing(self):
        raw = json.dumps(whatsapp_payload("wamid.sig.malformed")).encode("utf-8")
        response = self.post_webhook(raw, "not-a-signature")
        self.assertEqual(response.status_code, 403)
        self.assertEqual(InboundMessage.objects.count(), 0)

    def test_body_changed_after_signing_is_forbidden_and_saves_nothing(self):
        original = json.dumps(whatsapp_payload("wamid.sig.orig")).encode("utf-8")
        altered = json.dumps(whatsapp_payload("wamid.sig.altered")).encode("utf-8")
        response = self.post_webhook(altered, sign_body(original))
        self.assertEqual(response.status_code, 403)
        self.assertEqual(InboundMessage.objects.count(), 0)


class WhatsAppProductionSecretTests(SimpleTestCase):
    def run_check(self, extra_env: dict[str, str]):
        env = os.environ.copy()
        env["DJANGO_DEBUG"] = "0"
        env["DJANGO_SECRET_KEY"] = "ci-deploy-check-secret-key-with-enough-length-0123456789"
        env["DJANGO_ALLOWED_HOSTS"] = "example.com"
        env.pop("WEBHOOK_TOKEN", None)
        env.pop("WHATSAPP_APP_SECRET", None)
        env.update(extra_env)
        return subprocess.run(
            [sys.executable, "manage.py", "check"],
            env=env,
            capture_output=True,
            text=True,
            check=False,
        )

    def test_production_startup_fails_without_webhook_secrets(self):
        result = self.run_check({})
        self.assertNotEqual(result.returncode, 0)
        combined = result.stdout + result.stderr
        self.assertIn("WEBHOOK_TOKEN", combined)
        self.assertIn("WHATSAPP_APP_SECRET", combined)

    def test_production_startup_succeeds_with_webhook_secrets(self):
        result = self.run_check(
            {
                "WEBHOOK_TOKEN": "ci-only-webhook-token",
                "WHATSAPP_APP_SECRET": "ci-only-app-secret",
            }
        )
        self.assertEqual(result.returncode, 0, result.stderr)
