from datetime import timedelta

from django.core.management import call_command
from django.test import LiveServerTestCase, override_settings

from assistant.clock import today
from extraction.dates import next_day_of_month
from herd.models import (
    Expense,
    Farm,
    Handling,
    Pasture,
    PastureWork,
    Planting,
    Plot,
    Vaccination,
    Weighing,
)
from messaging.models import InboundMessage
from tests.dynamic.http import request_json

PHONE = "5595991000001"


class LiveWebhookTests(LiveServerTestCase):
    def setUp(self):
        call_command("seed_demo", verbosity=0)
        self.webhook = self.live_server_url + "/webhooks/messages"
        self.today = today()

    def post_message(self, external_id, text="", audio=None, phone=PHONE):
        payload = {"external_id": external_id, "from_phone": phone, "text": text}
        if audio is not None:
            payload["audio"] = audio
            payload["text"] = ""
        return request_json(self.webhook, payload)

    def test_vaccine_example_is_saved_only_after_yes(self):
        status, body = self.post_message(
            "live-v1",
            "Vacinei o lote 1 ontem contra clostridiose, reforço daqui a 30 dias",
        )
        self.assertEqual(status, 200)
        applied = self.today - timedelta(days=1)
        next_dose = applied + timedelta(days=30)
        self.assertIn("clostridiose", body["reply"])
        self.assertIn(applied.strftime("%d/%m/%Y"), body["reply"])
        self.assertIn(next_dose.strftime("%d/%m/%Y"), body["reply"])
        self.assertEqual(Vaccination.objects.count(), 0)

        status, body = self.post_message("live-v2", "sim")
        self.assertEqual(status, 200)
        self.assertEqual(body["reply"], "Salvei a vacina.")
        vaccine = Vaccination.objects.get()
        self.assertEqual(vaccine.product, "clostridiose")
        self.assertEqual(vaccine.applied_on, applied)
        self.assertEqual(vaccine.next_dose_on, next_dose)

    def test_weighing_example_asks_for_heads_before_saving(self):
        status, body = self.post_message(
            "live-w1",
            "Pesei o lote 1 hoje, deu média de 412 quilos",
        )
        self.assertEqual(status, 200)
        self.assertIn("Quantas cabeças", body["reply"])
        self.assertEqual(Weighing.objects.count(), 0)

        status, body = self.post_message("live-w2", "50")
        self.assertIn("412 kg", body["reply"])
        self.assertEqual(Weighing.objects.count(), 0)

        status, body = self.post_message("live-w3", "sim")
        self.assertEqual(body["reply"], "Salvei a pesagem.")
        weighing = Weighing.objects.get()
        self.assertEqual(weighing.heads_weighed, 50)
        self.assertEqual(str(weighing.avg_weight_kg), "412.00")

    def test_planting_asks_area_then_saves_after_yes(self):
        plot, _ = Plot.objects.get_or_create(
            farm=Farm.objects.get(name="Fazenda Demo"), name="Talhão 1"
        )
        status, body = self.post_message("live-c1", "Plantei soja no talhão 1 hoje")
        self.assertEqual(status, 200)
        self.assertEqual(body["reply"], "Qual foi a área em hectares?")
        self.assertEqual(Planting.objects.count(), 0)

        status, body = self.post_message("live-c2", "20")
        self.assertEqual(status, 200)
        self.assertIn("soja", body["reply"])
        self.assertIn("20 ha", body["reply"])
        self.assertEqual(Planting.objects.count(), 0)

        status, body = self.post_message("live-c3", "sim")
        self.assertEqual(status, 200)
        self.assertEqual(body["reply"], "Salvei o plantio.")
        planting = Planting.objects.get()
        self.assertEqual(planting.plot, plot)
        self.assertEqual(planting.crop, "soja")
        self.assertEqual(str(planting.area_ha), "20.00")

    def test_pasture_mowing_is_saved_only_after_yes(self):
        pasture, _ = Pasture.objects.get_or_create(
            farm=Farm.objects.get(name="Fazenda Demo"), name="Piquete 1"
        )
        status, body = self.post_message("live-p1", "Rocei o piquete 1 hoje")
        self.assertEqual(status, 200)
        self.assertIn("roçagem", body["reply"])
        self.assertIn("sim ou não", body["reply"])
        self.assertEqual(PastureWork.objects.count(), 0)

        status, body = self.post_message("live-p2", "sim")
        self.assertEqual(status, 200)
        self.assertEqual(body["reply"], "Salvei o manejo de pasto.")
        work = PastureWork.objects.get()
        self.assertEqual(work.pasture, pasture)
        self.assertEqual(work.kind, "roçagem")
        self.assertEqual(work.worked_on, self.today)

    def test_handling_example_asks_kind_then_saves_after_yes(self):
        status, body = self.post_message("live-h1", "Fiz o manejo do lote 1 hoje")
        self.assertEqual(status, 200)
        self.assertEqual(body["reply"], "Qual foi o manejo?")
        self.assertEqual(Handling.objects.count(), 0)

        status, body = self.post_message("live-h2", "vermifugação")
        self.assertEqual(status, 200)
        self.assertIn("vermifugação", body["reply"])
        self.assertIn("sim ou não", body["reply"])
        self.assertEqual(Handling.objects.count(), 0)

        status, body = self.post_message("live-h3", "sim")
        self.assertEqual(status, 200)
        self.assertEqual(body["reply"], "Salvei o manejo.")
        handling = Handling.objects.get()
        self.assertEqual(handling.kind, "vermifugação")
        self.assertEqual(handling.done_on, self.today)
        self.assertEqual(handling.lot.code, 1)

    def test_expense_example_asks_missing_fields(self):
        status, body = self.post_message(
            "live-e1",
            "Comprei 20 sacos de sal, 1.900 reais, vence dia 10",
        )
        self.assertEqual(status, 200)
        self.assertIn("data da compra", body["reply"])
        self.assertNotIn("Lote 1", body["reply"])
        self.assertEqual(Expense.objects.count(), 0)

        _, body = self.post_message("live-e2", "hoje")
        self.assertIn("já foi paga", body["reply"])
        _, body = self.post_message("live-e3", "não")
        due = next_day_of_month(10, self.today)
        self.assertIn("despesa geral da fazenda", body["reply"])
        self.assertIn("R$ 1.900", body["reply"])
        self.assertIn(due.strftime("%d/%m/%Y"), body["reply"])
        self.assertEqual(Expense.objects.count(), 0)

        _, body = self.post_message("live-e4", "sim")
        self.assertEqual(body["reply"], "Salvei a despesa.")
        expense = Expense.objects.get()
        self.assertIsNone(expense.lot)
        self.assertEqual(expense.category, "sal")
        self.assertEqual(expense.due_on, due)
        self.assertFalse(expense.paid)

    def test_expense_with_lot_is_saved_on_that_lot(self):
        status, body = self.post_message(
            "live-el1",
            "Comprei ração para o lote 1 hoje, 800 reais, já paguei",
        )
        self.assertEqual(status, 200)
        self.assertIn("despesa do Lote 1", body["reply"])
        self.assertEqual(Expense.objects.count(), 0)

        _, body = self.post_message("live-el2", "sim")
        self.assertEqual(body["reply"], "Salvei a despesa.")
        expense = Expense.objects.get()
        self.assertEqual(expense.lot.code, 1)
        self.assertEqual(expense.category, "ração")

    def test_no_asks_for_correction_and_duplicate_id_does_not_save_twice(self):
        first_status, first = self.post_message(
            "live-dup1",
            "Vacinei o lote 1 ontem contra clostridiose, reforço daqui a 30 dias",
        )
        second_status, second = self.post_message(
            "live-dup1",
            "Vacinei o lote 1 ontem contra clostridiose, reforço daqui a 30 dias",
        )
        self.assertEqual(first_status, 200)
        self.assertEqual(second_status, 200)
        self.assertEqual(first["reply"], second["reply"])
        self.assertEqual(InboundMessage.objects.filter(external_id="live-dup1").count(), 1)

        _, body = self.post_message("live-dup2", "não")
        self.assertIn("Não salvei", body["reply"])
        self.assertEqual(Vaccination.objects.count(), 0)

        _, body = self.post_message(
            "live-dup3",
            "Vacinei o lote 1 ontem contra clostridiose, reforço daqui a 45 dias",
        )
        applied = self.today - timedelta(days=1)
        self.assertIn((applied + timedelta(days=45)).strftime("%d/%m/%Y"), body["reply"])

        self.post_message("live-dup4", "sim")
        _, again = self.post_message("live-dup4", "sim")
        self.assertEqual(again["reply"], "Salvei a vacina.")
        self.assertEqual(Vaccination.objects.count(), 1)

    def test_audio_message_is_transcribed_then_confirmed(self):
        status, body = self.post_message(
            "live-a1",
            audio={"id": "audio-vaccine", "mime_type": "audio/ogg"},
        )
        self.assertEqual(status, 200)
        self.assertIn("clostridiose", body["reply"])
        message = InboundMessage.objects.get(external_id="live-a1")
        self.assertIn("clostridiose", message.transcription)
        self.assertEqual(Vaccination.objects.count(), 0)

    def test_invalid_payload_and_unknown_phone(self):
        status, body = request_json(self.webhook, {"text": "oi"})
        self.assertEqual(status, 400)
        self.assertEqual(body["error"], "invalid payload")

        status, body = self.post_message(
            "live-unknown", "Pesei o lote 1 hoje", phone="5500000000000"
        )
        self.assertEqual(status, 200)
        self.assertIn("Não encontrei este telefone", body["reply"])
        self.assertEqual(Weighing.objects.count(), 0)

    @override_settings(WEBHOOK_TOKEN="secret-token")
    def test_webhook_token_is_required_when_configured(self):
        status, body = self.post_message("live-token-1", "bom dia")
        self.assertEqual(status, 401)
        self.assertEqual(body["error"], "unauthorized")

        status, body = request_json(
            self.webhook,
            {
                "external_id": "live-token-2",
                "from_phone": PHONE,
                "text": "bom dia",
            },
            headers={"X-Webhook-Token": "secret-token"},
        )
        self.assertEqual(status, 200)
        self.assertIn("Não entendi", body["reply"])
