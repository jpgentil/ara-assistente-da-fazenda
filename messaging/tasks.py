import logging

from django.apps import apps
from django.db import transaction
from django.utils import timezone
from procrastinate import JobContext, RetryStrategy
from procrastinate.contrib.django import app
from procrastinate.contrib.django.django_connector import DjangoConnector
from procrastinate.jobs import JobDeferrer
from procrastinate.manager import JobManager

from assistant import clock
from assistant.external import ExternalCalls, release_connection
from assistant.service import answer, give_up, receive
from messaging.adapters import WhatsAppAdapter
from messaging.models import InboundMessage
from messaging.types import AudioInput, InternalMessage

logger = logging.getLogger(__name__)

MAX_RETRIES = 4
RETRY = RetryStrategy(max_attempts=MAX_RETRIES, exponential_wait=3)


class ReplyNotSent(Exception):
    pass


def enqueue(task, lock: str, inbound_id: int) -> None:
    job = task.configure(lock=lock).job
    JobDeferrer(JobManager(DjangoConnector()), job).defer(inbound_id=inbound_id)


def enqueue_message(message: InternalMessage) -> None:
    with transaction.atomic():
        inbound, created = receive(message)
        if created:
            enqueue(process_message, f"message:{inbound.phone}", inbound.pk)


def enqueue_reply(inbound: InboundMessage) -> None:
    enqueue(send_reply, f"reply:{inbound.phone}", inbound.pk)


@app.task(name="process_message", queue="messages", retry=RETRY, pass_context=True)
def process_message(context: JobContext, inbound_id: int) -> None:
    if context.job.attempts > MAX_RETRIES:
        give_up(inbound_id, enqueue_reply)
        return
    inbound = InboundMessage.objects.get(pk=inbound_id)
    audio = AudioInput(external_id=inbound.audio_ref) if inbound.audio_ref else None
    try:
        answer(
            inbound_id,
            clock.farm_date(inbound.created_at),
            audio,
            ExternalCalls(retry_later=True),
            on_reply=enqueue_reply,
        )
    except Exception:
        if context.job.attempts >= MAX_RETRIES:
            give_up(inbound_id, enqueue_reply)
        raise


@app.task(name="send_reply", queue="replies", priority=1, retry=RETRY)
def send_reply(inbound_id: int) -> None:
    inbound = InboundMessage.objects.get(pk=inbound_id)
    release_connection()
    if not WhatsAppAdapter.send_text(inbound.phone, inbound.reply_text):
        raise ReplyNotSent(f"inbound_id={inbound_id}")


@app.periodic(cron="* * * * *")
@app.task(
    name="recover_stalled_jobs",
    queue="maintenance",
    priority=2,
    queueing_lock="recover_stalled_jobs",
)
async def recover_stalled_jobs(timestamp: int) -> None:
    for job in await app.job_manager.get_stalled_jobs():
        logger.warning("Recovering stalled job id=%s task=%s", job.id, job.task_name)
        await app.job_manager.retry_job(job)


@app.periodic(cron="* * * * *")
@app.task(name="report_waiting", queue="maintenance", priority=2, queueing_lock="report_waiting")
def report_waiting(timestamp: int) -> None:
    jobs = apps.get_model("procrastinate", "ProcrastinateJob").objects
    for queue in ("messages", "replies"):
        waiting = jobs.filter(queue_name=queue, status__in=["todo", "doing"])
        oldest = waiting.order_by("id").values_list("args__inbound_id", flat=True).first()
        received = InboundMessage.objects.filter(pk=oldest).values_list("created_at", flat=True)
        seconds = (timezone.now() - received[0]).total_seconds() if received else 0
        logger.info("Waiting queue=%s jobs=%s oldest_seconds=%.0f", queue, waiting.count(), seconds)
