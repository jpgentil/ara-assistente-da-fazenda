from assistant.http import ProviderUnavailable
from messaging.types import AudioInput


class TranscriptionError(Exception):
    pass


class TranscriptionUnavailable(TranscriptionError, ProviderUnavailable):
    pass


class Transcriber:
    def transcribe(self, audio: AudioInput) -> str:
        raise NotImplementedError
