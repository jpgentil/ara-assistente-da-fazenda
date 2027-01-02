import json
import os
import subprocess
import sys

from django.core.management import CommandError, call_command
from django.test import SimpleTestCase, override_settings

PRINT_DATABASE = (
    "import json, django;"
    "django.setup();"
    "from django.conf import settings;"
    "print(json.dumps(settings.DATABASES['default'], default=str))"
)

PRODUCTION_ENV = {
    "DJANGO_DEBUG": "0",
    "DJANGO_SECRET_KEY": "ci-deploy-check-secret-key-with-enough-length-0123456789",
    "DJANGO_ALLOWED_HOSTS": "example.com",
    "WEBHOOK_TOKEN": "ci-only-webhook-token",
    "WHATSAPP_VERIFY_TOKEN": "ci-only-verify-token",
    "WHATSAPP_APP_SECRET": "ci-only-app-secret",
    "WHATSAPP_ACCESS_TOKEN": "ci-only-access-token",
    "WHATSAPP_PHONE_NUMBER_ID": "ci-only-phone-number-id",
}


class DatabaseSettingsTests(SimpleTestCase):
    def run_python(self, extra_env: dict[str, str], code: str):
        env = os.environ.copy()
        env.pop("DATABASE_URL", None)
        env.pop("DATABASE_SSLMODE", None)
        env["DJANGO_SETTINGS_MODULE"] = "config.settings"
        env.update(extra_env)
        return subprocess.run(
            [sys.executable, "-c", code],
            env=env,
            capture_output=True,
            text=True,
            check=False,
        )

    def load_database(self, extra_env: dict[str, str]) -> dict:
        result = self.run_python(extra_env, PRINT_DATABASE)
        self.assertEqual(result.returncode, 0, result.stderr)
        return json.loads(result.stdout)

    def test_debug_without_database_url_uses_sqlite(self):
        database = self.load_database({"DJANGO_DEBUG": "1"})
        self.assertEqual(database["ENGINE"], "django.db.backends.sqlite3")
        self.assertTrue(str(database["NAME"]).endswith("db.sqlite3"))

    def test_production_without_database_url_does_not_start(self):
        result = self.run_python(PRODUCTION_ENV, PRINT_DATABASE)
        self.assertNotEqual(result.returncode, 0)
        combined = result.stdout + result.stderr
        self.assertIn("DATABASE_URL", combined)
        self.assertNotIn("sqlite3", combined)

    def test_production_postgres_requires_ssl_by_default(self):
        database = self.load_database(
            {
                **PRODUCTION_ENV,
                "DATABASE_URL": "postgres://farm:farm@db.example:5432/farm_assistant",
            }
        )
        self.assertEqual(database["ENGINE"], "django.db.backends.postgresql")
        self.assertEqual(database["OPTIONS"]["sslmode"], "require")

    def test_production_sslmode_from_url_can_require_verify_full(self):
        database = self.load_database(
            {
                **PRODUCTION_ENV,
                "DATABASE_URL": (
                    "postgres://farm:farm@db.example:5432/farm_assistant?sslmode=verify-full"
                ),
            }
        )
        self.assertEqual(database["OPTIONS"]["sslmode"], "verify-full")

    def test_production_sslmode_from_environment_can_require_verify_full(self):
        database = self.load_database(
            {
                **PRODUCTION_ENV,
                "DATABASE_URL": "postgres://farm:farm@db.example:5432/farm_assistant",
                "DATABASE_SSLMODE": "verify-full",
            }
        )
        self.assertEqual(database["OPTIONS"]["sslmode"], "verify-full")

    def test_production_rejects_sslmode_that_allows_plain_connections(self):
        cases = (
            {
                **PRODUCTION_ENV,
                "DATABASE_URL": (
                    "postgres://farm:farm@db.example:5432/farm_assistant?sslmode=disable"
                ),
            },
            {
                **PRODUCTION_ENV,
                "DATABASE_URL": (
                    "postgres://farm:farm@db.example:5432/farm_assistant?sslmode=prefer"
                ),
            },
            {
                **PRODUCTION_ENV,
                "DATABASE_URL": "postgres://farm:farm@db.example:5432/farm_assistant",
                "DATABASE_SSLMODE": "disable",
            },
            {
                **PRODUCTION_ENV,
                "DATABASE_URL": "postgres://farm:farm@db.example:5432/farm_assistant",
                "DATABASE_SSLMODE": "prefer",
            },
        )
        for extra_env in cases:
            with self.subTest(extra_env=extra_env):
                result = self.run_python(extra_env, PRINT_DATABASE)
                self.assertNotEqual(result.returncode, 0)
                combined = result.stdout + result.stderr
                self.assertIn("sslmode", combined)
                self.assertNotIn('"sslmode": "disable"', combined)
                self.assertNotIn('"sslmode": "prefer"', combined)

    def test_postgres_uses_the_queue_and_a_pool_sized_by_the_environment(self):
        database = self.load_database(
            {
                **PRODUCTION_ENV,
                "DATABASE_URL": "postgres://farm:farm@db.example:5432/farm_assistant",
                "DATABASE_POOL_SIZE": "7",
            }
        )
        self.assertEqual(database["OPTIONS"]["pool"]["max_size"], 7)

    def test_worker_without_postgres_says_how_to_fix_it(self):
        with (
            override_settings(MESSAGE_QUEUE=False),
            self.assertRaisesMessage(CommandError, "DATABASE_URL"),
        ):
            call_command("process_messages")

    def test_url_credentials_are_decoded(self):
        database = self.load_database(
            {
                "DJANGO_DEBUG": "1",
                "DATABASE_URL": (
                    "postgres://us%40er:p%40ss%3Aw%2Frd%25@db.example:5432/farm_assistant"
                ),
            }
        )
        self.assertEqual(database["USER"], "us@er")
        self.assertEqual(database["PASSWORD"], "p@ss:w/rd%")
        self.assertEqual(database["HOST"], "db.example")
        self.assertEqual(database["NAME"], "farm_assistant")
