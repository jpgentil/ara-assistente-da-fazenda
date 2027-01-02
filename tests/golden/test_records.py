import json
from datetime import date
from pathlib import Path

from django.core.management import call_command
from django.test import TestCase

from assistant.service import handle_inbound
from herd.models import Expense, Vaccination, Weighing
from messaging.adapters import InternalAdapter
from messaging.models import Conversation

TABLE = json.loads(Path(__file__).with_name("records.json").read_text(encoding="utf-8"))
TODAY = date.fromisoformat(TABLE["today"])
PHONE = "5595991000001"


class FarmerRecordTests(TestCase):
    def setUp(self):
        call_command("seed_demo", verbosity=0)
        self.count = 0

    def talk(self, messages):
        Conversation.objects.all().delete()
        for text in messages:
            self.count += 1
            payload = {"external_id": f"record-{self.count}", "from_phone": PHONE, "text": text}
            reply = handle_inbound(InternalAdapter.parse(payload), today=TODAY)
        return reply

    def saved(self):
        return sum(model.objects.count() for model in (Weighing, Vaccination, Expense))

    def test_confirmation_repeats_what_the_farmer_said(self):
        for item in TABLE["confirmed"]:
            with self.subTest(messages=item["messages"]):
                reply = self.talk(item["messages"])
                self.assertTrue(reply.startswith("Entendi:"), reply)
                for expected in item["contains"]:
                    self.assertIn(expected, reply)
        self.assertEqual(self.saved(), 0)

    def test_unclear_answer_is_asked_again(self):
        for item in TABLE["asked_again"]:
            with self.subTest(messages=item["messages"]):
                self.assertTrue(self.talk(item["messages"]).endswith(item["reply"]))

    def test_past_date_is_the_one_saved(self):
        self.talk(["Gastei 300 reais de diesel em 31/12, já paguei", "sim"])
        self.assertEqual(Expense.objects.get().spent_on, date(2026, 12, 31))
