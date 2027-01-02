import logging

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError

from messaging.worker import run_worker


class Command(BaseCommand):
    help = "Process queued messages and send the replies."

    def add_arguments(self, parser):
        parser.add_argument("--concurrency", type=int, default=settings.WORKER_CONCURRENCY)
        parser.add_argument("--queues", nargs="+", choices=["messages", "replies", "maintenance"])

    def handle(self, *args, **options):
        if not settings.MESSAGE_QUEUE:
            raise CommandError("The queue needs PostgreSQL. Fix: set DATABASE_URL.")
        logging.basicConfig(level=logging.INFO)
        run_worker(options["concurrency"], options["queues"])
