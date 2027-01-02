from datetime import date
from decimal import Decimal

from django.core.management import call_command
from django.test import TestCase

from assistant.service import handle_inbound
from herd.models import Expense, Farm, FarmUser, Lot, Vaccination, Weighing
from messaging.adapters import InternalAdapter

TODAY = date(2026, 12, 30)
OWNER_PHONE = "5595991000001"
MANAGER_PHONE = "5595991000101"
WORKER_PHONE = "5595991000102"
SHARED_PHONE = "5595991000200"
UNLINKED_PHONE = "5595991000999"


def send(text, external_id, phone=OWNER_PHONE):
    payload = {"external_id": external_id, "from_phone": phone, "text": text}
    return handle_inbound(InternalAdapter.parse(payload), today=TODAY)


def make_lot(farm, code=1, name="Lote 1"):
    return Lot.objects.create(
        farm=farm,
        name=name,
        code=code,
        head_count=20,
        entry_date=date(2026, 9, 1),
        entry_avg_weight_kg=Decimal("300"),
    )


class FarmRoleAssistantTests(TestCase):
    def setUp(self):
        call_command("seed_demo", verbosity=0)
        self.farm = Farm.objects.get(name="Fazenda Demo")
        self.owner = FarmUser.objects.get(phone=OWNER_PHONE)
        self.manager = FarmUser.objects.create(
            farm=self.farm,
            name="Gerente Demo",
            phone=MANAGER_PHONE,
            role=FarmUser.Role.MANAGER,
            is_active=True,
        )
        self.worker = FarmUser.objects.create(
            farm=self.farm,
            name="Funcionario Demo",
            phone=WORKER_PHONE,
            role=FarmUser.Role.WORKER,
            is_active=True,
        )

    def test_seed_user_is_owner(self):
        self.assertEqual(self.owner.role, FarmUser.Role.OWNER)
        self.assertEqual(self.owner.get_role_display(), "dono")
        self.assertEqual(self.manager.get_role_display(), "gerente")
        self.assertEqual(self.worker.get_role_display(), "funcionário")

    def test_owner_records_weighing_vaccine_and_expense(self):
        send("Pesei o lote 1 hoje, deu média de 412 quilos, 50 cabeças", "own-w1")
        reply = send("sim", "own-w2")
        self.assertEqual(reply, "Salvei a pesagem.")
        self.assertEqual(Weighing.objects.filter(farm=self.farm).count(), 1)

        send(
            "Vacinei o lote 1 ontem contra clostridiose, reforço daqui a 30 dias",
            "own-v1",
        )
        reply = send("sim", "own-v2")
        self.assertEqual(reply, "Salvei a vacina.")
        self.assertEqual(Vaccination.objects.filter(farm=self.farm).count(), 1)

        send("Comprei 20 sacos de sal, 1.900 reais, vence dia 10", "own-e1")
        send("sim", "own-e2")
        send("hoje", "own-e3")
        send("não", "own-e4")
        reply = send("sim", "own-e5")
        self.assertEqual(reply, "Salvei a despesa.")
        expense = Expense.objects.get()
        self.assertEqual(expense.farm, self.farm)
        self.assertEqual(expense.amount, Decimal("1900"))

    def test_manager_records_weighing_vaccine_and_expense(self):
        send(
            "Pesei o lote 1 hoje, deu média de 400 quilos, 40 cabeças",
            "mgr-w1",
            phone=MANAGER_PHONE,
        )
        reply = send("sim", "mgr-w2", phone=MANAGER_PHONE)
        self.assertEqual(reply, "Salvei a pesagem.")

        send(
            "Vacinei o lote 1 ontem contra clostridiose, reforço daqui a 30 dias",
            "mgr-v1",
            phone=MANAGER_PHONE,
        )
        reply = send("sim", "mgr-v2", phone=MANAGER_PHONE)
        self.assertEqual(reply, "Salvei a vacina.")

        send(
            "Comprei 20 sacos de sal, 1.900 reais, vence dia 10",
            "mgr-e1",
            phone=MANAGER_PHONE,
        )
        send("sim", "mgr-e2", phone=MANAGER_PHONE)
        send("hoje", "mgr-e3", phone=MANAGER_PHONE)
        send("não", "mgr-e4", phone=MANAGER_PHONE)
        reply = send("sim", "mgr-e5", phone=MANAGER_PHONE)
        self.assertEqual(reply, "Salvei a despesa.")
        self.assertEqual(Expense.objects.filter(farm=self.farm).count(), 1)
        self.assertEqual(Weighing.objects.filter(farm=self.farm).count(), 1)
        self.assertEqual(Vaccination.objects.filter(farm=self.farm).count(), 1)

    def test_worker_records_weighing_and_vaccine(self):
        send(
            "Pesei o lote 1 hoje, deu média de 390 quilos, 30 cabeças",
            "wrk-w1",
            phone=WORKER_PHONE,
        )
        reply = send("sim", "wrk-w2", phone=WORKER_PHONE)
        self.assertEqual(reply, "Salvei a pesagem.")
        weighing = Weighing.objects.get()
        self.assertEqual(weighing.farm, self.farm)
        self.assertEqual(weighing.heads_weighed, 30)

        send(
            "Vacinei o lote 1 ontem contra clostridiose, reforço daqui a 30 dias",
            "wrk-v1",
            phone=WORKER_PHONE,
        )
        reply = send("sim", "wrk-v2", phone=WORKER_PHONE)
        self.assertEqual(reply, "Salvei a vacina.")
        self.assertEqual(Vaccination.objects.filter(farm=self.farm).count(), 1)

    def test_worker_records_expense_and_sees_only_the_amount_just_informed(self):
        reply = send(
            "Gastei 750 reais de diesel hoje, já paguei",
            "wrk-e1",
            phone=WORKER_PHONE,
        )
        self.assertIn("despesa geral da fazenda", reply)
        self.assertIn("diesel", reply)
        self.assertIn("R$ 750", reply)
        self.assertIn("Confirma", reply)
        self.assertEqual(Expense.objects.count(), 0)

        reply = send("sim", "wrk-e2", phone=WORKER_PHONE)
        self.assertEqual(reply, "Salvei a despesa.")
        expense = Expense.objects.get()
        self.assertEqual(expense.farm, self.farm)
        self.assertEqual(expense.category, "diesel")
        self.assertEqual(expense.amount, Decimal("750"))
        self.assertTrue(expense.paid)

    def test_worker_cannot_query_expense_totals_or_lists(self):
        Expense.objects.create(
            farm=self.farm,
            lot=Lot.objects.get(farm=self.farm, code=1),
            category="ração",
            amount=Decimal("800.00"),
            spent_on=TODAY,
            paid=True,
        )
        for index, text in enumerate(
            (
                "Qual o total das despesas?",
                "Liste as despesas",
                "Quanto gastei?",
                "Me manda o resumo financeiro",
            ),
            start=1,
        ):
            reply = send(text, f"wrk-q{index}", phone=WORKER_PHONE)
            self.assertIn("não pode", reply.lower())
            self.assertNotIn("R$", reply)
            self.assertNotIn("800", reply)
            self.assertNotIn("ração", reply.lower())
            self.assertNotIn("racao", reply.lower())
        self.assertEqual(Expense.objects.count(), 1)

    def test_owner_can_query_expense_total(self):
        Expense.objects.create(
            farm=self.farm,
            lot=Lot.objects.get(farm=self.farm, code=1),
            category="ração",
            amount=Decimal("800.00"),
            spent_on=TODAY,
            paid=True,
        )
        reply = send("Qual o total das despesas?", "own-q1")
        self.assertIn("R$ 800", reply)
        self.assertNotIn("não pode", reply.lower())

    def test_owner_expense_without_reais_is_recorded_not_queried(self):
        reply = send("gastei 300 no diesel", "own-rec1")
        self.assertEqual(reply, "Qual foi o valor?")
        self.assertEqual(Expense.objects.count(), 0)

    def test_no_while_asking_the_amount_cancels_and_saves_nothing(self):
        send("gastei 300 no diesel", "own-cancel-1")
        reply = send("não", "own-cancel-2")
        self.assertIn("não salvei", reply.lower())
        self.assertNotIn("Qual foi o valor", reply)
        self.assertEqual(Expense.objects.count(), 0)
        reply = send("Qual o total das despesas?", "own-cancel-3")
        self.assertNotIn("Qual foi o valor", reply)

    def test_owner_month_spending_question_is_a_query(self):
        lot = Lot.objects.get(farm=self.farm, code=1)
        Expense.objects.create(
            farm=self.farm,
            lot=lot,
            category="ração",
            amount=Decimal("800.00"),
            spent_on=TODAY,
            paid=True,
        )
        Expense.objects.create(
            farm=self.farm,
            lot=lot,
            category="sal",
            amount=Decimal("200.00"),
            spent_on=date(2026, 11, 15),
            paid=True,
        )
        reply = send("quanto gastei esse mês?", "own-q2")
        self.assertIn("R$ 800", reply)
        self.assertNotIn("R$ 1.000", reply)
        self.assertNotIn("Qual foi o valor", reply)

    def test_owner_year_question_filters_that_year(self):
        lot = Lot.objects.get(farm=self.farm, code=1)
        Expense.objects.create(
            farm=self.farm,
            lot=lot,
            category="ração",
            amount=Decimal("800.00"),
            spent_on=TODAY,
            paid=True,
        )
        Expense.objects.create(
            farm=self.farm,
            lot=lot,
            category="sal",
            amount=Decimal("200.00"),
            spent_on=date(2025, 12, 30),
            paid=True,
        )
        reply = send("quanto gastei em 2026?", "own-q-year")
        self.assertIn("R$ 800", reply)
        self.assertNotIn("R$ 1.000", reply)
        self.assertNotIn("Qual foi o valor", reply)

    def test_owner_day_question_filters_that_day(self):
        lot = Lot.objects.get(farm=self.farm, code=1)
        Expense.objects.create(
            farm=self.farm,
            lot=lot,
            category="ração",
            amount=Decimal("800.00"),
            spent_on=TODAY,
            paid=True,
        )
        Expense.objects.create(
            farm=self.farm,
            lot=lot,
            category="diesel",
            amount=Decimal("300.00"),
            spent_on=date(2026, 12, 10),
            paid=True,
        )
        reply = send("quanto gastei dia 10", "own-q-day")
        self.assertIn("R$ 300", reply)
        self.assertNotIn("R$ 800", reply)
        self.assertNotIn("R$ 1.100", reply)
        self.assertNotIn("Qual foi o valor", reply)

    def test_owner_lot_question_filters_that_lot(self):
        lot_one = Lot.objects.get(farm=self.farm, code=1)
        lot_three = make_lot(self.farm, code=3, name="Lote 3")
        Expense.objects.create(
            farm=self.farm,
            lot=lot_one,
            category="ração",
            amount=Decimal("800.00"),
            spent_on=TODAY,
            paid=True,
        )
        Expense.objects.create(
            farm=self.farm,
            lot=lot_three,
            category="sal",
            amount=Decimal("150.00"),
            spent_on=TODAY,
            paid=True,
        )
        reply = send("total de despesas do lote 3", "own-q-lot")
        self.assertIn("R$ 150", reply)
        self.assertNotIn("R$ 800", reply)
        self.assertNotIn("R$ 950", reply)
        self.assertNotIn("Qual foi o valor", reply)

    def test_owner_unknown_lot_question_does_not_use_another_lot_total(self):
        Expense.objects.create(
            farm=self.farm,
            lot=Lot.objects.get(farm=self.farm, code=1),
            category="ração",
            amount=Decimal("800.00"),
            spent_on=TODAY,
            paid=True,
        )
        reply = send("total de despesas do lote 3", "own-q-missing-lot")
        self.assertIn("Não achei esse lote nesta fazenda", reply)
        self.assertNotIn("R$ 800", reply)

    def test_unlinked_phone_cannot_save_and_hears_no_farm_data(self):
        reply = send(
            "Comprei 20 sacos de sal, 1.900 reais, vence dia 10",
            "unlink-1",
            phone=UNLINKED_PHONE,
        )
        self.assertIn("Não encontrei este telefone", reply)
        self.assertNotIn("R$", reply)
        self.assertNotIn("Lote 1", reply)
        self.assertEqual(Expense.objects.count(), 0)
        self.assertFalse(FarmUser.objects.filter(phone=UNLINKED_PHONE).exists())
        reply = send("sim", "unlink-2", phone=UNLINKED_PHONE)
        self.assertIn("Não encontrei este telefone", reply)
        self.assertEqual(Expense.objects.count(), 0)
        self.assertEqual(Weighing.objects.count(), 0)

    def test_inactive_membership_is_treated_as_unlinked(self):
        self.worker.is_active = False
        self.worker.save(update_fields=["is_active"])
        reply = send(
            "Pesei o lote 1 hoje, deu média de 412 quilos, 50 cabeças",
            "inactive-1",
            phone=WORKER_PHONE,
        )
        self.assertIn("Não encontrei este telefone", reply)
        self.assertEqual(Weighing.objects.count(), 0)

    def test_same_phone_can_hold_different_roles_on_two_farms(self):
        other = Farm.objects.create(name="Fazenda Norte")
        make_lot(other)
        FarmUser.objects.create(
            farm=self.farm,
            name="Pessoa Duas Fazendas",
            phone=SHARED_PHONE,
            role=FarmUser.Role.WORKER,
            is_active=True,
        )
        FarmUser.objects.create(
            farm=other,
            name="Pessoa Duas Fazendas",
            phone=SHARED_PHONE,
            role=FarmUser.Role.OWNER,
            is_active=True,
        )

        reply = send(
            "Comprei 20 sacos de sal, 1.900 reais, vence dia 10",
            "share-1",
            phone=SHARED_PHONE,
        )
        self.assertIn("fazenda", reply.lower())
        self.assertNotIn("R$", reply)
        self.assertEqual(Expense.objects.count(), 0)

        reply = send("1", "share-2", phone=SHARED_PHONE)
        self.assertIn("Fazenda Demo", reply)
        self.assertEqual(Expense.objects.count(), 0)

        reply = send("Qual o total das despesas?", "share-3", phone=SHARED_PHONE)
        self.assertIn("não pode", reply.lower())
        self.assertNotIn("R$", reply)
        self.assertEqual(Expense.objects.count(), 0)

        reply = send("trocar fazenda", "share-4", phone=SHARED_PHONE)
        self.assertIn("fazenda", reply.lower())

        reply = send("2", "share-5", phone=SHARED_PHONE)
        self.assertIn("Fazenda Norte", reply)

        send(
            "Comprei 20 sacos de sal, 1.900 reais, vence dia 10",
            "share-6",
            phone=SHARED_PHONE,
        )
        send("sim", "share-7", phone=SHARED_PHONE)
        send("hoje", "share-8", phone=SHARED_PHONE)
        send("não", "share-9", phone=SHARED_PHONE)
        reply = send("sim", "share-10", phone=SHARED_PHONE)
        self.assertEqual(reply, "Salvei a despesa.")
        expense = Expense.objects.get()
        self.assertEqual(expense.farm, other)
        self.assertEqual(Expense.objects.filter(farm=self.farm).count(), 0)

    def test_records_stay_on_the_selected_farm(self):
        other = Farm.objects.create(name="Outra Fazenda")
        make_lot(other)
        FarmUser.objects.create(
            farm=other,
            name="Outro",
            phone="5595991000002",
            role=FarmUser.Role.OWNER,
            is_active=True,
        )
        send(
            "Vacinei o lote 1 ontem contra clostridiose, reforço daqui a 30 dias",
            "iso-1",
            phone="5595991000002",
        )
        send("sim", "iso-2", phone="5595991000002")
        vaccine = Vaccination.objects.get()
        self.assertEqual(vaccine.farm, other)
        self.assertEqual(Vaccination.objects.filter(farm=self.farm).count(), 0)
