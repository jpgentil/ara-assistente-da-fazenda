from django.conf import settings
from django.db import connection

from messaging.worker import run_worker


def empty_queue() -> None:
    if settings.MESSAGE_QUEUE:
        with connection.cursor() as cursor:
            cursor.execute("TRUNCATE procrastinate_jobs, procrastinate_workers CASCADE")


def jobs_to_do() -> int:
    with connection.cursor() as cursor:
        cursor.execute(
            "SELECT count(*) FROM procrastinate_jobs"
            " WHERE status = 'todo' AND coalesce(scheduled_at, now()) <= now()"
        )
        return cursor.fetchone()[0]


def work_the_queue(concurrency: int = 1) -> None:
    for _ in range(20):
        if not settings.MESSAGE_QUEUE or not jobs_to_do():
            return
        run_worker(concurrency, wait=False)
    raise AssertionError("The queue did not empty.")
