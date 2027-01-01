from django.test import SimpleTestCase

from herd.permissions import (
    RECORD_EXPENSE,
    RECORD_HANDLING,
    RECORD_VACCINATION,
    RECORD_WEIGHING,
    ROLE_ACTIONS,
    VIEW_AMOUNTS,
    VIEW_EXPENSE,
    VIEW_HANDLING,
    VIEW_VACCINATION,
    VIEW_WEIGHING,
    allowed,
    can_record,
    can_view,
)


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
                    RECORD_EXPENSE,
                    VIEW_WEIGHING,
                    VIEW_VACCINATION,
                    VIEW_HANDLING,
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
            RECORD_EXPENSE,
            VIEW_WEIGHING,
            VIEW_VACCINATION,
            VIEW_HANDLING,
            VIEW_EXPENSE,
            VIEW_AMOUNTS,
        ):
            self.assertTrue(allowed("manager", action), action)

    def test_worker_records_and_views_herd_work_but_not_money(self):
        for action in (
            RECORD_WEIGHING,
            RECORD_VACCINATION,
            RECORD_HANDLING,
            VIEW_WEIGHING,
            VIEW_VACCINATION,
            VIEW_HANDLING,
        ):
            self.assertTrue(allowed("worker", action), action)
        for action in (RECORD_EXPENSE, VIEW_EXPENSE, VIEW_AMOUNTS):
            self.assertFalse(allowed("worker", action), action)

    def test_unknown_role_or_action_is_denied(self):
        self.assertFalse(allowed("guest", RECORD_WEIGHING))
        self.assertFalse(allowed("owner", "delete_farm"))
        self.assertFalse(allowed("", RECORD_EXPENSE))

    def test_record_and_view_follow_the_same_matrix(self):
        self.assertTrue(can_record("owner", "expense"))
        self.assertTrue(can_record("manager", "expense"))
        self.assertFalse(can_record("worker", "expense"))
        self.assertTrue(can_record("worker", "weighing"))
        self.assertTrue(can_record("worker", "vaccination"))
        self.assertTrue(can_record("worker", "handling"))
        self.assertTrue(can_view("manager", "expense"))
        self.assertFalse(can_view("worker", "expense"))
        self.assertTrue(can_view("worker", "weighing"))
        self.assertFalse(can_record("guest", "weighing"))
