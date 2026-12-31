from messaging.types import AudioInput
from transcription.base import Transcriber, TranscriptionError

FIXTURES = {
    "audio-weighing": "Pesei o lote 1 hoje, deu média de 412 quilos",
    "audio-expense": "Comprei 20 sacos de sal, 1.900 reais, vence dia 10",
    "audio-vaccine": "Vacinei o lote 1 ontem contra clostridiose, reforço daqui a 30 dias",
}


class FakeTranscriber(Transcriber):
    def transcribe(self, audio: AudioInput) -> str:
        if audio.transcript_hint.strip():
            return audio.transcript_hint.strip()
        if audio.external_id in FIXTURES:
            return FIXTURES[audio.external_id]
        raise TranscriptionError("fake transcriber has no transcript for this audio")
