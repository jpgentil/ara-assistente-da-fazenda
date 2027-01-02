import json
from datetime import date
from unittest.mock import patch

from django.test import SimpleTestCase, override_settings

from extraction.factory import get_extractor
from extraction.fake import FakeExtractor
from extraction.openai_provider import OpenAIExtractor
from extraction.schema import ExtractionError
from messaging.types import AudioInput
from transcription.base import TranscriptionError
from transcription.factory import get_transcriber
from transcription.fake import FakeTranscriber
from transcription.whisper import WhisperTranscriber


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

        with patch("extraction.openai_provider.urlopen_https", return_value=FakeResponse()):
            result = OpenAIExtractor().extract(
                "Pesei o lote 1, média 412",
                date(2026, 12, 30),
                [{"code": 1, "name": "Lote 1"}],
            )
        self.assertEqual(result.fields["avg_weight_kg"], "412")
        self.assertNotIn("heads_weighed", result.fields)

    @override_settings(
        OPENAI_API_KEY="test-key",
        OPENAI_BASE_URL="https://example.test/v1",
        OPENAI_MODEL="test-model",
    )
    def test_prompt_uses_affirmed_lot_and_omits_lot_when_none_is_affirmed(self):
        captured = {}
        body = {
            "choices": [
                {
                    "message": {
                        "content": json.dumps(
                            {
                                "intent": "expense",
                                "confidence": "high",
                                "fields": {"lot_code": 2},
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

        def fake_urlopen(request, timeout=45):
            captured["payload"] = json.loads(request.data.decode("utf-8"))
            return FakeResponse()

        with patch("extraction.openai_provider.urlopen_https", side_effect=fake_urlopen):
            OpenAIExtractor().extract(
                "não é do lote 1, é do lote 2",
                date(2026, 12, 30),
                [{"code": 1, "name": "Lote 1"}, {"code": 2, "name": "Lote 2"}],
            )
        prompt = captured["payload"]["messages"][0]["content"]
        self.assertIn("não é do lote 1, é do lote 2", prompt)
        self.assertIn("lote afirmado", prompt)
        self.assertIn("nunca o lote negado", prompt)
        self.assertIn("sem lote afirmado", prompt)
        self.assertIn("omita lot_code", prompt)
        self.assertIn("handling", prompt)
        self.assertIn("kind", prompt)
        self.assertIn("done_on", prompt)
        self.assertIn("pasture", prompt)
        self.assertIn("pasture_name", prompt)
        self.assertIn("work_kind", prompt)
        self.assertIn("worked_on", prompt)
        self.assertIn("planting", prompt)
        self.assertIn("harvest", prompt)
        self.assertIn("plot_name", prompt)
        self.assertIn("area_ha", prompt)
        self.assertIn("planted_on", prompt)
        self.assertIn("harvested_on", prompt)


class WhisperTranscriberTests(SimpleTestCase):
    @override_settings(WHISPER_API_KEY="")
    def test_missing_key_fails(self):
        with self.assertRaises(TranscriptionError):
            WhisperTranscriber().transcribe(AudioInput(content_base64="YQ=="))

    @override_settings(WHISPER_API_KEY="test-key")
    def test_missing_audio_content_fails(self):
        with self.assertRaises(TranscriptionError):
            WhisperTranscriber().transcribe(AudioInput(external_id="media-1"))
