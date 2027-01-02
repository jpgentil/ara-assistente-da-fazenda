import ast
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from pathlib import Path
from unittest.mock import patch

from django.test import SimpleTestCase, TestCase

from assistant import service
from assistant.records import FIELD_KINDS, LOT_FIELD, RECORDS
from assistant.service import handle_inbound
from extraction.openai_provider import SYSTEM_PROMPT
from extraction.schema import Extraction
from herd.models import Expense, Farm, FarmUser, Lot
from herd.permissions import can_record
from messaging.adapters import InternalAdapter

TODAY = date(2027, 1, 2)
PHONE = "5595991000001"
OTHER_FARM_LOT = 9


@dataclass(frozen=True)
class Sample:
    answers: dict[str, str]
    understood: dict[str, object]
    saved: dict[str, object]
    corrected: tuple[str, object, object]


SAMPLES = {
    "weighing": Sample(
        answers={
            "lot_code": "lote 1",
            "weighed_on": "ontem",
            "avg_weight_kg": "412,5",
            "heads_weighed": "30",
        },
        understood={
            "lot_code": 1,
            "weighed_on": "2027-01-01",
            "avg_weight_kg": "412.5",
            "heads_weighed": 30,
        },
        saved={
            "weighed_on": date(2027, 1, 1),
            "avg_weight_kg": Decimal("412.5"),
            "heads_weighed": 30,
        },
        corrected=("avg_weight_kg", "400", Decimal("400")),
    ),
    "vaccination": Sample(
        answers={
            "lot_code": "1",
            "product": "raiva",
            "applied_on": "31/12",
            "next_dose_on": "10/02",
        },
        understood={
            "lot_code": 1,
            "product": "raiva",
            "applied_on": "2026-12-31",
            "next_dose_on": "2027-02-10",
        },
        saved={
            "product": "raiva",
            "applied_on": date(2026, 12, 31),
            "next_dose_on": date(2027, 2, 10),
        },
        corrected=("product", "aftosa", "aftosa"),
    ),
    "expense": Sample(
        answers={
            "category": "sal",
            "amount": "1.900,50",
            "spent_on": "hoje",
            "paid": "não",
            "due_on": "dia 10",
        },
        understood={
            "lot_code": 1,
            "category": "sal",
            "amount": "1900.50",
            "spent_on": "2027-01-02",
            "paid": False,
            "due_on": "2027-01-10",
        },
        saved={
            "category": "sal",
            "amount": Decimal("1900.50"),
            "spent_on": date(2027, 1, 2),
            "paid": False,
            "due_on": date(2027, 1, 10),
        },
        corrected=("amount", "500", Decimal("500")),
    ),
}


class RecordDeclarationTests(SimpleTestCase):
    def test_every_record_type_has_a_sample_for_each_required_field(self):
        self.assertEqual(set(SAMPLES), set(RECORDS))
        for intent, record in RECORDS.items():
            required = {item.name for item in record.fields if item.required({})}
            with self.subTest(intent=intent):
                self.assertEqual(set(SAMPLES[intent].answers), required)

    def test_every_record_type_can_be_recorded_by_the_owner(self):
        for intent in RECORDS:
            with self.subTest(intent=intent):
                self.assertTrue(can_record("owner", intent))

    def test_same_field_name_means_the_same_kind_in_every_record_type(self):
        for record in RECORDS.values():
            for item in record.fields:
                with self.subTest(intent=record.intent, field=item.name):
                    self.assertIs(item.kind, FIELD_KINDS[item.name])

    def test_ai_is_told_every_record_type_and_field(self):
        for name in (*RECORDS, *FIELD_KINDS):
            with self.subTest(name=name):
                self.assertIn(name, SYSTEM_PROMPT)

    def test_conversation_does_not_know_any_record_type(self):
        tree = ast.parse(Path(service.__file__).read_text(encoding="utf-8"))
        texts = {node.value for node in ast.walk(tree) if isinstance(node, ast.Constant)}
        names = {node.id for node in ast.walk(tree) if isinstance(node, ast.Name)}
        self.assertEqual(texts & set(RECORDS), set())
        self.assertEqual(names & {record.model.__name__ for record in RECORDS.values()}, set())


class RecordConversationTests(TestCase):
    def setUp(self):
        self.count = 0
        self.understood = {}
        farm = Farm.objects.create(name="Fazenda")
        FarmUser.objects.create(farm=farm, name="Dona", phone=PHONE, role=FarmUser.Role.OWNER)
        self.lot = self.create_lot(farm, 1)
        self.create_lot(farm, 2)
        self.create_lot(Farm.objects.create(name="Vizinha"), OTHER_FARM_LOT)
        extractor = patch("assistant.external.get_extractor", return_value=self)
        extractor.start()
        self.addCleanup(extractor.stop)

    def create_lot(self, farm, code):
        return Lot.objects.create(
            farm=farm,
            name=f"Lote {code}",
            code=code,
            head_count=20,
            entry_date=date(2025, 1, 1),
            entry_avg_weight_kg=Decimal("300"),
        )

    def extract(self, text, today, lots):
        return self.understood[text]

    def say(self, text, intent=None, fields=None, external_id=None):
        if intent:
            self.understood[text] = Extraction(intent, "high", dict(fields))
        self.count += 1
        payload = {
            "external_id": external_id or f"record-{self.count}",
            "from_phone": PHONE,
            "text": text,
        }
        return handle_inbound(InternalAdapter.parse(payload), today=TODAY)

    def each_record(self):
        for intent, record in RECORDS.items():
            with self.subTest(intent=intent):
                yield record, SAMPLES[intent]
                record.model.objects.all().delete()

    def assert_saved(self, record, expected):
        saved = record.model.objects.get()
        self.assertEqual({name: getattr(saved, name) for name in expected}, expected)
        self.assertEqual(saved.lot, self.lot)

    def test_complete_message_is_saved_once_only_after_yes(self):
        for record, sample in self.each_record():
            reply = self.say("tudo", record.intent, sample.understood)
            self.assertTrue(reply.startswith("Entendi:"), reply)
            self.assertIn("Lote 1", reply)
            self.assertEqual(record.model.objects.count(), 0)
            for _ in range(2):
                reply = self.say("sim", external_id=f"yes-{record.intent}")
                self.assertEqual(reply, record.saved_reply)
            self.assert_saved(record, sample.saved)

    def test_each_missing_field_is_asked_and_its_answer_is_saved(self):
        for record, sample in self.each_record():
            for name, answer in sample.answers.items():
                with self.subTest(field=name):
                    known = {key: value for key, value in sample.understood.items() if key != name}
                    self.assertEqual(
                        self.say("quase tudo", record.intent, known), record.field(name).prompt
                    )
                    self.assertTrue(self.say(answer).startswith("Entendi:"))
                    self.say("sim")
                    self.assert_saved(record, sample.saved)
                    record.model.objects.all().delete()

    def test_no_asks_for_a_correction_and_saves_the_corrected_value(self):
        for record, sample in self.each_record():
            name, understood, saved = sample.corrected
            self.say("tudo", record.intent, sample.understood)
            self.assertEqual(self.say("não"), "Não salvei. O que devo corrigir?")
            self.assertEqual(record.model.objects.count(), 0)
            self.say("corrigindo", "unknown", {name: understood})
            self.assertEqual(self.say("sim"), record.saved_reply)
            self.assert_saved(record, {**sample.saved, name: saved})

    def test_lot_of_another_farm_is_refused(self):
        for record, sample in self.each_record():
            fields = {**sample.understood, LOT_FIELD: OTHER_FARM_LOT}
            reply = self.say("lote do vizinho", record.intent, fields)
            self.assertEqual(reply, "Não achei esse lote nesta fazenda. De qual lote?")
            self.assertTrue(self.say("lote 1").startswith("Entendi:"))
            self.say("sim")
            self.assert_saved(record, sample.saved)

    def test_long_expense_list_reads_only_the_lines_that_fit(self):
        Expense.objects.bulk_create(
            Expense(farm=self.lot.farm, category="sal", amount=2, spent_on=TODAY, paid=True)
            for _ in range(600)
        )
        with patch("assistant.expense_answers.expense_list", return_value="lista") as listed:
            self.say("liste as despesas")
        rows, count, total, _ = listed.call_args.args
        self.assertEqual((len(rows), count, total), (512, 600, Decimal("1200")))
