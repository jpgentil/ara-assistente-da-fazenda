from datetime import date
from decimal import Decimal

from django.contrib.auth.models import User
from django.core.exceptions import ValidationError
from django.core.management import call_command
from django.test import Client, TestCase

from assistant.service import handle_inbound
from herd.models import Farm, FarmUser, Lot, Pasture, PastureWork
from messaging.adapters import InternalAdapter
from messaging.models import InboundMessage

PHONE = "5595991000001"
WORKER_PHONE = "5595991000102"
TODAY = date(2026, 12, 30)


def send(text, external_id, phone=PHONE):
    payload = {"external_id": external_id, "from_phone": phone, "text": text}
    return handle_inbound(InternalAdapter.parse(payload), today=TODAY)


def make_pasture(farm, name="Piquete 1"):
    pasture, _ = Pasture.objects.get_or_create(farm=farm, name=name)
    return pasture


class PastureAssistantTests(TestCase):
    def setUp(self):
        call_command("seed_demo", verbosity=0)
        self.lot = Lot.objects.get(code=1)
        self.farm = self.lot.farm
        self.pasture = make_pasture(self.farm)

    def test_mowing_confirms_then_saves_after_yes(self):
        reply = send("Rocei o piquete 1 hoje", "p-1")
        self.assertIn("Piquete 1", reply)
        self.assertIn("roçagem", reply)
        self.assertIn("30/12/2026", reply)
        self.assertIn("sim ou não", reply)
        self.assertEqual(PastureWork.objects.count(), 0)

        reply = send("sim", "p-2")
        self.assertEqual(reply, "Salvei o manejo de pasto.")
        work = PastureWork.objects.get()
        self.assertEqual(work.farm, self.farm)
        self.assertEqual(work.pasture, self.pasture)
        self.assertEqual(work.kind, "roçagem")
        self.assertEqual(work.worked_on, TODAY)
        self.assertIsNone(work.lot)

    def test_entry_requires_lot_and_saves_after_yes(self):
        reply = send("Coloquei o lote 1 no piquete 1 hoje", "pe-1")
        self.assertIn("entrada", reply)
        self.assertIn("Lote 1", reply)
        self.assertIn("Piquete 1", reply)
        self.assertEqual(PastureWork.objects.count(), 0)

        reply = send("sim", "pe-2")
        self.assertEqual(reply, "Salvei o manejo de pasto.")
        work = PastureWork.objects.get()
        self.assertEqual(work.kind, "entrada")
        self.assertEqual(work.lot, self.lot)
        self.assertEqual(work.pasture, self.pasture)

    def test_exit_fertilizing_and_reform_are_understood(self):
        cases = (
            ("Tirei o lote 1 do piquete 1 hoje", "saída", True),
            ("Adubei o piquete 1 hoje", "adubação", False),
            ("Fiz a reforma do piquete 1 hoje", "reforma", False),
        )
        for index, (text, kind, needs_lot) in enumerate(cases, start=1):
            reply = send(text, f"pk-{index}a")
            self.assertIn(kind, reply)
            self.assertIn("sim ou não", reply)
            self.assertEqual(PastureWork.objects.count(), 0)
            send("sim", f"pk-{index}b")
            work = PastureWork.objects.get()
            self.assertEqual(work.kind, kind)
            if needs_lot:
                self.assertEqual(work.lot, self.lot)
            else:
                self.assertIsNone(work.lot)
            PastureWork.objects.all().delete()

    def test_no_asks_for_correction_and_does_not_save(self):
        send("Rocei o piquete 1 hoje", "pc-1")
        reply = send("não", "pc-2")
        self.assertIn("Não salvei", reply)
        self.assertEqual(PastureWork.objects.count(), 0)

        reply = send("foi adubação", "pc-3")
        self.assertIn("adubação", reply)
        self.assertNotIn("roçagem", reply)
        self.assertEqual(PastureWork.objects.count(), 0)

        send("sim", "pc-4")
        work = PastureWork.objects.get()
        self.assertEqual(work.kind, "adubação")

    def test_missing_pasture_is_asked_and_nothing_is_invented(self):
        reply = send("Rocei hoje", "pm-1")
        self.assertIn("Piquete 1", reply)
        self.assertEqual(PastureWork.objects.count(), 0)
        message = InboundMessage.objects.get(external_id="pm-1")
        self.assertEqual(message.status, InboundMessage.Status.NEEDS_INFO)

        reply = send("não", "pm-2")
        self.assertIn("piquete", reply.lower())
        self.assertEqual(PastureWork.objects.count(), 0)

    def test_missing_kind_is_asked_and_nothing_is_invented(self):
        reply = send("Manejo do piquete 1 hoje", "pkind-1")
        self.assertEqual(reply, "Qual foi o manejo do pasto?")
        self.assertEqual(PastureWork.objects.count(), 0)

        reply = send("não", "pkind-2")
        self.assertEqual(reply, "Qual foi o manejo do pasto?")
        self.assertEqual(PastureWork.objects.count(), 0)

        reply = send("roçagem", "pkind-3")
        self.assertIn("roçagem", reply)
        send("sim", "pkind-4")
        work = PastureWork.objects.get()
        self.assertEqual(work.kind, "roçagem")

    def test_missing_date_is_asked_and_nothing_is_invented(self):
        reply = send("Rocei o piquete 1", "pd-1")
        self.assertEqual(reply, "Qual foi a data do manejo de pasto?")
        self.assertEqual(PastureWork.objects.count(), 0)

        send("hoje", "pd-2")
        send("sim", "pd-3")
        work = PastureWork.objects.get()
        self.assertEqual(work.worked_on, TODAY)

    def test_entry_without_lot_asks_lot_and_does_not_invent(self):
        reply = send("Fiz a entrada no piquete 1 hoje", "pl-1")
        self.assertIn("Lote 1", reply)
        self.assertEqual(PastureWork.objects.count(), 0)

        send("sim", "pl-2")
        self.assertEqual(PastureWork.objects.count(), 0)
        reply = send("sim", "pl-3")
        self.assertEqual(reply, "Salvei o manejo de pasto.")
        work = PastureWork.objects.get()
        self.assertEqual(work.lot, self.lot)
        self.assertEqual(work.kind, "entrada")

    def test_unknown_pasture_is_asked_and_not_saved(self):
        reply = send("Rocei o piquete 9 hoje", "pu-1")
        self.assertIn("Não achei esse pasto nesta fazenda", reply)
        self.assertEqual(PastureWork.objects.count(), 0)

        reply = send("piquete 1", "pu-2")
        self.assertIn("Piquete 1", reply)
        send("sim", "pu-3")
        work = PastureWork.objects.get()
        self.assertEqual(work.pasture, self.pasture)

    def test_duplicate_external_id_does_not_create_two_records(self):
        first = send("Rocei o piquete 1 hoje", "pdup-1")
        second = send("Rocei o piquete 1 hoje", "pdup-1")
        self.assertEqual(first, second)
        send("sim", "pdup-2")
        again = send("sim", "pdup-2")
        self.assertEqual(again, "Salvei o manejo de pasto.")
        self.assertEqual(PastureWork.objects.count(), 1)

    def test_records_stay_on_the_user_farm(self):
        other = Farm.objects.create(name="Outra Fazenda")
        FarmUser.objects.create(
            farm=other,
            name="Outro",
            phone="5595991000002",
            role=FarmUser.Role.OWNER,
        )
        other_pasture = make_pasture(other, "Piquete 1")
        send("Rocei o piquete 1 hoje", "pf-1", phone="5595991000002")
        send("sim", "pf-2", phone="5595991000002")
        work = PastureWork.objects.get()
        self.assertEqual(work.farm, other)
        self.assertEqual(work.pasture, other_pasture)
        self.assertEqual(PastureWork.objects.filter(farm=self.farm).count(), 0)

    def test_pasture_from_another_farm_is_not_used(self):
        other = Farm.objects.create(name="Outra Fazenda")
        make_pasture(other, "Piquete 2")
        reply = send("Rocei o piquete 2 hoje", "pfl-1")
        self.assertIn("Não achei esse pasto nesta fazenda", reply)
        self.assertEqual(PastureWork.objects.count(), 0)

        send("piquete 1", "pfl-2")
        send("sim", "pfl-3")
        work = PastureWork.objects.get()
        self.assertEqual(work.farm, self.farm)
        self.assertEqual(work.pasture, self.pasture)
        self.assertEqual(PastureWork.objects.filter(farm=other).count(), 0)

    def test_worker_records_pasture_work(self):
        FarmUser.objects.create(
            farm=self.farm,
            name="Funcionario Demo",
            phone=WORKER_PHONE,
            role=FarmUser.Role.WORKER,
            is_active=True,
        )
        reply = send("Rocei o piquete 1 hoje", "pw-1", phone=WORKER_PHONE)
        self.assertIn("roçagem", reply)
        reply = send("sim", "pw-2", phone=WORKER_PHONE)
        self.assertEqual(reply, "Salvei o manejo de pasto.")
        work = PastureWork.objects.get()
        self.assertEqual(work.farm, self.farm)

    def test_cattle_pasture_change_stays_handling(self):
        reply = send("Troquei o lote 1 de pasto hoje", "ph-1")
        self.assertIn("troca de pasto", reply)
        self.assertIn("manejo do Lote 1", reply)
        self.assertEqual(PastureWork.objects.count(), 0)

        send("não", "ph-2")
        reply = send("Mudei o lote 1 de pasto hoje", "ph-3")
        self.assertIn("troca de pasto", reply)
        self.assertIn("manejo do Lote 1", reply)
        self.assertNotIn("Não achei esse pasto", reply)
        self.assertEqual(PastureWork.objects.count(), 0)

    def test_correction_from_entry_to_mowing_drops_the_lot(self):
        send("Coloquei o lote 1 no piquete 1 hoje", "pdraft-1")
        send("não", "pdraft-2")
        reply = send("foi roçagem", "pdraft-3")
        self.assertIn("roçagem", reply)
        self.assertNotIn("Lote 1", reply)
        self.assertEqual(PastureWork.objects.count(), 0)

        send("sim", "pdraft-4")
        work = PastureWork.objects.get()
        self.assertEqual(work.kind, "roçagem")
        self.assertIsNone(work.lot)

    def test_pasture_confirmation_matches_saved_fields_and_repeated_yes_saves_once(self):
        cases = (
            "Rocei o piquete 1 hoje",
            "Rocei o piquete 1 com o lote 1 ontem",
            "Coloquei o lote 1 no piquete 1 hoje",
            "Tirei o lote 1 do piquete 1 hoje",
            "Adubei o piquete 1 hoje",
            "Adubei o piquete 1 com o lote 1 hoje",
            "Fiz a reforma do piquete 1 hoje",
        )
        for index, text in enumerate(cases, start=1):
            PastureWork.objects.all().delete()
            reply = send(text, f"pinv-{index}a")
            self.assertIn("Confirma?", reply)
            confirmation = reply
            saved_reply = send("sim", f"pinv-{index}b")
            self.assertEqual(saved_reply, "Salvei o manejo de pasto.")
            work = PastureWork.objects.get()
            self.assertIn(work.pasture.name, confirmation)
            self.assertIn(work.kind, confirmation)
            self.assertIn(work.worked_on.strftime("%d/%m/%Y"), confirmation)
            if work.lot_id:
                self.assertIn(work.lot.name, confirmation)
            else:
                self.assertNotIn("Lote ", confirmation)
            again = send("sim", f"pinv-{index}b")
            self.assertEqual(again, "Salvei o manejo de pasto.")
            self.assertEqual(PastureWork.objects.count(), 1)

        PastureWork.objects.all().delete()
        send("Rocei o piquete 1 hoje", "pinv-race-1")
        source = InboundMessage.objects.get(external_id="pinv-race-1")
        PastureWork.objects.create(
            farm=self.farm,
            pasture=self.pasture,
            kind="roçagem",
            worked_on=TODAY,
            source_message=source,
        )
        reply = send("sim", "pinv-race-2")
        self.assertEqual(reply, "Salvei o manejo de pasto.")
        self.assertEqual(PastureWork.objects.count(), 1)
        reply = send("sim", "pinv-race-3")
        self.assertNotEqual(reply, "Não consegui salvar. Pode repetir?")
        self.assertEqual(PastureWork.objects.count(), 1)


class PastureIsolationTests(TestCase):
    def setUp(self):
        call_command("seed_demo", verbosity=0)
        self.farm = Farm.objects.get(name="Fazenda Demo")
        self.lot = Lot.objects.get(farm=self.farm, code=1)
        self.pasture = make_pasture(self.farm)
        self.other = Farm.objects.create(name="Outra Fazenda")
        self.other_pasture = make_pasture(self.other, "Piquete 2")
        self.other_lot = Lot.objects.create(
            farm=self.other,
            name="Lote 2",
            code=2,
            head_count=10,
            entry_date=date(2026, 9, 1),
            entry_avg_weight_kg=Decimal("300"),
        )

    def test_pasture_work_rejects_pasture_from_another_farm(self):
        with self.assertRaises(ValidationError):
            PastureWork.objects.create(
                farm=self.farm,
                pasture=self.other_pasture,
                kind="roçagem",
                worked_on=TODAY,
            )
        self.assertEqual(PastureWork.objects.count(), 0)

    def test_deleting_lot_keeps_pasture_work(self):
        work = PastureWork.objects.create(
            farm=self.farm,
            pasture=self.pasture,
            lot=self.lot,
            kind="entrada",
            worked_on=TODAY,
        )
        mowing = PastureWork.objects.create(
            farm=self.farm,
            pasture=self.pasture,
            lot=self.lot,
            kind="roçagem",
            worked_on=TODAY,
        )
        self.lot.delete()
        work.refresh_from_db()
        mowing.refresh_from_db()
        self.assertIsNone(work.lot)
        self.assertIsNone(mowing.lot)
        self.assertEqual(work.farm, self.farm)
        self.assertEqual(mowing.pasture, self.pasture)
        self.assertEqual(PastureWork.objects.count(), 2)

    def test_pasture_work_rejects_lot_from_another_farm(self):
        with self.assertRaises(ValidationError):
            PastureWork.objects.create(
                farm=self.farm,
                pasture=self.pasture,
                lot=self.other_lot,
                kind="entrada",
                worked_on=TODAY,
            )
        self.assertEqual(PastureWork.objects.count(), 0)


class PastureAdminTests(TestCase):
    def setUp(self):
        call_command("seed_demo", verbosity=0)
        self.farm = Farm.objects.get(name="Fazenda Demo")
        self.lot = Lot.objects.get(farm=self.farm, code=1)
        self.pasture = make_pasture(self.farm)
        self.other = Farm.objects.create(name="Outra Fazenda")
        self.other_lot = Lot.objects.create(
            farm=self.other,
            name="Lote 2",
            code=2,
            head_count=10,
            entry_date=date(2026, 9, 1),
            entry_avg_weight_kg=Decimal("300"),
        )
        self.other_pasture = make_pasture(self.other, "Piquete 2")
        self.user = User.objects.create_superuser("admin", "admin@example.com", "pass")
        self.client = Client()
        self.client.force_login(self.user)
        self.work = PastureWork.objects.create(
            farm=self.farm,
            pasture=self.pasture,
            lot=self.lot,
            kind="entrada",
            worked_on=TODAY,
        )

    def test_admin_change_form_lists_only_pastures_and_lots_from_the_farm(self):
        response = self.client.get(f"/admin/herd/pasturework/{self.work.id}/change/")
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Piquete 1")
        self.assertContains(response, "Lote 1")
        self.assertNotContains(response, "Piquete 2")
        self.assertNotContains(response, "Lote 2")
