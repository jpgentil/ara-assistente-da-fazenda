from datetime import date
from decimal import Decimal
from unittest.mock import patch

from django.contrib.auth.models import User
from django.core.exceptions import ValidationError
from django.core.management import call_command
from django.test import Client, TestCase

from assistant.service import handle_inbound
from herd.models import Expense, Farm, FarmUser, Lot, Vaccination, Weighing
from messaging.adapters import InternalAdapter, WhatsAppAdapter
from messaging.models import InboundMessage

PHONE = "5595991000001"
TODAY = date(2026, 12, 30)


def send(text, external_id, phone=PHONE, audio=None):
    payload = {"external_id": external_id, "from_phone": phone, "text": text}
    if audio:
        payload["audio"] = audio
        payload["text"] = ""
    return handle_inbound(InternalAdapter.parse(payload), today=TODAY)


class Phase1AssistantTests(TestCase):
    def setUp(self):
        call_command("seed_demo", verbosity=0)
        self.lot = Lot.objects.get(code=1)

    def test_weighing_example_asks_heads_then_saves_after_yes(self):
        reply = send("Pesei o lote 1 hoje, deu média de 412 quilos", "w-1")
        self.assertIn("Quantas cabeças", reply)
        self.assertEqual(Weighing.objects.count(), 0)

        reply = send("50", "w-2")
        self.assertIn("412 kg", reply)
        self.assertIn("Lote 1", reply)
        self.assertIn("30/12/2026", reply)
        self.assertIn("sim ou não", reply)
        self.assertEqual(Weighing.objects.count(), 0)

        reply = send("sim", "w-3")
        self.assertEqual(reply, "Salvei a pesagem.")
        weighing = Weighing.objects.get()
        self.assertEqual(weighing.lot, self.lot)
        self.assertEqual(weighing.farm, self.lot.farm)
        self.assertEqual(weighing.weighed_on, TODAY)
        self.assertEqual(weighing.avg_weight_kg, Decimal("412"))
        self.assertEqual(weighing.heads_weighed, 50)

    def test_ambiguous_heads_are_asked_again_and_not_saved(self):
        send("Pesei o lote 1 hoje, deu média de 412 quilos", "ah-1")
        for index, answer in enumerate(
            ("uns 30, 2 morreram", "30 e 2", "12,5", "uns 30", "mais ou menos 30"),
            start=2,
        ):
            reply = send(answer, f"ah-{index}")
            self.assertIn("Quantas cabeças", reply)
            self.assertNotIn("302", reply)
            self.assertNotIn("125", reply)
            self.assertEqual(Weighing.objects.count(), 0)
            send("sim", f"ah-sim-{index}")
            self.assertEqual(Weighing.objects.count(), 0)

        reply = send("1.200", "ah-ok")
        self.assertIn("1200 cabeças", reply)
        self.assertEqual(Weighing.objects.count(), 0)
        reply = send("sim", "ah-save")
        self.assertEqual(reply, "Salvei a pesagem.")
        self.assertEqual(Weighing.objects.get().heads_weighed, 1200)

    def test_ambiguous_amount_is_asked_again_and_not_saved(self):
        send("Comprei 20 sacos de sal, vence dia 10", "aa-1")
        reply = send("30 e 2", "aa-2")
        self.assertIn("valor", reply.lower())
        self.assertNotIn("3.000", reply)
        self.assertEqual(Expense.objects.count(), 0)
        send("hoje", "aa-3")
        send("não", "aa-4")
        send("sim", "aa-5")
        self.assertEqual(Expense.objects.count(), 0)

    def test_expense_example_asks_missing_fields_then_saves(self):
        reply = send("Comprei 20 sacos de sal, 1.900 reais, vence dia 10", "e-1")
        self.assertIn("data da compra", reply)
        self.assertNotIn("Lote 1", reply)
        self.assertNotIn("De qual lote", reply)
        self.assertEqual(Expense.objects.count(), 0)

        reply = send("hoje", "e-2")
        self.assertIn("já foi paga", reply)

        reply = send("não", "e-3")
        self.assertIn("despesa geral da fazenda", reply)
        self.assertIn("sal", reply)
        self.assertIn("R$ 1.900", reply)
        self.assertIn("10/01/2027", reply)
        self.assertIn("ainda não paga", reply)
        self.assertNotIn("Lote 1", reply)
        self.assertEqual(Expense.objects.count(), 0)

        reply = send("sim", "e-4")
        self.assertEqual(reply, "Salvei a despesa.")
        expense = Expense.objects.get()
        self.assertIsNone(expense.lot)
        self.assertEqual(expense.farm, self.lot.farm)
        self.assertEqual(expense.category, "sal")
        self.assertEqual(expense.amount, Decimal("1900"))
        self.assertEqual(expense.spent_on, TODAY)
        self.assertEqual(expense.due_on, date(2027, 1, 10))
        self.assertFalse(expense.paid)

    def test_expense_with_lot_is_associated_and_confirmed(self):
        reply = send(
            "Comprei ração para o lote 1 hoje, 800 reais, já paguei",
            "el-1",
        )
        self.assertIn("despesa do Lote 1", reply)
        self.assertIn("ração", reply)
        self.assertIn("R$ 800", reply)
        self.assertIn("já paga", reply)
        self.assertIn("sim ou não", reply)
        self.assertEqual(Expense.objects.count(), 0)

        reply = send("sim", "el-2")
        self.assertEqual(reply, "Salvei a despesa.")
        expense = Expense.objects.get()
        self.assertEqual(expense.lot, self.lot)
        self.assertEqual(expense.farm, self.lot.farm)
        self.assertEqual(expense.category, "ração")
        self.assertEqual(expense.amount, Decimal("800"))
        self.assertEqual(expense.spent_on, TODAY)
        self.assertTrue(expense.paid)

    def test_expense_with_unknown_lot_is_asked_and_not_saved(self):
        reply = send(
            "Comprei diesel para o lote 99 hoje, 200 reais, já paguei",
            "eu-1",
        )
        self.assertIn("Não achei esse lote nesta fazenda", reply)
        self.assertIn("De qual lote", reply)
        self.assertEqual(Expense.objects.count(), 0)
        message = InboundMessage.objects.get(external_id="eu-1")
        self.assertEqual(message.status, InboundMessage.Status.NEEDS_INFO)

        reply = send("lote 1", "eu-2")
        self.assertIn("despesa do Lote 1", reply)
        self.assertEqual(Expense.objects.count(), 0)

        reply = send("sim", "eu-3")
        self.assertEqual(reply, "Salvei a despesa.")
        expense = Expense.objects.get()
        self.assertEqual(expense.lot, self.lot)
        self.assertEqual(expense.farm, self.lot.farm)

    def test_expense_cannot_use_lot_from_another_farm(self):
        other = Farm.objects.create(name="Outra Fazenda")
        Lot.objects.create(
            farm=other,
            name="Lote 2",
            code=2,
            head_count=10,
            entry_date=date(2026, 9, 1),
            entry_avg_weight_kg=Decimal("300"),
        )
        reply = send(
            "Comprei sal para o lote 2 hoje, 150 reais, já paguei",
            "ef-1",
        )
        self.assertIn("Não achei esse lote nesta fazenda", reply)
        self.assertEqual(Expense.objects.count(), 0)

        send("lote 1", "ef-2")
        send("sim", "ef-3")
        expense = Expense.objects.get()
        self.assertEqual(expense.farm, self.lot.farm)
        self.assertEqual(expense.lot, self.lot)
        self.assertEqual(Expense.objects.filter(farm=other).count(), 0)

    def test_correction_without_lot_keeps_the_cited_lot(self):
        send("Comprei ração para o lote 1 hoje, 800 reais, já paguei", "ck-1")
        send("não", "ck-2")
        reply = send("foram 750 reais", "ck-3")
        self.assertIn("despesa do Lote 1", reply)
        self.assertIn("R$ 750", reply)
        self.assertEqual(Expense.objects.count(), 0)

        send("sim", "ck-4")
        expense = Expense.objects.get()
        self.assertEqual(expense.lot, self.lot)
        self.assertEqual(expense.amount, Decimal("750"))

    def test_correction_can_clear_lot_to_general_expense(self):
        send("Comprei ração para o lote 1 hoje, 800 reais, já paguei", "cg-1")
        send("não", "cg-2")
        reply = send("não é de lote, é despesa geral", "cg-3")
        self.assertIn("despesa geral da fazenda", reply)
        self.assertNotIn("Lote 1", reply)
        self.assertIn("R$ 800", reply)
        self.assertEqual(Expense.objects.count(), 0)

        send("sim", "cg-4")
        expense = Expense.objects.get()
        self.assertIsNone(expense.lot)
        self.assertEqual(expense.farm, self.lot.farm)
        self.assertEqual(expense.amount, Decimal("800"))
        self.assertEqual(expense.category, "ração")

    def test_correction_can_switch_to_another_cited_lot(self):
        lot_two = Lot.objects.create(
            farm=self.lot.farm,
            name="Lote 2",
            code=2,
            head_count=20,
            entry_date=date(2026, 9, 1),
            entry_avg_weight_kg=Decimal("300"),
        )
        send("Comprei ração para o lote 1 hoje, 800 reais, já paguei", "cs-1")
        send("não", "cs-2")
        reply = send("não é do lote 1, é do lote 2", "cs-3")
        self.assertIn("despesa do Lote 2", reply)
        self.assertNotIn("despesa geral da fazenda", reply)
        self.assertEqual(Expense.objects.count(), 0)

        send("sim", "cs-4")
        expense = Expense.objects.get()
        self.assertEqual(expense.lot, lot_two)
        self.assertEqual(expense.farm, self.lot.farm)
        self.assertEqual(expense.amount, Decimal("800"))

    def test_correction_with_unknown_lot_asks_again(self):
        send("Comprei ração para o lote 1 hoje, 800 reais, já paguei", "cu-1")
        send("não", "cu-2")
        reply = send("não é do lote 1, é do lote 99", "cu-3")
        self.assertIn("Não achei esse lote nesta fazenda", reply)
        self.assertIn("De qual lote", reply)
        self.assertEqual(Expense.objects.count(), 0)

    def test_correction_denying_current_lot_asks_lot_or_general(self):
        send("Comprei ração para o lote 1 hoje, 800 reais, já paguei", "cd-1")
        send("não", "cd-2")
        reply = send("não é do lote 1", "cd-3")
        self.assertEqual(reply, "De qual lote é, ou é despesa geral da fazenda?")
        self.assertNotIn("despesa do Lote 1", reply)
        self.assertEqual(Expense.objects.count(), 0)

        reply = send("despesa geral da fazenda", "cd-4")
        self.assertIn("despesa geral da fazenda", reply)
        self.assertNotIn("Lote 1", reply)
        self.assertEqual(Expense.objects.count(), 0)

        send("sim", "cd-5")
        expense = Expense.objects.get()
        self.assertIsNone(expense.lot)
        self.assertEqual(expense.amount, Decimal("800"))

    def test_correction_with_lot_from_another_farm_asks_again(self):
        other = Farm.objects.create(name="Outra Fazenda")
        Lot.objects.create(
            farm=other,
            name="Lote 2",
            code=2,
            head_count=10,
            entry_date=date(2026, 9, 1),
            entry_avg_weight_kg=Decimal("300"),
        )
        send("Comprei ração para o lote 1 hoje, 800 reais, já paguei", "cf-1")
        send("não", "cf-2")
        reply = send("não é do lote 1, é do lote 2", "cf-3")
        self.assertIn("Não achei esse lote nesta fazenda", reply)
        self.assertEqual(Expense.objects.count(), 0)
        self.assertEqual(Expense.objects.filter(farm=other).count(), 0)

    def test_vaccine_example_confirms_then_saves(self):
        reply = send(
            "Vacinei o lote 1 ontem contra clostridiose, reforço daqui a 30 dias",
            "v-1",
        )
        self.assertIn("clostridiose", reply)
        self.assertIn("29/12/2026", reply)
        self.assertIn("28/01/2027", reply)
        self.assertEqual(Vaccination.objects.count(), 0)

        reply = send("sim", "v-2")
        self.assertEqual(reply, "Salvei a vacina.")
        vaccine = Vaccination.objects.get()
        self.assertEqual(vaccine.product, "clostridiose")
        self.assertEqual(vaccine.applied_on, date(2026, 12, 29))
        self.assertEqual(vaccine.next_dose_on, date(2027, 1, 28))
        self.assertEqual(vaccine.farm, self.lot.farm)

    def test_no_asks_for_correction_and_does_not_save(self):
        send("Vacinei o lote 1 ontem contra clostridiose, reforço daqui a 30 dias", "c-1")
        reply = send("não", "c-2")
        self.assertIn("Não salvei", reply)
        self.assertIn("corrigir", reply)
        self.assertEqual(Vaccination.objects.count(), 0)

        reply = send(
            "Vacinei o lote 1 ontem contra clostridiose, reforço daqui a 45 dias",
            "c-3",
        )
        self.assertIn("12/02/2027", reply)
        self.assertEqual(Vaccination.objects.count(), 0)

        send("sim", "c-4")
        vaccine = Vaccination.objects.get()
        self.assertEqual(vaccine.next_dose_on, date(2027, 2, 12))
        self.assertEqual(Vaccination.objects.count(), 1)

    def test_missing_lot_is_asked_and_nothing_is_invented(self):
        reply = send("Pesei hoje, deu média de 400 quilos", "m-1")
        self.assertIn("Lote 1", reply)
        self.assertEqual(Weighing.objects.count(), 0)
        message = InboundMessage.objects.get(external_id="m-1")
        self.assertEqual(message.status, InboundMessage.Status.NEEDS_INFO)

        reply = send("não", "m-2")
        self.assertIn("De qual lote", reply)
        self.assertEqual(Weighing.objects.count(), 0)

    def test_duplicate_external_id_does_not_create_two_records(self):
        first = send(
            "Vacinei o lote 1 ontem contra clostridiose, reforço daqui a 30 dias",
            "dup-1",
        )
        second = send(
            "Vacinei o lote 1 ontem contra clostridiose, reforço daqui a 30 dias",
            "dup-1",
        )
        self.assertEqual(first, second)
        self.assertEqual(InboundMessage.objects.filter(external_id="dup-1").count(), 1)

        send("sim", "dup-2")
        again = send("sim", "dup-2")
        self.assertEqual(again, "Salvei a vacina.")
        self.assertEqual(Vaccination.objects.count(), 1)
        self.assertEqual(InboundMessage.objects.filter(external_id="dup-2").count(), 1)

    def test_audio_uses_fake_transcription(self):
        reply = send(
            "",
            "a-1",
            audio={
                "id": "audio-vaccine",
                "mime_type": "audio/ogg",
            },
        )
        self.assertIn("clostridiose", reply)
        message = InboundMessage.objects.get(external_id="a-1")
        self.assertIn("clostridiose", message.transcription)

    def test_records_stay_on_the_user_farm(self):
        other = Farm.objects.create(name="Outra Fazenda")
        FarmUser.objects.create(
            farm=other,
            name="Outro",
            phone="5595991000002",
            role=FarmUser.Role.OWNER,
        )
        Lot.objects.create(
            farm=other,
            name="Lote 1",
            code=1,
            head_count=10,
            entry_date=date(2026, 9, 1),
            entry_avg_weight_kg=Decimal("300"),
        )
        send(
            "Vacinei o lote 1 ontem contra clostridiose, reforço daqui a 30 dias",
            "farm-1",
            phone="5595991000002",
        )
        send("sim", "farm-2", phone="5595991000002")
        vaccine = Vaccination.objects.get()
        self.assertEqual(vaccine.farm, other)
        self.assertEqual(Weighing.objects.filter(farm=self.lot.farm).count(), 0)


class ExpenseIsolationTests(TestCase):
    def setUp(self):
        call_command("seed_demo", verbosity=0)
        self.farm = Farm.objects.get(name="Fazenda Demo")
        self.lot = Lot.objects.get(farm=self.farm, code=1)
        self.other = Farm.objects.create(name="Outra Fazenda")
        self.other_lot = Lot.objects.create(
            farm=self.other,
            name="Lote 2",
            code=2,
            head_count=10,
            entry_date=date(2026, 9, 1),
            entry_avg_weight_kg=Decimal("300"),
        )

    def test_expense_clean_rejects_lot_from_another_farm(self):
        expense = Expense(
            farm=self.farm,
            lot=self.other_lot,
            category="sal",
            amount=Decimal("100.00"),
            spent_on=date(2026, 12, 30),
            paid=True,
        )
        with self.assertRaises(ValidationError):
            expense.full_clean()

    def test_expense_save_rejects_lot_from_another_farm(self):
        with self.assertRaises(ValidationError):
            Expense.objects.create(
                farm=self.farm,
                lot=self.other_lot,
                category="sal",
                amount=Decimal("100.00"),
                spent_on=date(2026, 12, 30),
                paid=True,
            )
        self.assertEqual(Expense.objects.count(), 0)

    def test_deleting_lot_keeps_expense_as_general(self):
        expense = Expense.objects.create(
            farm=self.farm,
            lot=self.lot,
            category="ração",
            amount=Decimal("800.00"),
            spent_on=date(2026, 12, 30),
            paid=True,
        )
        self.lot.delete()
        expense.refresh_from_db()
        self.assertIsNone(expense.lot)
        self.assertEqual(expense.farm, self.farm)
        self.assertEqual(expense.amount, Decimal("800.00"))
        self.assertEqual(Expense.objects.count(), 1)


class ExpenseAdminTests(TestCase):
    def setUp(self):
        call_command("seed_demo", verbosity=0)
        self.farm = Farm.objects.get(name="Fazenda Demo")
        self.lot = Lot.objects.get(farm=self.farm, code=1)
        self.other = Farm.objects.create(name="Outra Fazenda")
        self.other_lot = Lot.objects.create(
            farm=self.other,
            name="Lote 2",
            code=2,
            head_count=10,
            entry_date=date(2026, 9, 1),
            entry_avg_weight_kg=Decimal("300"),
        )
        self.user = User.objects.create_superuser("admin", "admin@example.com", "pass")
        self.client = Client()
        self.client.force_login(self.user)
        self.expense = Expense.objects.create(
            farm=self.farm,
            lot=self.lot,
            category="sal",
            amount=Decimal("100.00"),
            spent_on=date(2026, 12, 30),
            paid=True,
        )

    def test_admin_change_form_lists_only_lots_from_the_expense_farm(self):
        response = self.client.get(f"/admin/herd/expense/{self.expense.id}/change/")
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Lote 1")
        self.assertNotContains(response, "Lote 2")

    def test_admin_save_rejects_lot_from_another_farm(self):
        response = self.client.post(
            f"/admin/herd/expense/{self.expense.id}/change/",
            {
                "farm": self.farm.id,
                "lot": self.other_lot.id,
                "category": "sal",
                "amount": "100.00",
                "spent_on": "2026-12-30",
                "paid": "on",
            },
        )
        self.assertEqual(response.status_code, 200)
        self.expense.refresh_from_db()
        self.assertEqual(self.expense.lot, self.lot)
        self.assertEqual(self.expense.farm, self.farm)

    def test_admin_invalid_farm_shows_validation_error(self):
        response = self.client.post(
            f"/admin/herd/expense/{self.expense.id}/change/",
            {
                "farm": "abc",
                "lot": self.lot.id,
                "category": "sal",
                "amount": "100.00",
                "spent_on": "2026-12-30",
                "paid": "on",
            },
        )
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "fazenda")
        self.expense.refresh_from_db()
        self.assertEqual(self.expense.lot, self.lot)
        self.assertEqual(self.expense.farm, self.farm)


class WebhookTests(TestCase):
    def setUp(self):
        call_command("seed_demo", verbosity=0)
        self.client = Client()

    def test_internal_webhook_returns_reply(self):
        with patch("assistant.clock.today", return_value=TODAY):
            response = self.client.post(
                "/webhooks/messages",
                data={
                    "external_id": "hook-1",
                    "from_phone": PHONE,
                    "text": "Vacinei o lote 1 ontem contra clostridiose, reforço daqui a 30 dias",
                },
                content_type="application/json",
            )
        self.assertEqual(response.status_code, 200)
        self.assertIn("clostridiose", response.json()["reply"])

    def test_whatsapp_adapter_maps_text_message(self):
        payload = {
            "entry": [
                {
                    "changes": [
                        {
                            "value": {
                                "messages": [
                                    {
                                        "id": "wamid.1",
                                        "from": PHONE,
                                        "type": "text",
                                        "text": {
                                            "body": "Pesei o lote 1 hoje, deu média de 412 quilos"
                                        },
                                    }
                                ]
                            }
                        }
                    ]
                }
            ]
        }
        messages = WhatsAppAdapter.parse_messages(payload)
        self.assertEqual(len(messages), 1)
        self.assertEqual(messages[0].external_id, "wamid.1")
        self.assertEqual(messages[0].text, "Pesei o lote 1 hoje, deu média de 412 quilos")
