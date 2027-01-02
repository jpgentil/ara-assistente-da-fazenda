import json
import time
from datetime import timedelta
from threading import Barrier
from unittest import skipUnless
from unittest.mock import patch

from django.conf import settings
from django.core.management import call_command
from django.db import connection
from django.test import TransactionTestCase, override_settings
from django.utils import timezone
from procrastinate import RetryStrategy

from extraction.factory import get_extractor
from extraction.schema import ExtractionUnavailable
from herd.models import Expense, Farm, FarmUser
from messaging.models import InboundMessage
from messaging.tasks import (
    MAX_RETRIES,
    process_message,
    recover_stalled_jobs,
    report_waiting,
    send_reply,
)
from tests.queue import empty_queue, jobs_to_do, work_the_queue
from tests.unit.test_adapters import ACCESS_TOKEN, PHONE_NUMBER_ID, graph_http_error, graph_success
from tests.unit.test_whatsapp_webhook import APP_SECRET, PHONE, sign_body, whatsapp_payload

DIESEL = "Gastei 300 reais de diesel hoje, já paguei"
ASK_TO_REPEAT = "Não consegui ler uma mensagem sua. Pode mandar de novo?"
AT_ONCE = RetryStrategy(max_attempts=MAX_RETRIES)


class WatchedExtractor:
    def __init__(self, before):
        self.before = before
        self.extractor = get_extractor()

    def extract(self, text, today, lots):
        self.before(text)
        return self.extractor.extract(text, today, lots)


@skipUnless(settings.MESSAGE_QUEUE, "the queue needs PostgreSQL")
@override_settings(
    WHATSAPP_APP_SECRET=APP_SECRET,
    WHATSAPP_ACCESS_TOKEN=ACCESS_TOKEN,
    WHATSAPP_PHONE_NUMBER_ID=PHONE_NUMBER_ID,
)
class MessageQueueTests(TransactionTestCase):
    def setUp(self):
        empty_queue()
        call_command("seed_demo", verbosity=0)
        sender = patch(
            "messaging.adapters.whatsapp.urlopen_https", side_effect=lambda *a, **k: graph_success()
        )
        self.graph = sender.start()
        self.addCleanup(sender.stop)
        for task in (process_message, send_reply):
            retry = patch.object(task, "retry_strategy", AT_ONCE)
            retry.start()
            self.addCleanup(retry.stop)

    def post(self, external_id, text, phone=PHONE):
        raw = json.dumps(whatsapp_payload(external_id, text, phone)).encode("utf-8")
        return self.client.post(
            "/webhooks/whatsapp",
            data=raw,
            content_type="application/json",
            headers={"X-Hub-Signature-256": sign_body(raw)},
        )

    def extracting(self, before):
        return patch("assistant.external.get_extractor", return_value=WatchedExtractor(before))

    def sent(self):
        bodies = [json.loads(call.args[0].data) for call in self.graph.call_args_list]
        return [body["text"]["body"] for body in bodies]

    def reply(self, external_id):
        return InboundMessage.objects.get(external_id=external_id).reply_text

    def test_webhook_only_stores_the_message_and_its_job(self):
        with patch("assistant.external.get_extractor") as extractor:
            self.assertEqual(self.post("q1", DIESEL).status_code, 200)
            self.assertEqual(self.post("q1", DIESEL).status_code, 200)
        extractor.assert_not_called()
        self.assertEqual(self.reply("q1"), "")
        self.assertEqual(jobs_to_do(), 1)

    def test_message_is_not_stored_when_its_job_cannot_be(self):
        with patch("messaging.tasks.enqueue", side_effect=RuntimeError("down")):
            self.assertEqual(self.post("q1", DIESEL).status_code, 500)
        self.assertEqual(InboundMessage.objects.count(), 0)
        self.assertEqual(self.post("q1", DIESEL).status_code, 200)
        work_the_queue()
        self.assertEqual(len(self.sent()), 1)

    def test_messages_from_one_person_keep_their_order_with_a_slow_ai(self):
        self.post("q1", DIESEL)
        self.post("q2", "sim")
        self.post("q3", "Gastei 50 reais de sal hoje, já paguei")
        with self.extracting(lambda text: time.sleep(0.3)):
            work_the_queue(concurrency=4)
        self.assertEqual(Expense.objects.get().amount, 300)
        self.assertEqual(self.sent(), [self.reply(item) for item in ("q1", "q2", "q3")])

    def test_ai_calls_in_progress_hold_no_connection(self):
        people = settings.DATABASES["default"]["OPTIONS"]["pool"]["max_size"] * 3
        everyone_waiting = Barrier(people)
        for number in range(people):
            farm = Farm.objects.create(name=f"Fazenda {number}")
            phone = f"55959920000{number:02}"
            FarmUser.objects.create(farm=farm, name="Dono", phone=phone)
            self.post(f"q{number}", DIESEL, phone)
        held = []

        def wait_for_everyone(text):
            held.append(connection.connection)
            everyone_waiting.wait(timeout=20)

        with self.extracting(wait_for_everyone):
            work_the_queue(concurrency=people)
        self.assertEqual(held, [None] * people)
        self.assertEqual(len(self.sent()), people)
        self.assertNotIn(ASK_TO_REPEAT, self.sent())

    def test_ai_that_comes_back_answers_the_message(self):
        failures = [ExtractionUnavailable("down"), ExtractionUnavailable("down")]

        def fail_twice(text):
            if failures:
                raise failures.pop()

        self.post("q1", DIESEL)
        self.post("q2", "sim")
        with self.extracting(fail_twice):
            work_the_queue(concurrency=2)
        self.assertEqual(self.reply("q2"), "Salvei a despesa.")
        self.assertEqual(Expense.objects.count(), 1)

    def test_ai_that_stays_down_asks_to_repeat_and_frees_the_person(self):
        def fail(text):
            raise ExtractionUnavailable("down")

        self.post("q1", DIESEL)
        self.post("q2", "Qual o total das despesas?")
        with self.extracting(fail), self.assertLogs("procrastinate", "ERROR"):
            work_the_queue()
        self.assertEqual(self.sent(), [ASK_TO_REPEAT, self.reply("q2")])
        self.assertIn("despesa", self.reply("q2"))

    def test_reply_that_was_not_sent_is_sent_again_without_saving_twice(self):
        self.post("q1", DIESEL)
        work_the_queue()
        self.graph.side_effect = [graph_http_error(503), graph_http_error(503), graph_success()]
        self.post("q2", "sim")
        work_the_queue()
        self.assertEqual(self.graph.call_count, 4)
        self.assertEqual(Expense.objects.count(), 1)

    def stop_worker_in_the_middle(self, attempts=0):
        with connection.cursor() as cursor:
            cursor.execute(
                "INSERT INTO procrastinate_workers (last_heartbeat)"
                " VALUES (now() - interval '5 minutes') RETURNING id"
            )
            cursor.execute(
                "UPDATE procrastinate_jobs SET status = 'doing', worker_id = %s, attempts = %s",
                [cursor.fetchone()[0], attempts],
            )

    def test_message_of_a_dead_worker_is_recovered_in_order(self):
        self.post("q1", DIESEL)
        self.stop_worker_in_the_middle()
        self.post("q2", "sim")
        recover_stalled_jobs.defer(timestamp=0)
        with self.assertLogs("messaging.tasks", "WARNING"):
            work_the_queue()
        self.assertEqual(self.reply("q2"), "Salvei a despesa.")
        self.assertEqual(Expense.objects.count(), 1)

    def test_message_that_keeps_killing_workers_is_given_up(self):
        self.post("q1", DIESEL)
        self.stop_worker_in_the_middle(attempts=MAX_RETRIES)
        recover_stalled_jobs.defer(timestamp=0)
        with self.assertLogs("messaging.tasks", "WARNING"):
            work_the_queue()
        self.assertEqual(self.sent(), [ASK_TO_REPEAT])

    def test_waiting_time_of_the_oldest_message_is_reported(self):
        self.post("q1", DIESEL)
        received = timezone.now() - timedelta(seconds=90)
        InboundMessage.objects.update(created_at=received)
        self.post("q2", DIESEL, "5595991000002")
        with self.assertLogs("messaging.tasks", "INFO") as captured:
            report_waiting(timestamp=0)
        self.assertRegex(captured.output[0], "queue=messages jobs=2 oldest_seconds=9[0-9]$")
        self.assertRegex(captured.output[1], "queue=replies jobs=0 oldest_seconds=0$")
