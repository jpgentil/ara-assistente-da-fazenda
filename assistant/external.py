import logging
from dataclasses import dataclass
from datetime import date
from time import perf_counter

from django.db import connection

from assistant.http import ProviderUnavailable
from extraction.factory import get_extractor
from extraction.schema import Extraction, ExtractionError
from messaging.types import AudioInput
from transcription.base import TranscriptionError
from transcription.factory import get_transcriber

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class Transcribe:
    audio: AudioInput

    def run(self) -> str:
        return get_transcriber().transcribe(self.audio)


@dataclass(frozen=True)
class Extract:
    text: str
    today: date
    lots: tuple[tuple[int, str], ...]

    def run(self) -> Extraction:
        lots = [{"code": code, "name": name} for code, name in self.lots]
        return get_extractor().extract(self.text, self.today, lots)


class ExternalCallNeeded(Exception):
    def __init__(self, call: Transcribe | Extract):
        super().__init__(type(call).__name__)
        self.call = call


class ExternalCalls:
    def __init__(self, retry_later: bool = False):
        self.retry_later = retry_later
        self.outcomes: dict = {}

    def result(self, call: Transcribe | Extract):
        if call not in self.outcomes:
            raise ExternalCallNeeded(call)
        outcome = self.outcomes[call]
        if isinstance(outcome, Exception):
            raise outcome
        return outcome

    def make(self, call: Transcribe | Extract) -> None:
        release_connection()
        started = perf_counter()
        try:
            self.outcomes[call] = call.run()
        except (TranscriptionError, ExtractionError) as error:
            if self.retry_later and isinstance(error, ProviderUnavailable):
                raise
            self.outcomes[call] = error
        finally:
            logger.info("%s seconds=%.3f", type(call).__name__, perf_counter() - started)


def release_connection() -> None:
    if not connection.in_atomic_block:
        connection.close()
