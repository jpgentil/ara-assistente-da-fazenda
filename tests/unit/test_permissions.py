from django.test import SimpleTestCase

import herd.permissions as permissions
from herd.permissions import (
    ALL_ACTIONS,
    INTENT_RECORD_ACTION,
    INTENT_VIEW_ACTION,
    RECORD_EXPENSE,
    RECORD_HANDLING,
    RECORD_HARVEST,
    RECORD_PASTURE,
    RECORD_PLANTING,
    RECORD_VACCINATION,
    RECORD_WEIGHING,
    ROLE_ACTIONS,
    VIEW_AMOUNTS,
    VIEW_EXPENSE,
    VIEW_HANDLING,
    VIEW_HARVEST,
    VIEW_PASTURE,
    VIEW_PLANTING,
    VIEW_VACCINATION,
    VIEW_WEIGHING,
    allowed,
    can_record,
    can_view,
)


def declared_actions():
    return {
        value
        for name, value in vars(permissions).items()
        if name.startswith(("RECORD_", "VIEW_")) and isinstance(value, str)
    }


class PermissionMatrixTests(SimpleTestCase):
    def test_owner_can_do_every_listed_action(self):
        for action in ROLE_ACTIONS["owner"]:
            self.assertTrue(allowed("owner", action), action)
        self.assertEqual(
            ROLE_ACTIONS["owner"],
            frozenset(
                {
                    RECORD_WEIGHING,
                    RECORD_VACCINATION,
                    RECORD_HANDLING,
                    RECORD_PASTURE,
                    RECORD_PLANTING,
                    RECORD_HARVEST,
                    RECORD_EXPENSE,
                    VIEW_WEIGHING,
                    VIEW_VACCINATION,
                    VIEW_HANDLING,
                    VIEW_PASTURE,
                    VIEW_PLANTING,
                    VIEW_HARVEST,
                    VIEW_EXPENSE,
                    VIEW_AMOUNTS,
                }
            ),
        )

    def test_manager_records_and_views_everything_on_the_farm(self):
        for action in (
            RECORD_WEIGHING,
            RECORD_VACCINATION,
            RECORD_HANDLING,
            RECORD_PASTURE,
            RECORD_PLANTING,
            RECORD_HARVEST,
            RECORD_EXPENSE,
            VIEW_WEIGHING,
            VIEW_VACCINATION,
            VIEW_HANDLING,
            VIEW_PASTURE,
            VIEW_PLANTING,
            VIEW_HARVEST,
            VIEW_EXPENSE,
            VIEW_AMOUNTS,
        ):
            self.assertTrue(allowed("manager", action), action)

    def test_worker_records_herd_work_and_expense_but_cannot_view_money(self):
        for action in (
            RECORD_WEIGHING,
            RECORD_VACCINATION,
            RECORD_HANDLING,
            RECORD_PASTURE,
            RECORD_PLANTING,
            RECORD_HARVEST,
            RECORD_EXPENSE,
            VIEW_WEIGHING,
            VIEW_VACCINATION,
            VIEW_HANDLING,
            VIEW_PASTURE,
            VIEW_PLANTING,
            VIEW_HARVEST,
        ):
            self.assertTrue(allowed("worker", action), action)
        for action in (VIEW_EXPENSE, VIEW_AMOUNTS):
            self.assertFalse(allowed("worker", action), action)

    def test_unknown_role_or_action_is_denied(self):
        self.assertFalse(allowed("guest", RECORD_WEIGHING))
        self.assertFalse(allowed("owner", "delete_farm"))
        self.assertFalse(allowed("", RECORD_EXPENSE))
        self.assertFalse(allowed("owner", ""))

    def test_record_and_view_follow_the_same_matrix(self):
        self.assertTrue(can_record("owner", "expense"))
        self.assertTrue(can_record("manager", "expense"))
        self.assertTrue(can_record("worker", "expense"))
        self.assertTrue(can_record("worker", "weighing"))
        self.assertTrue(can_record("worker", "vaccination"))
        self.assertTrue(can_record("worker", "handling"))
        self.assertTrue(can_record("worker", "pasture"))
        self.assertTrue(can_view("worker", "pasture"))
        self.assertTrue(can_record("worker", "planting"))
        self.assertTrue(can_record("worker", "harvest"))
        self.assertTrue(can_view("worker", "planting"))
        self.assertTrue(can_view("worker", "harvest"))
        self.assertTrue(can_view("manager", "expense"))
        self.assertFalse(can_view("worker", "expense"))
        self.assertTrue(can_view("worker", "weighing"))
        self.assertFalse(can_record("guest", "weighing"))

    def test_unknown_intent_role_or_blank_membership_is_denied(self):
        for role in ("owner", "manager", "worker", "guest", ""):
            self.assertFalse(can_record(role, "sale"), role)
            self.assertFalse(can_view(role, "sale"), role)
            self.assertFalse(can_record(role, "unknown"), role)
            self.assertFalse(can_view(role, ""), role)
            self.assertFalse(can_record(role, ""), role)
        self.assertFalse(can_record("", "weighing"))
        self.assertFalse(can_view("guest", "expense"))

    def test_every_declared_action_is_listed_in_the_matrix(self):
        declared = declared_actions()
        self.assertEqual(declared, set(ALL_ACTIONS))
        mapped = set(INTENT_RECORD_ACTION.values()) | set(INTENT_VIEW_ACTION.values())
        self.assertTrue(mapped <= set(ALL_ACTIONS))
        for action in declared:
            holders = [role for role, actions in ROLE_ACTIONS.items() if action in actions]
            self.assertTrue(holders, action)
            self.assertIn("owner", holders, action)
