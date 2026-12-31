from django.test import SimpleTestCase

from messaging.types import AudioInput
from transcription.base import TranscriptionError
from transcription.fake import FakeTranscriber


class FakeTranscriberTests(SimpleTestCase):
    def setUp(self):
        self.transcriber = FakeTranscriber()

    def test_known_fixture_ids(self):
        text = self.transcriber.transcribe(AudioInput(external_id="audio-weighing"))
        self.assertIn("412", text)

    def test_transcript_hint_wins(self):
        text = self.transcriber.transcribe(
            AudioInput(external_id="audio-weighing", transcript_hint="  texto do simulador  ")
        )
        self.assertEqual(text, "texto do simulador")

    def test_unknown_audio_fails_instead_of_inventing_text(self):
        with self.assertRaises(TranscriptionError):
            self.transcriber.transcribe(AudioInput(external_id="missing"))
