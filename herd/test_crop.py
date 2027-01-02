from datetime import date
from decimal import Decimal

from django.contrib.auth.models import User
from django.core.exceptions import ValidationError
from django.core.management import call_command
from django.test import Client, TestCase

from assistant.replies import format_ha
from assistant.service import handle_inbound
from herd.models import Farm, FarmUser, Harvest, Planting, Plot
from messaging.adapters import InternalAdapter
from messaging.models import InboundMessage

PHONE = "5595991000001"
WORKER_PHONE = "5595991000102"
TODAY = date(2026, 12, 30)


def send(text, external_id, phone=PHONE):
    payload = {"external_id": external_id, "from_phone": phone, "text": text}
    return handle_inbound(InternalAdapter.parse(payload), today=TODAY)


def make_plot(farm, name="Talhão 1"):
    plot, _ = Plot.objects.get_or_create(farm=farm, name=name)
    return plot


class CropAssistantTests(TestCase):
    def setUp(self):
        call_command("seed_demo", verbosity=0)
        self.farm = Farm.objects.get(name="Fazenda Demo")
        self.plot = make_plot(self.farm)

    def test_planting_asks_missing_area_then_saves_after_yes(self):
        reply = send("Plantei soja no talhão 1 hoje", "c-1")
        self.assertEqual(reply, "Qual foi a área em hectares?")
        self.assertEqual(Planting.objects.count(), 0)

        reply = send("20", "c-2")
        self.assertIn("soja", reply)
        self.assertIn("Talhão 1", reply)
        self.assertIn("20 ha", reply)
        self.assertIn("30/12/2026", reply)
        self.assertIn("sim ou não", reply)
        self.assertNotIn("variedade", reply)
        self.assertEqual(Planting.objects.count(), 0)

        reply = send("sim", "c-3")
        self.assertEqual(reply, "Salvei o plantio.")
        planting = Planting.objects.get()
        self.assertEqual(planting.farm, self.farm)
        self.assertEqual(planting.plot, self.plot)
        self.assertEqual(planting.crop, "soja")
        self.assertEqual(planting.area_ha, Decimal("20"))
        self.assertEqual(planting.planted_on, TODAY)
        self.assertEqual(planting.variety, "")

    def test_planting_keeps_variety_when_said(self):
        reply = send(
            "Plantei milho no talhão 1 ontem, 15 ha, variedade AG 1051",
            "cv-1",
        )
        self.assertIn("milho", reply)
        self.assertIn("15 ha", reply)
        self.assertIn("AG 1051", reply)
        self.assertEqual(Planting.objects.count(), 0)

        send("sim", "cv-2")
        planting = Planting.objects.get()
        self.assertEqual(planting.crop, "milho")
        self.assertEqual(planting.variety, "AG 1051")
        self.assertEqual(planting.planted_on, date(2026, 12, 29))
        self.assertEqual(planting.area_ha, Decimal("15"))

    def test_harvest_confirms_then_saves_after_yes(self):
        reply = send("Colhi a soja do talhão 1 hoje", "ch-1")
        self.assertIn("colheita", reply)
        self.assertIn("soja", reply)
        self.assertIn("Talhão 1", reply)
        self.assertIn("sim ou não", reply)
        self.assertEqual(Harvest.objects.count(), 0)

        reply = send("sim", "ch-2")
        self.assertEqual(reply, "Salvei a colheita.")
        harvest = Harvest.objects.get()
        self.assertEqual(harvest.farm, self.farm)
        self.assertEqual(harvest.plot, self.plot)
        self.assertEqual(harvest.crop, "soja")
        self.assertEqual(harvest.harvested_on, TODAY)

    def test_no_asks_for_correction_and_does_not_save(self):
        send("Plantei soja no talhão 1 hoje, 20 ha", "cc-1")
        reply = send("não", "cc-2")
        self.assertIn("Não salvei", reply)
        self.assertEqual(Planting.objects.count(), 0)

        reply = send("foi milho", "cc-3")
        self.assertIn("milho", reply)
        self.assertEqual(Planting.objects.count(), 0)

        send("sim", "cc-4")
        planting = Planting.objects.get()
        self.assertEqual(planting.crop, "milho")
        self.assertEqual(planting.area_ha, Decimal("20"))

    def test_brazilian_area_formats_are_understood_and_ambiguous_area_is_asked(self):
        send("Plantei soja no talhão 1 hoje", "ca-1")
        reply = send("12,345 ha", "ca-2")
        self.assertEqual(reply, "Qual foi a área em hectares?")
        self.assertEqual(Planting.objects.count(), 0)

        reply = send("12,34 ha", "ca-3")
        self.assertIn("12,34 ha", reply)
        self.assertIn("sim ou não", reply)
        send("sim", "ca-4")
        planting = Planting.objects.get()
        self.assertEqual(planting.area_ha, Decimal("12.34"))

        Planting.objects.all().delete()
        send("Plantei soja no talhão 1 hoje", "ca-5")
        reply = send("1.234,5 ha", "ca-6")
        self.assertIn("1234,5 ha", reply)
        send("sim", "ca-7")
        planting = Planting.objects.get()
        self.assertEqual(planting.area_ha, Decimal("1234.5"))

    def test_missing_crop_is_asked_and_nothing_is_invented(self):
        reply = send("Plantei no talhão 1 hoje, 20 ha", "cm-1")
        self.assertEqual(reply, "Qual foi a cultura?")
        self.assertEqual(Planting.objects.count(), 0)
        message = InboundMessage.objects.get(external_id="cm-1")
        self.assertEqual(message.status, InboundMessage.Status.NEEDS_INFO)

    def test_missing_plot_is_asked_and_nothing_is_invented(self):
        reply = send("Plantei soja hoje, 20 ha", "cp-1")
        self.assertIn("Talhão 1", reply)
        self.assertEqual(Planting.objects.count(), 0)

        reply = send("não", "cp-2")
        self.assertIn("talhão", reply.lower())
        self.assertEqual(Planting.objects.count(), 0)

    def test_missing_date_is_asked_and_nothing_is_invented(self):
        reply = send("Plantei soja no talhão 1, 20 ha", "cd-1")
        self.assertEqual(reply, "Qual foi a data do plantio?")
        self.assertEqual(Planting.objects.count(), 0)

        send("hoje", "cd-2")
        send("sim", "cd-3")
        planting = Planting.objects.get()
        self.assertEqual(planting.planted_on, TODAY)

    def test_unknown_plot_is_asked_and_not_saved(self):
        reply = send("Plantei soja no talhão 9 hoje, 20 ha", "cu-1")
        self.assertIn("Não achei esse talhão nesta fazenda", reply)
        self.assertEqual(Planting.objects.count(), 0)

        reply = send("talhão 1", "cu-2")
        self.assertIn("Talhão 1", reply)
        send("sim", "cu-3")
        planting = Planting.objects.get()
        self.assertEqual(planting.plot, self.plot)

    def test_duplicate_external_id_does_not_create_two_records(self):
        first = send("Plantei soja no talhão 1 hoje, 20 ha", "cdup-1")
        second = send("Plantei soja no talhão 1 hoje, 20 ha", "cdup-1")
        self.assertEqual(first, second)
        send("sim", "cdup-2")
        again = send("sim", "cdup-2")
        self.assertEqual(again, "Salvei o plantio.")
        self.assertEqual(Planting.objects.count(), 1)

    def test_planting_confirmation_matches_saved_fields_and_repeated_yes_saves_once(self):
        cases = (
            ("Plantei soja no talhão 1 hoje, 20 ha", Decimal("20"), ""),
            ("Plantei milho no talhão 1 hoje, 1.234,56 ha", Decimal("1234.56"), ""),
            ("Plantei milho no talhão 1 hoje, 10.000,5 ha", Decimal("10000.5"), ""),
            ("Plantei milho no talhão 1 hoje, 12,34 ha", Decimal("12.34"), ""),
            (
                "Plantei arroz no talhão 1 ontem, 15 ha, variedade AG 1051",
                Decimal("15"),
                "AG 1051",
            ),
        )
        for index, (text, area, variety) in enumerate(cases, start=1):
            Planting.objects.all().delete()
            reply = send(text, f"cinv-{index}a")
            self.assertIn("Confirma?", reply)
            confirmation = reply
            saved_reply = send("sim", f"cinv-{index}b")
            self.assertEqual(saved_reply, "Salvei o plantio.")
            planting = Planting.objects.get()
            self.assertEqual(planting.area_ha, area)
            self.assertEqual(planting.variety, variety)
            self.assertIn(planting.crop, confirmation)
            self.assertIn(planting.plot.name, confirmation)
            self.assertIn(format_ha(area), confirmation)
            self.assertIn(planting.planted_on.strftime("%d/%m/%Y"), confirmation)
            if planting.variety:
                self.assertIn(planting.variety, confirmation)
            again = send("sim", f"cinv-{index}b")
            self.assertEqual(again, "Salvei o plantio.")
            self.assertEqual(Planting.objects.count(), 1)

        Planting.objects.all().delete()
        send("Plantei soja no talhão 1 hoje, 20 ha", "cinv-race-1")
        source = InboundMessage.objects.get(external_id="cinv-race-1")
        Planting.objects.create(
            farm=self.farm,
            plot=self.plot,
            crop="soja",
            area_ha=Decimal("20"),
            planted_on=TODAY,
            source_message=source,
        )
        reply = send("sim", "cinv-race-2")
        self.assertEqual(reply, "Salvei o plantio.")
        self.assertEqual(Planting.objects.count(), 1)
        reply = send("sim", "cinv-race-3")
        self.assertNotEqual(reply, "Não consegui salvar. Pode repetir?")
        self.assertEqual(Planting.objects.count(), 1)

    def test_harvest_confirmation_matches_saved_fields_and_repeated_yes_saves_once(self):
        cases = (
            "Colhi a soja do talhão 1 hoje",
            "Colhi o milho do talhão 1 ontem",
        )
        for index, text in enumerate(cases, start=1):
            Harvest.objects.all().delete()
            reply = send(text, f"hvinv-{index}a")
            self.assertIn("Confirma?", reply)
            confirmation = reply
            saved_reply = send("sim", f"hvinv-{index}b")
            self.assertEqual(saved_reply, "Salvei a colheita.")
            harvest = Harvest.objects.get()
            self.assertIn(harvest.crop, confirmation)
            self.assertIn(harvest.plot.name, confirmation)
            self.assertIn(harvest.harvested_on.strftime("%d/%m/%Y"), confirmation)
            again = send("sim", f"hvinv-{index}b")
            self.assertEqual(again, "Salvei a colheita.")
            self.assertEqual(Harvest.objects.count(), 1)

        Harvest.objects.all().delete()
        send("Colhi soja no talhão 1 hoje", "hvinv-race-1")
        source = InboundMessage.objects.get(external_id="hvinv-race-1")
        Harvest.objects.create(
            farm=self.farm,
            plot=self.plot,
            crop="soja",
            harvested_on=TODAY,
            source_message=source,
        )
        reply = send("sim", "hvinv-race-2")
        self.assertEqual(reply, "Salvei a colheita.")
        self.assertEqual(Harvest.objects.count(), 1)
        reply = send("sim", "hvinv-race-3")
        self.assertNotEqual(reply, "Não consegui salvar. Pode repetir?")
        self.assertEqual(Harvest.objects.count(), 1)

    def test_records_stay_on_the_user_farm(self):
        other = Farm.objects.create(name="Outra Fazenda")
        FarmUser.objects.create(
            farm=other,
            name="Outro",
            phone="5595991000002",
            role=FarmUser.Role.OWNER,
        )
        other_plot = make_plot(other, "Talhão 1")
        send("Plantei soja no talhão 1 hoje, 20 ha", "cf-1", phone="5595991000002")
        send("sim", "cf-2", phone="5595991000002")
        planting = Planting.objects.get()
        self.assertEqual(planting.farm, other)
        self.assertEqual(planting.plot, other_plot)
        self.assertEqual(Planting.objects.filter(farm=self.farm).count(), 0)

    def test_plot_from_another_farm_is_not_used(self):
        other = Farm.objects.create(name="Outra Fazenda")
        make_plot(other, "Talhão 2")
        reply = send("Plantei soja no talhão 2 hoje, 20 ha", "cfl-1")
        self.assertIn("Não achei esse talhão nesta fazenda", reply)
        self.assertEqual(Planting.objects.count(), 0)

        send("talhão 1", "cfl-2")
        send("sim", "cfl-3")
        planting = Planting.objects.get()
        self.assertEqual(planting.farm, self.farm)
        self.assertEqual(planting.plot, self.plot)
        self.assertEqual(Planting.objects.filter(farm=other).count(), 0)

    def test_worker_records_planting_and_harvest(self):
        FarmUser.objects.create(
            farm=self.farm,
            name="Funcionario Demo",
            phone=WORKER_PHONE,
            role=FarmUser.Role.WORKER,
            is_active=True,
        )
        reply = send("Plantei arroz no talhão 1 hoje, 8 ha", "cw-1", phone=WORKER_PHONE)
        self.assertIn("arroz", reply)
        reply = send("sim", "cw-2", phone=WORKER_PHONE)
        self.assertEqual(reply, "Salvei o plantio.")

        reply = send("Colhi o arroz do talhão 1 hoje", "cw-3", phone=WORKER_PHONE)
        self.assertIn("colheita", reply)
        reply = send("sim", "cw-4", phone=WORKER_PHONE)
        self.assertEqual(reply, "Salvei a colheita.")
        self.assertEqual(Planting.objects.filter(farm=self.farm).count(), 1)
        self.assertEqual(Harvest.objects.filter(farm=self.farm).count(), 1)

    def test_buying_corn_stays_expense(self):
        reply = send("Comprei milho, 200 reais, já paguei hoje", "ce-1")
        self.assertIn("despesa", reply)
        self.assertEqual(Planting.objects.count(), 0)


class CropIsolationTests(TestCase):
    def setUp(self):
        call_command("seed_demo", verbosity=0)
        self.farm = Farm.objects.get(name="Fazenda Demo")
        self.plot = make_plot(self.farm)
        self.other = Farm.objects.create(name="Outra Fazenda")
        self.other_plot = make_plot(self.other, "Talhão 2")

    def test_planting_rejects_plot_from_another_farm(self):
        with self.assertRaises(ValidationError):
            Planting.objects.create(
                farm=self.farm,
                plot=self.other_plot,
                crop="soja",
                area_ha=Decimal("20"),
                planted_on=TODAY,
            )
        self.assertEqual(Planting.objects.count(), 0)

    def test_harvest_rejects_plot_from_another_farm(self):
        with self.assertRaises(ValidationError):
            Harvest.objects.create(
                farm=self.farm,
                plot=self.other_plot,
                crop="soja",
                harvested_on=TODAY,
            )
        self.assertEqual(Harvest.objects.count(), 0)


class CropAdminTests(TestCase):
    def setUp(self):
        call_command("seed_demo", verbosity=0)
        self.farm = Farm.objects.get(name="Fazenda Demo")
        self.plot = make_plot(self.farm)
        self.other = Farm.objects.create(name="Outra Fazenda")
        self.other_plot = make_plot(self.other, "Talhão 2")
        self.user = User.objects.create_superuser("admin", "admin@example.com", "pass")
        self.client = Client()
        self.client.force_login(self.user)
        self.planting = Planting.objects.create(
            farm=self.farm,
            plot=self.plot,
            crop="soja",
            area_ha=Decimal("20"),
            planted_on=TODAY,
        )

    def test_admin_change_form_lists_only_plots_from_the_planting_farm(self):
        response = self.client.get(f"/admin/herd/planting/{self.planting.id}/change/")
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Talhão 1")
        self.assertNotContains(response, "Talhão 2")
