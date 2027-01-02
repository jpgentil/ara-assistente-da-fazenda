import hashlib
import hmac
import json
import os
import subprocess
import sys
from unittest.mock import patch

from django.core.management import call_command
from django.test import SimpleTestCase, TestCase, TransactionTestCase, override_settings

from herd.models import Farm, FarmUser, Lot, Vaccination
from messaging.models import InboundMessage
from tests.queue import empty_queue, work_the_queue
from tests.unit.test_adapters import ACCESS_TOKEN, PHONE_NUMBER_ID, graph_http_error, graph_success

APP_SECRET = "test-app-secret"
PHONE = "5595991000001"


@override_settings(WHATSAPP_VERIFY_TOKEN="verify-me", WEBHOOK_TOKEN="internal-token")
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

    def test_internal_webhook_token_does_not_verify_the_meta_get(self):
        response = self.get_webhook(
            **{
                "hub.mode": "subscribe",
                "hub.verify_token": "internal-token",
                "hub.challenge": "1158201444",
            }
        )
        self.assertEqual(response.status_code, 403)
        self.assertEqual(response.content.decode("utf-8"), "forbidden")


@override_settings(WHATSAPP_VERIFY_TOKEN="verify-me", WEBHOOK_TOKEN="internal-token")
class WebhookTokenIsolationTests(TestCase):
    def setUp(self):
        call_command("seed_demo", verbosity=0)

    def post_internal(self, token: str):
        return self.client.post(
            "/webhooks/messages",
            data=json.dumps(
                {
                    "external_id": "token-isolation-1",
                    "from_phone": PHONE,
                    "text": "bom dia",
                }
            ),
            content_type="application/json",
            HTTP_HOST="localhost",
            HTTP_X_WEBHOOK_TOKEN=token,
        )

    def test_verify_token_does_not_authorize_internal_webhook(self):
        response = self.post_internal("verify-me")
        self.assertEqual(response.status_code, 401)
        self.assertEqual(InboundMessage.objects.count(), 0)

    def test_webhook_token_authorizes_internal_webhook(self):
        response = self.post_internal("internal-token")
        self.assertEqual(response.status_code, 200)


def whatsapp_payload(external_id: str, text: str = "bom dia", phone: str = PHONE) -> dict:
    return {
        "entry": [
            {
                "changes": [
                    {
                        "value": {
                            "messages": [
                                {
                                    "id": external_id,
                                    "from": phone,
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
        env.pop("WHATSAPP_VERIFY_TOKEN", None)
        env.pop("WHATSAPP_APP_SECRET", None)
        env.pop("WHATSAPP_ACCESS_TOKEN", None)
        env.pop("WHATSAPP_PHONE_NUMBER_ID", None)
        env.pop("DATABASE_URL", None)
        env.update(extra_env)
        return subprocess.run(
            [sys.executable, "manage.py", "check"],
            env=env,
            capture_output=True,
            text=True,
            check=False,
        )

    def test_production_startup_fails_without_webhook_secrets(self):
        result = self.run_check({"DATABASE_URL": "postgres://ci:ci@127.0.0.1:5432/ci"})
        self.assertNotEqual(result.returncode, 0)
        combined = result.stdout + result.stderr
        self.assertIn("WEBHOOK_TOKEN", combined)
        self.assertIn("WHATSAPP_VERIFY_TOKEN", combined)
        self.assertIn("WHATSAPP_APP_SECRET", combined)
        self.assertIn("WHATSAPP_ACCESS_TOKEN", combined)
        self.assertIn("WHATSAPP_PHONE_NUMBER_ID", combined)

    def test_production_startup_succeeds_with_webhook_secrets(self):
        result = self.run_check(
            {
                "WEBHOOK_TOKEN": "ci-only-webhook-token",
                "WHATSAPP_VERIFY_TOKEN": "ci-only-verify-token",
                "WHATSAPP_APP_SECRET": "ci-only-app-secret",
                "WHATSAPP_ACCESS_TOKEN": "ci-only-access-token",
                "WHATSAPP_PHONE_NUMBER_ID": "ci-only-phone-number-id",
                "DATABASE_URL": "postgres://ci:ci@127.0.0.1:5432/ci",
            }
        )
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_production_startup_fails_without_send_credentials(self):
        result = self.run_check(
            {
                "WEBHOOK_TOKEN": "ci-only-webhook-token",
                "WHATSAPP_VERIFY_TOKEN": "ci-only-verify-token",
                "WHATSAPP_APP_SECRET": "ci-only-app-secret",
                "DATABASE_URL": "postgres://ci:ci@127.0.0.1:5432/ci",
            }
        )
        self.assertNotEqual(result.returncode, 0)
        combined = result.stdout + result.stderr
        self.assertIn("WHATSAPP_ACCESS_TOKEN", combined)
        self.assertIn("WHATSAPP_PHONE_NUMBER_ID", combined)

    def test_production_startup_rejects_equal_webhook_and_verify_tokens(self):
        result = self.run_check(
            {
                "WEBHOOK_TOKEN": "same-token",
                "WHATSAPP_VERIFY_TOKEN": "same-token",
                "WHATSAPP_APP_SECRET": "ci-only-app-secret",
                "WHATSAPP_ACCESS_TOKEN": "ci-only-access-token",
                "WHATSAPP_PHONE_NUMBER_ID": "ci-only-phone-number-id",
                "DATABASE_URL": "postgres://ci:ci@127.0.0.1:5432/ci",
            }
        )
        self.assertNotEqual(result.returncode, 0)
        combined = result.stdout + result.stderr
        self.assertIn("WHATSAPP_VERIFY_TOKEN", combined)
        self.assertIn("WEBHOOK_TOKEN", combined)


@override_settings(
    WHATSAPP_APP_SECRET=APP_SECRET,
    WHATSAPP_ACCESS_TOKEN=ACCESS_TOKEN,
    WHATSAPP_PHONE_NUMBER_ID=PHONE_NUMBER_ID,
    WHATSAPP_GRAPH_VERSION="v27.0",
)
class WhatsAppWebhookSendTests(TransactionTestCase):
    def setUp(self):
        empty_queue()
        call_command("seed_demo", verbosity=0)

    def post_text(self, external_id: str, text: str, phone: str = PHONE):
        raw = json.dumps(whatsapp_payload(external_id, text, phone)).encode("utf-8")
        response = self.client.post(
            "/webhooks/whatsapp",
            data=raw,
            content_type="application/json",
            HTTP_HOST="localhost",
            HTTP_X_HUB_SIGNATURE_256=sign_body(raw),
        )
        work_the_queue()
        return response

    def test_reply_is_sent_only_to_the_sender_on_that_farm(self):
        other = Farm.objects.create(name="Outra Fazenda")
        FarmUser.objects.create(farm=other, name="Outro", phone="5595991000002")
        Lot.objects.create(
            farm=other,
            name="Lote 1",
            code=1,
            head_count=10,
            entry_date="2026-09-01",
            entry_avg_weight_kg="300.00",
        )
        with patch(
            "messaging.adapters.whatsapp.urlopen_https",
            return_value=graph_success(),
        ) as mocked:
            response = self.post_text("wamid.farm.b", "bom dia", phone="5595991000002")

        self.assertEqual(response.status_code, 200)
        mocked.assert_called_once()
        payload = json.loads(mocked.call_args.args[0].data.decode("utf-8"))
        self.assertEqual(payload["to"], "5595991000002")
        self.assertNotEqual(payload["to"], PHONE)

    def test_failed_send_keeps_the_confirmed_record(self):
        with patch(
            "messaging.adapters.whatsapp.urlopen_https",
            return_value=graph_success(),
        ):
            first = self.post_text(
                "wamid.save.1",
                "Vacinei o lote 1 ontem contra clostridiose, reforço daqui a 30 dias",
            )
        self.assertEqual(first.status_code, 200)

        with patch(
            "messaging.adapters.whatsapp.urlopen_https",
            side_effect=graph_http_error(500),
        ):
            second = self.post_text("wamid.save.2", "sim")

        self.assertEqual(second.status_code, 200)
        self.assertEqual(Vaccination.objects.count(), 1)
        self.assertEqual(
            InboundMessage.objects.get(external_id="wamid.save.2").reply_text,
            "Salvei a vacina.",
        )

    def test_simulator_does_not_call_the_cloud_api(self):
        with patch("messaging.adapters.whatsapp.urlopen_https") as mocked:
            response = self.client.post(
                "/simulator/send",
                data=json.dumps(
                    {
                        "phone": PHONE,
                        "text": "bom dia",
                        "external_id": "sim-no-meta",
                    }
                ),
                content_type="application/json",
                HTTP_HOST="localhost",
            )
        self.assertEqual(response.status_code, 200)
        mocked.assert_not_called()
