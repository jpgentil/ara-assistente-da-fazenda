import json
from datetime import date
from unittest.mock import patch

from django.test import SimpleTestCase, override_settings

from extraction.factory import get_extractor
from extraction.fake import FakeExtractor
from extraction.openai_provider import OpenAIExtractor
from extraction.schema import ExtractionError
from transcription.base import TranscriptionError
from transcription.factory import get_transcriber
from transcription.fake import FakeTranscriber
from transcription.whisper import WhisperTranscriber
from messaging.types import AudioInput


class ProviderFactoryTests(SimpleTestCase):
    def test_default_providers_are_the_fake_ones(self):
        self.assertIsInstance(get_extractor(), FakeExtractor)
        self.assertIsInstance(get_transcriber(), FakeTranscriber)

    @override_settings(EXTRACTION_PROVIDER="openai", TRANSCRIPTION_PROVIDER="whisper")
    def test_provider_names_select_the_real_clients(self):
        self.assertIsInstance(get_extractor(), OpenAIExtractor)
        self.assertIsInstance(get_transcriber(), WhisperTranscriber)


class OpenAIExtractorTests(SimpleTestCase):
    @override_settings(OPENAI_API_KEY="")
    def test_missing_key_fails_before_any_request(self):
        with self.assertRaises(ExtractionError):
            OpenAIExtractor().extract("pesei", date(2026, 12, 30), [])

    @override_settings(
        OPENAI_API_KEY="test-key",
        OPENAI_BASE_URL="https://example.test/v1",
        OPENAI_MODEL="test-model",
    )
    def test_validated_json_from_the_provider_is_returned(self):
        body = {
            "choices": [
                {
                    "message": {
                        "content": json.dumps(
                            {
                                "intent": "weighing",
                                "confidence": "high",
                                "fields": {"lot_code": 1, "avg_weight_kg": 412},
                            }
                        )
                    }
                }
            ]
        }

        class FakeResponse:
            def read(self):
                return json.dumps(body).encode("utf-8")

            def __enter__(self):
                return self

            def __exit__(self, *args):
                return False

        with patch("extraction.openai_provider.urllib.request.urlopen", return_value=FakeResponse()):
            result = OpenAIExtractor().extract(
                "Pesei o lote 1, média 412",
                date(2026, 12, 30),
                [{"code": 1, "name": "Lote 1"}],
            )
        self.assertEqual(result.fields["avg_weight_kg"], "412")
        self.assertNotIn("heads_weighed", result.fields)


class WhisperTranscriberTests(SimpleTestCase):
    @override_settings(WHISPER_API_KEY="")
    def test_missing_key_fails(self):
        with self.assertRaises(TranscriptionError):
            WhisperTranscriber().transcribe(AudioInput(content_base64="YQ=="))

    @override_settings(WHISPER_API_KEY="test-key")
    def test_missing_audio_content_fails(self):
        with self.assertRaises(TranscriptionError):
            WhisperTranscriber().transcribe(AudioInput(external_id="media-1"))
