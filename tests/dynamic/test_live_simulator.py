import hashlib
import hmac
import json

from django.core.management import call_command
from django.test import LiveServerTestCase, override_settings

from herd.models import Expense, Vaccination
from messaging.models import InboundMessage
from tests.dynamic.http import (
    BrowserSession,
    request_json,
    request_text,
    request_text_with_content_type,
)
from tests.queue import empty_queue, work_the_queue

APP_SECRET = "test-app-secret"

PHONE = "5595991000001"


class LiveSimulatorTests(LiveServerTestCase):
    def setUp(self):
        call_command("seed_demo", verbosity=0)
        self.browser = BrowserSession(self.live_server_url)

    def test_simulator_page_is_in_portuguese(self):
        status, html = self.browser.get("/")
        self.assertEqual(status, 200)
        self.assertIn("Assistente da fazenda", html)
        self.assertIn("Enviar texto", html)
        self.assertIn("Enviar como áudio", html)
        self.assertIn(PHONE, html)

    def test_simulator_conversation_saves_vaccine_after_confirmation(self):
        self.browser.get("/")
        status, body = self.browser.post_json(
            "/simulator/send",
            {
                "phone": PHONE,
                "text": "Vacinei o lote 1 ontem contra clostridiose, reforço daqui a 30 dias",
                "external_id": "sim-v1",
            },
        )
        self.assertEqual(status, 200)
        self.assertIn("Confirma?", body["reply"])
        self.assertEqual(Vaccination.objects.count(), 0)

        status, body = self.browser.post_json(
            "/simulator/send",
            {"phone": PHONE, "text": "sim", "external_id": "sim-v2"},
        )
        self.assertEqual(status, 200)
        self.assertEqual(body["reply"], "Salvei a vacina.")
        self.assertEqual(Vaccination.objects.count(), 1)

    def test_simulator_saves_general_expense_after_confirmation(self):
        self.browser.get("/")
        status, body = self.browser.post_json(
            "/simulator/send",
            {
                "phone": PHONE,
                "text": "Gastei 350 reais de diesel hoje, já paguei",
                "external_id": "sim-e1",
            },
        )
        self.assertEqual(status, 200)
        self.assertIn("despesa geral da fazenda", body["reply"])
        self.assertIn("diesel", body["reply"])
        self.assertIn("Confirma?", body["reply"])
        self.assertNotIn("Lote 1", body["reply"])
        self.assertEqual(Expense.objects.count(), 0)

        status, body = self.browser.post_json(
            "/simulator/send",
            {"phone": PHONE, "text": "sim", "external_id": "sim-e2"},
        )
        self.assertEqual(status, 200)
        self.assertEqual(body["reply"], "Salvei a despesa.")
        expense = Expense.objects.get()
        self.assertIsNone(expense.lot)
        self.assertEqual(expense.category, "diesel")
        self.assertEqual(str(expense.amount), "350.00")

    def test_simulator_audio_button_uses_fake_transcription(self):
        self.browser.get("/")
        status, body = self.browser.post_json(
            "/simulator/send",
            {
                "phone": PHONE,
                "text": "Vacinei o lote 1 ontem contra clostridiose, reforço daqui a 30 dias",
                "as_audio": True,
                "external_id": "sim-a1",
            },
        )
        self.assertEqual(status, 200)
        self.assertIn("clostridiose", body["reply"])
        self.assertEqual(Vaccination.objects.count(), 0)

    def test_simulator_rejects_post_without_csrf(self):
        status, _ = request_json(
            self.live_server_url + "/simulator/send",
            {"phone": PHONE, "text": "bom dia"},
        )
        self.assertEqual(status, 403)

    def test_admin_login_page_loads(self):
        status, html = request_text(self.live_server_url + "/admin/login/")
        self.assertEqual(status, 200)
        self.assertIn("Administração do Django", html)


class LiveWhatsAppWebhookTests(LiveServerTestCase):
    def setUp(self):
        empty_queue()
        call_command("seed_demo", verbosity=0)

    @override_settings(
        WHATSAPP_VERIFY_TOKEN="verify-me",
        WHATSAPP_APP_SECRET=APP_SECRET,
    )
    def test_whatsapp_verification_and_text_message(self):
        status, html, content_type = request_text_with_content_type(
            self.live_server_url
            + "/webhooks/whatsapp?hub.mode=subscribe&hub.verify_token=verify-me&hub.challenge=12345"
        )
        self.assertEqual(status, 200)
        self.assertEqual(html, "12345")
        self.assertTrue(content_type.startswith("text/plain"))
        self.assertNotIn("html", content_type.lower())

        payload = {
            "entry": [
                {
                    "changes": [
                        {
                            "value": {
                                "messages": [
                                    {
                                        "id": "wamid.live.1",
                                        "from": PHONE,
                                        "type": "text",
                                        "text": {
                                            "body": (
                                                "Vacinei o lote 1 ontem contra clostridiose, "
                                                "reforço daqui a 30 dias"
                                            )
                                        },
                                    }
                                ]
                            }
                        }
                    ]
                }
            ]
        }
        raw = json.dumps(payload).encode("utf-8")
        signature = hmac.new(APP_SECRET.encode("utf-8"), raw, hashlib.sha256).hexdigest()
        status, body = request_json(
            self.live_server_url + "/webhooks/whatsapp",
            payload,
            headers={"X-Hub-Signature-256": f"sha256={signature}"},
        )
        self.assertEqual(status, 200)
        self.assertTrue(body["ok"])
        work_the_queue()
        reply = InboundMessage.objects.get(external_id="wamid.live.1").reply_text
        self.assertIn("clostridiose", reply)
        self.assertEqual(Vaccination.objects.count(), 0)
