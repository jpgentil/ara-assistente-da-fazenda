from django.conf import settings

from transcription.base import Transcriber
from transcription.fake import FakeTranscriber
from transcription.whisper import WhisperTranscriber


def get_transcriber() -> Transcriber:
    if settings.TRANSCRIPTION_PROVIDER == "whisper":
        return WhisperTranscriber()
    return FakeTranscriber()
