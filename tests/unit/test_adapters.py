from django.test import SimpleTestCase

from messaging.adapters import InternalAdapter, WhatsAppAdapter


class InternalAdapterTests(SimpleTestCase):
    def test_parses_text_and_audio(self):
        message = InternalAdapter.parse(
            {
                "external_id": "msg-1",
                "from_phone": "5595991000001",
                "text": "  Pesei o lote 1  ",
            }
        )
        self.assertEqual(message.external_id, "msg-1")
        self.assertEqual(message.text, "Pesei o lote 1")
        self.assertIsNone(message.audio)

        audio = InternalAdapter.parse(
            {
                "external_id": "msg-2",
                "phone": "5595991000001",
                "audio": {"id": "audio-vaccine", "mime_type": "audio/ogg"},
            }
        )
        self.assertEqual(audio.audio.external_id, "audio-vaccine")
        self.assertEqual(audio.text, "")

    def test_rejects_missing_identity(self):
        with self.assertRaises(ValueError):
            InternalAdapter.parse({"text": "oi"})


class WhatsAppAdapterTests(SimpleTestCase):
    def test_maps_text_and_audio_messages(self):
        payload = {
            "entry": [
                {
                    "changes": [
                        {
                            "value": {
                                "messages": [
                                    {
                                        "id": "wamid.text",
                                        "from": "5595991000001",
                                        "type": "text",
                                        "text": {"body": "Vacinei o lote 1"},
                                    },
                                    {
                                        "id": "wamid.audio",
                                        "from": "5595991000001",
                                        "type": "audio",
                                        "audio": {"id": "media-1", "mime_type": "audio/ogg"},
                                    },
                                    {
                                        "id": "wamid.image",
                                        "from": "5595991000001",
                                        "type": "image",
                                    },
                                ]
                            }
                        }
                    ]
                }
            ]
        }
        messages = WhatsAppAdapter.parse_messages(payload)
        self.assertEqual([item.external_id for item in messages], ["wamid.text", "wamid.audio"])
        self.assertEqual(messages[0].text, "Vacinei o lote 1")
        self.assertEqual(messages[1].audio.external_id, "media-1")

    def test_status_payload_has_no_messages(self):
        payload = {"entry": [{"changes": [{"value": {"statuses": [{"id": "wamid.1"}]}}]}]}
        self.assertEqual(WhatsAppAdapter.parse_messages(payload), [])
