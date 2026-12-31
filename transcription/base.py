from messaging.types import AudioInput


class TranscriptionError(Exception):
    pass


class Transcriber:
    def transcribe(self, audio: AudioInput) -> str:
        raise NotImplementedError
