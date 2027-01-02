from datetime import date
from decimal import Decimal

from django.contrib.auth.models import User
from django.core.exceptions import ValidationError
from django.core.management import call_command
from django.test import Client, TestCase

from assistant.service import handle_inbound
from herd.models import Farm, FarmUser, Handling, Lot
from messaging.adapters import InternalAdapter
from messaging.models import InboundMessage

PHONE = "5595991000001"
WORKER_PHONE = "5595991000102"
TODAY = date(2026, 12, 30)


def send(text, external_id, phone=PHONE):
    payload = {"external_id": external_id, "from_phone": phone, "text": text}
    return handle_inbound(InternalAdapter.parse(payload), today=TODAY)


class HandlingAssistantTests(TestCase):
    def setUp(self):
        call_command("seed_demo", verbosity=0)
        self.lot = Lot.objects.get(code=1)
        self.farm = self.lot.farm

    def test_generic_handling_asks_kind_then_saves_after_yes(self):
        reply = send("Fiz o manejo do lote 1 hoje", "h-1")
        self.assertEqual(reply, "Qual foi o manejo?")
        self.assertEqual(Handling.objects.count(), 0)

        reply = send("vermifugação", "h-2")
        self.assertIn("manejo do Lote 1", reply)
        self.assertIn("vermifugação", reply)
        self.assertIn("30/12/2026", reply)
        self.assertIn("sim ou não", reply)
        self.assertEqual(Handling.objects.count(), 0)

        reply = send("sim", "h-3")
        self.assertEqual(reply, "Salvei o manejo.")
        handling = Handling.objects.get()
        self.assertEqual(handling.lot, self.lot)
        self.assertEqual(handling.farm, self.farm)
        self.assertEqual(handling.kind, "vermifugação")
        self.assertEqual(handling.done_on, TODAY)

    def test_named_handling_confirms_then_saves(self):
        reply = send("Vermifuguei o lote 1 hoje", "hn-1")
        self.assertIn("manejo do Lote 1", reply)
        self.assertIn("vermifugação", reply)
        self.assertIn("30/12/2026", reply)
        self.assertIn("sim ou não", reply)
        self.assertEqual(Handling.objects.count(), 0)

        reply = send("sim", "hn-2")
        self.assertEqual(reply, "Salvei o manejo.")
        handling = Handling.objects.get()
        self.assertEqual(handling.kind, "vermifugação")
        self.assertEqual(handling.done_on, TODAY)
        self.assertEqual(handling.farm, self.farm)

    def test_castration_weaning_branding_and_pasture_change_are_understood(self):
        cases = (
            ("Castrei o lote 1 ontem", "castração", date(2026, 12, 29)),
            ("Fiz a desmama do lote 1 hoje", "desmama", TODAY),
            ("Marquei o lote 1 hoje", "marcação", TODAY),
            ("Troquei o lote 1 de pasto hoje", "troca de pasto", TODAY),
        )
        for index, (text, kind, done_on) in enumerate(cases, start=1):
            reply = send(text, f"hk-{index}a")
            self.assertIn(kind, reply)
            self.assertIn("sim ou não", reply)
            self.assertEqual(Handling.objects.count(), 0)
            reply = send("sim", f"hk-{index}b")
            self.assertEqual(reply, "Salvei o manejo.")
            handling = Handling.objects.get()
            self.assertEqual(handling.kind, kind)
            self.assertEqual(handling.done_on, done_on)
            self.assertEqual(handling.lot, self.lot)
            Handling.objects.all().delete()

    def test_no_asks_for_correction_and_does_not_save(self):
        send("Vermifuguei o lote 1 hoje", "hc-1")
        reply = send("não", "hc-2")
        self.assertIn("Não salvei", reply)
        self.assertIn("corrigir", reply)
        self.assertEqual(Handling.objects.count(), 0)

        reply = send("foi castração", "hc-3")
        self.assertIn("castração", reply)
        self.assertEqual(Handling.objects.count(), 0)

        send("sim", "hc-4")
        handling = Handling.objects.get()
        self.assertEqual(handling.kind, "castração")
        self.assertEqual(Handling.objects.count(), 1)

    def test_missing_kind_is_asked_and_nothing_is_invented(self):
        reply = send("Fiz o manejo do lote 1 hoje", "hm-1")
        self.assertEqual(reply, "Qual foi o manejo?")
        self.assertEqual(Handling.objects.count(), 0)
        message = InboundMessage.objects.get(external_id="hm-1")
        self.assertEqual(message.status, InboundMessage.Status.NEEDS_INFO)

    def test_no_while_asking_kind_does_not_become_the_handling(self):
        send("Fiz o manejo do lote 1 hoje", "hknd-1")
        reply = send("não", "hknd-2")
        self.assertEqual(reply, "Qual foi o manejo?")
        self.assertNotIn("não", reply.lower())
        self.assertEqual(Handling.objects.count(), 0)

        reply = send("vermifugação", "hknd-3")
        self.assertIn("vermifugação", reply)
        self.assertNotIn("manejo do Lote 1, não", reply)
        send("sim", "hknd-4")
        handling = Handling.objects.get()
        self.assertEqual(handling.kind, "vermifugação")

    def test_missing_date_is_asked_and_nothing_is_invented(self):
        reply = send("Vermifuguei o lote 1", "hd-1")
        self.assertEqual(reply, "Qual foi a data do manejo?")
        self.assertEqual(Handling.objects.count(), 0)

        reply = send("hoje", "hd-2")
        self.assertIn("30/12/2026", reply)
        self.assertEqual(Handling.objects.count(), 0)

        send("sim", "hd-3")
        handling = Handling.objects.get()
        self.assertEqual(handling.done_on, TODAY)

    def test_missing_lot_is_asked_and_nothing_is_invented(self):
        reply = send("Vermifuguei hoje", "hl-1")
        self.assertIn("Lote 1", reply)
        self.assertEqual(Handling.objects.count(), 0)
        message = InboundMessage.objects.get(external_id="hl-1")
        self.assertEqual(message.status, InboundMessage.Status.NEEDS_INFO)

        reply = send("não", "hl-2")
        self.assertIn("De qual lote", reply)
        self.assertEqual(Handling.objects.count(), 0)

    def test_lot_zero_is_missing_and_does_not_suggest_another_lot(self):
        reply = send("Vermifuguei o lote 0 hoje", "hz-1")
        self.assertIn("Não achei esse lote nesta fazenda", reply)
        self.assertNotIn("Foi no Lote 1", reply)
        self.assertEqual(Handling.objects.count(), 0)

        reply = send("lote 1", "hz-2")
        self.assertIn("manejo do Lote 1", reply)
        send("sim", "hz-3")
        handling = Handling.objects.get()
        self.assertEqual(handling.lot, self.lot)

    def test_oversized_handling_kind_does_not_save_or_crash(self):
        send("Fiz o manejo do lote 1 hoje", "ho-1")
        reply = send("x" * 130, "ho-2")
        self.assertNotIn("Confirma?", reply)
        self.assertEqual(Handling.objects.count(), 0)

        reply = send("vermifugação", "ho-3")
        self.assertIn("vermifugação", reply)
        send("sim", "ho-4")
        handling = Handling.objects.get()
        self.assertEqual(handling.kind, "vermifugação")

    def test_unknown_lot_is_asked_and_not_saved(self):
        reply = send("Vermifuguei o lote 99 hoje", "hu-1")
        self.assertIn("Não achei esse lote nesta fazenda", reply)
        self.assertIn("De qual lote", reply)
        self.assertEqual(Handling.objects.count(), 0)

        reply = send("lote 1", "hu-2")
        self.assertIn("manejo do Lote 1", reply)
        self.assertEqual(Handling.objects.count(), 0)

        send("sim", "hu-3")
        handling = Handling.objects.get()
        self.assertEqual(handling.lot, self.lot)

    def test_duplicate_external_id_does_not_create_two_records(self):
        first = send("Vermifuguei o lote 1 hoje", "hdup-1")
        second = send("Vermifuguei o lote 1 hoje", "hdup-1")
        self.assertEqual(first, second)
        self.assertEqual(InboundMessage.objects.filter(external_id="hdup-1").count(), 1)

        send("sim", "hdup-2")
        again = send("sim", "hdup-2")
        self.assertEqual(again, "Salvei o manejo.")
        self.assertEqual(Handling.objects.count(), 1)
        self.assertEqual(InboundMessage.objects.filter(external_id="hdup-2").count(), 1)

    def test_handling_confirmation_matches_saved_fields_and_repeated_yes_saves_once(self):
        cases = (
            ("Vermifuguei o lote 1 hoje", None),
            ("Castrei o lote 1 ontem", None),
            ("Fiz a desmama do lote 1 hoje", None),
            ("Marquei o lote 1 hoje", None),
            ("Troquei o lote 1 de pasto hoje", None),
            ("Fiz o manejo do lote 1 hoje", "banho carrapaticida"),
        )
        for index, (text, follow) in enumerate(cases, start=1):
            Handling.objects.all().delete()
            reply = send(text, f"hinv-{index}a")
            if follow:
                self.assertEqual(reply, "Qual foi o manejo?")
                reply = send(follow, f"hinv-{index}b")
            self.assertIn("Confirma?", reply)
            confirmation = reply
            saved_reply = send("sim", f"hinv-{index}c")
            self.assertEqual(saved_reply, "Salvei o manejo.")
            handling = Handling.objects.get()
            self.assertIn(f"manejo do {handling.lot.name}", confirmation)
            self.assertIn(handling.kind, confirmation)
            self.assertIn(handling.done_on.strftime("%d/%m/%Y"), confirmation)
            again = send("sim", f"hinv-{index}c")
            self.assertEqual(again, "Salvei o manejo.")
            self.assertEqual(Handling.objects.count(), 1)

        Handling.objects.all().delete()
        send("Vermifuguei o lote 1 hoje", "hinv-race-1")
        source = InboundMessage.objects.get(external_id="hinv-race-1")
        Handling.objects.create(
            farm=self.farm,
            lot=self.lot,
            kind="vermifugação",
            done_on=TODAY,
            source_message=source,
        )
        reply = send("sim", "hinv-race-2")
        self.assertEqual(reply, "Salvei o manejo.")
        self.assertEqual(Handling.objects.count(), 1)
        reply = send("sim", "hinv-race-3")
        self.assertNotEqual(reply, "Não consegui salvar. Pode repetir?")
        self.assertEqual(Handling.objects.count(), 1)
        handling = Handling.objects.get()
        self.assertEqual(handling.kind, "vermifugação")
        self.assertEqual(handling.lot, self.lot)
        self.assertEqual(handling.source_message, source)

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
        send("Vermifuguei o lote 1 hoje", "hf-1", phone="5595991000002")
        send("sim", "hf-2", phone="5595991000002")
        handling = Handling.objects.get()
        self.assertEqual(handling.farm, other)
        self.assertEqual(Handling.objects.filter(farm=self.farm).count(), 0)

    def test_handling_cannot_use_lot_from_another_farm(self):
        other = Farm.objects.create(name="Outra Fazenda")
        Lot.objects.create(
            farm=other,
            name="Lote 2",
            code=2,
            head_count=10,
            entry_date=date(2026, 9, 1),
            entry_avg_weight_kg=Decimal("300"),
        )
        reply = send("Vermifuguei o lote 2 hoje", "hfl-1")
        self.assertIn("Não achei esse lote nesta fazenda", reply)
        self.assertEqual(Handling.objects.count(), 0)

        send("lote 1", "hfl-2")
        send("sim", "hfl-3")
        handling = Handling.objects.get()
        self.assertEqual(handling.farm, self.farm)
        self.assertEqual(handling.lot, self.lot)
        self.assertEqual(Handling.objects.filter(farm=other).count(), 0)

    def test_worker_records_handling(self):
        FarmUser.objects.create(
            farm=self.farm,
            name="Funcionario Demo",
            phone=WORKER_PHONE,
            role=FarmUser.Role.WORKER,
            is_active=True,
        )
        reply = send("Vermifuguei o lote 1 hoje", "hw-1", phone=WORKER_PHONE)
        self.assertIn("vermifugação", reply)
        self.assertEqual(Handling.objects.count(), 0)

        reply = send("sim", "hw-2", phone=WORKER_PHONE)
        self.assertEqual(reply, "Salvei o manejo.")
        handling = Handling.objects.get()
        self.assertEqual(handling.farm, self.farm)
        self.assertEqual(handling.kind, "vermifugação")


class HandlingIsolationTests(TestCase):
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

    def test_handling_clean_rejects_lot_from_another_farm(self):
        handling = Handling(
            farm=self.farm,
            lot=self.other_lot,
            kind="vermifugação",
            done_on=TODAY,
        )
        with self.assertRaises(ValidationError):
            handling.full_clean()

    def test_handling_save_rejects_lot_from_another_farm(self):
        with self.assertRaises(ValidationError):
            Handling.objects.create(
                farm=self.farm,
                lot=self.other_lot,
                kind="vermifugação",
                done_on=TODAY,
            )
        self.assertEqual(Handling.objects.count(), 0)


class HandlingAdminTests(TestCase):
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
        self.handling = Handling.objects.create(
            farm=self.farm,
            lot=self.lot,
            kind="vermifugação",
            done_on=TODAY,
        )

    def test_admin_change_form_lists_only_lots_from_the_handling_farm(self):
        response = self.client.get(f"/admin/herd/handling/{self.handling.id}/change/")
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Lote 1")
        self.assertNotContains(response, "Lote 2")

    def test_admin_save_rejects_lot_from_another_farm(self):
        response = self.client.post(
            f"/admin/herd/handling/{self.handling.id}/change/",
            {
                "farm": self.farm.id,
                "lot": self.other_lot.id,
                "kind": "vermifugação",
                "done_on": "2026-12-30",
            },
        )
        self.assertEqual(response.status_code, 200)
        self.handling.refresh_from_db()
        self.assertEqual(self.handling.lot, self.lot)
        self.assertEqual(self.handling.farm, self.farm)
