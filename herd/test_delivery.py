import json
from concurrent.futures import ThreadPoolExecutor
from datetime import date
from threading import Barrier
from unittest.mock import patch

from django.core.management import call_command
from django.db import IntegrityError, connection
from django.test import TestCase, TransactionTestCase, override_settings, skipUnlessDBFeature

from assistant.service import handle_inbound
from extraction.factory import get_extractor
from herd.models import Expense, Vaccination, Weighing
from messaging.adapters import InternalAdapter
from messaging.models import Conversation, InboundMessage
from tests.unit.test_whatsapp_webhook import APP_SECRET, sign_body

TODAY = date(2027, 1, 2)
PHONE = "5595991000001"
DIESEL = "Gastei 300 reais de diesel hoje, já paguei"
SALT = "Gastei 50 reais de sal hoje, já paguei"
BREAK_EXTRACTION = "assistant.external.get_extractor"


def send(external_id, text):
    payload = {"external_id": external_id, "from_phone": PHONE, "text": text}
    return handle_inbound(InternalAdapter.parse(payload), today=TODAY)


class DeliveryTests(TestCase):
    def setUp(self):
        call_command("seed_demo", verbosity=0)

    def break_down(self, external_id, text, target=BREAK_EXTRACTION):
        with patch(target, side_effect=RuntimeError("down")), self.assertRaises(RuntimeError):
            send(external_id, text)

    def test_message_that_failed_is_processed_when_it_is_delivered_again(self):
        self.break_down("m1", DIESEL)
        self.assertEqual(InboundMessage.objects.get().status, InboundMessage.Status.FAILED)
        self.assertIn("diesel, R$ 300", send("m1", DIESEL))
        self.assertEqual(send("m2", "sim"), "Salvei a despesa.")
        self.assertEqual(Expense.objects.get().source_message.external_id, "m1")

    def test_failure_while_saving_leaves_nothing_half_done(self):
        send("m1", DIESEL)
        self.break_down("m2", "sim", "assistant.service._reset")
        self.assertEqual(Expense.objects.count(), 0)
        self.assertEqual(Conversation.objects.get().state, Conversation.State.CONFIRMING)
        self.assertEqual(send("m2", "sim"), "Salvei a despesa.")
        self.assertEqual(send("m2", "sim"), "Salvei a despesa.")
        self.assertEqual(Expense.objects.count(), 1)

    def test_late_yes_does_not_confirm_a_newer_record(self):
        send("m1", DIESEL)
        self.break_down("m2", "sim", "assistant.service._reset")
        send("m3", "não")
        send("m4", "foi 500 reais de sal")
        reply = "Não consegui ler uma mensagem sua. Pode mandar de novo?"
        self.assertEqual(send("m2", "sim"), reply)
        self.assertEqual(send("m2", "sim"), reply)
        self.assertEqual(Expense.objects.count(), 0)

    def test_message_that_changes_during_the_ai_call_is_decided_again(self):
        extractor = get_extractor()

        class Interrupted:
            def extract(self, text, today, lots):
                if text == DIESEL:
                    send("m2", SALT)
                return extractor.extract(text, today, lots)

        with patch(BREAK_EXTRACTION, return_value=Interrupted()):
            reply = send("m1", DIESEL)
        self.assertEqual(reply, "Responda sim para salvar ou não para corrigir.")
        send("m3", "sim")
        self.assertEqual(Expense.objects.get().amount, 50)

    def test_saved_is_only_said_when_the_record_exists(self):
        send("m1", DIESEL)
        with (
            patch.object(Expense, "save", side_effect=IntegrityError("other")),
            self.assertRaises(IntegrityError),
        ):
            send("m2", "sim")
        self.assertEqual(send("m2", "sim"), "Salvei a despesa.")
        self.assertEqual(Expense.objects.count(), 1)

    def test_record_after_a_cancelled_one_points_to_its_own_message(self):
        send("m1", "Comprei diesel hoje, já paguei")
        self.assertEqual(send("m2", "não"), "Não salvei nada.")
        send("m3", SALT)
        send("m4", "sim")
        self.assertEqual(Expense.objects.get().source_message.external_id, "m3")

    def test_value_that_does_not_fit_is_asked_again_before_the_confirmation(self):
        huge = "9" * 14
        cases = (
            (Expense, "Gastei 300 reais hoje, já paguei", "x" * 100, "Qual foi a despesa?", "sal"),
            (
                Expense,
                f"Gastei {huge} reais de sal hoje, já paguei",
                "",
                "Qual foi o valor?",
                "300",
            ),
            (
                Weighing,
                f"Pesei o lote 1 hoje, média de {huge} quilos, 30 cabeças",
                "",
                "Qual foi o peso médio?",
                "412",
            ),
            (
                Weighing,
                "Pesei o lote 1 hoje, média de 412 quilos",
                huge + "999999",
                "Quantas cabeças você pesou?",
                "30",
            ),
            (
                Vaccination,
                "Vacinei o lote 1 hoje, reforço daqui a 30 dias",
                "x" * 200,
                "Qual foi a vacina?",
                "raiva",
            ),
        )
        for index, (model, opening, answer, question, good) in enumerate(cases):
            with self.subTest(question=question):
                Conversation.objects.all().delete()
                reply = send(f"a{index}", opening)
                if answer:
                    reply = send(f"b{index}", answer)
                self.assertEqual(reply, f"Não entendi. {question}")
                self.assertTrue(send(f"c{index}", good).startswith("Entendi:"))
                before = model.objects.count()
                self.assertTrue(send(f"d{index}", "sim").startswith("Salvei"))
                self.assertEqual(model.objects.count(), before + 1)


@override_settings(WHATSAPP_APP_SECRET=APP_SECRET, MESSAGE_QUEUE=False)
class WhatsAppBatchTests(TestCase):
    def setUp(self):
        call_command("seed_demo", verbosity=0)

    def post(self):
        messages = [
            {"id": "w1", "from": PHONE, "type": "text", "text": {"body": "quebra"}},
            {"id": "w2", "from": PHONE, "type": "text", "text": {"body": DIESEL}},
        ]
        body = json.dumps({"entry": [{"changes": [{"value": {"messages": messages}}]}]}).encode()
        return self.client.post(
            "/webhooks/whatsapp",
            data=body,
            content_type="application/json",
            headers={"X-Hub-Signature-256": sign_body(body)},
        )

    def test_one_failure_does_not_lose_the_other_messages_and_asks_for_redelivery(self):
        from assistant import service

        real = service._advance

        def flaky(conversation, user, inbound, text, today, calls):
            if text == "quebra":
                raise RuntimeError("down")
            return real(conversation, user, inbound, text, today, calls)

        with patch("assistant.service._advance", side_effect=flaky):
            response = self.post()
        self.assertEqual(response.status_code, 500)
        self.assertIn("diesel", InboundMessage.objects.get(external_id="w2").reply_text)
        self.assertEqual(self.post().status_code, 200)


@skipUnlessDBFeature("has_select_for_update")
class SimultaneousDeliveryTests(TransactionTestCase):
    def setUp(self):
        call_command("seed_demo", verbosity=0)

    def together(self, *messages):
        barrier = Barrier(len(messages))

        def deliver(message):
            try:
                barrier.wait(timeout=10)
                return send(*message)
            finally:
                connection.close()

        with ThreadPoolExecutor(max_workers=len(messages)) as pool:
            return list(pool.map(deliver, messages))

    def test_two_confirmations_at_once_save_one_record(self):
        for turn in range(5):
            send(f"open-{turn}", DIESEL)
            replies = self.together((f"a-{turn}", "sim"), (f"b-{turn}", "sim"))
            self.assertEqual(Expense.objects.count(), turn + 1)
            self.assertEqual(replies.count("Salvei a despesa."), 1)

    def test_same_message_delivered_twice_at_once_gets_the_same_reply(self):
        for turn in range(5):
            Conversation.objects.all().delete()
            first, second = self.together((f"same-{turn}", DIESEL), (f"same-{turn}", DIESEL))
            self.assertEqual(first, second)
            self.assertTrue(first.startswith("Entendi:"))
