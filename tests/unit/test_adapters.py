import json
from io import BytesIO
from unittest.mock import patch
from urllib.error import HTTPError, URLError

from django.test import SimpleTestCase, override_settings

from messaging.adapters import InternalAdapter, WhatsAppAdapter

ACCESS_TOKEN = "secret-access-token-xyz"
PHONE_NUMBER_ID = "106540352242922"
GRAPH_VERSION = "v27.0"
SEND_PHONE = "5595991000001"
REPLY_TEXT = "Salvei a pesagem do lote secreto."
MESSAGE_ID = "wamid.sent.1"


class FakeGraphResponse:
    def __init__(self, payload: dict, status: int = 200):
        self.payload = payload
        self.status = status

    def read(self):
        return json.dumps(self.payload).encode("utf-8")

    def getcode(self):
        return self.status

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False


def graph_success(message_id: str = MESSAGE_ID) -> FakeGraphResponse:
    return FakeGraphResponse(
        {
            "messaging_product": "whatsapp",
            "messages": [{"id": message_id}],
        }
    )


def graph_http_error(code: int) -> HTTPError:
    return HTTPError(
        url=f"https://graph.facebook.com/{GRAPH_VERSION}/{PHONE_NUMBER_ID}/messages",
        code=code,
        msg="error",
        hdrs=None,
        fp=BytesIO(b'{"error":{"message":"failed"}}'),
    )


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


@override_settings(
    WHATSAPP_ACCESS_TOKEN=ACCESS_TOKEN,
    WHATSAPP_PHONE_NUMBER_ID=PHONE_NUMBER_ID,
    WHATSAPP_GRAPH_VERSION=GRAPH_VERSION,
)
class WhatsAppSendTextTests(SimpleTestCase):
    def send(self, phone: str = SEND_PHONE, text: str = REPLY_TEXT):
        WhatsAppAdapter.send_text(phone, text)

    def test_posts_text_to_the_cloud_api(self):
        with patch(
            "messaging.adapters.whatsapp.urlopen_https",
            return_value=graph_success(),
        ) as mocked:
            self.send()

        mocked.assert_called_once()
        request = mocked.call_args.args[0]
        timeout = mocked.call_args.kwargs["timeout"]
        self.assertEqual(
            request.full_url,
            f"https://graph.facebook.com/{GRAPH_VERSION}/{PHONE_NUMBER_ID}/messages",
        )
        self.assertEqual(request.get_method(), "POST")
        self.assertEqual(request.get_header("Authorization"), f"Bearer {ACCESS_TOKEN}")
        self.assertEqual(request.get_header("Content-type"), "application/json")
        payload = json.loads(request.data.decode("utf-8"))
        self.assertEqual(payload["messaging_product"], "whatsapp")
        self.assertEqual(payload["to"], SEND_PHONE)
        self.assertEqual(payload["type"], "text")
        self.assertEqual(payload["text"]["body"], REPLY_TEXT)
        self.assertGreaterEqual(timeout, 5)
        self.assertLessEqual(timeout, 10)

    def test_success_logs_status_and_message_id_without_token_or_text(self):
        with (
            patch(
                "messaging.adapters.whatsapp.urlopen_https",
                return_value=graph_success(),
            ),
            self.assertLogs("messaging.adapters.whatsapp", level="INFO") as captured,
        ):
            self.send()

        combined = "\n".join(captured.output)
        self.assertIn("200", combined)
        self.assertIn(MESSAGE_ID, combined)
        self.assertNotIn(ACCESS_TOKEN, combined)
        self.assertNotIn(REPLY_TEXT, combined)
        self.assertNotIn("lote secreto", combined)

    def test_client_error_is_not_retried(self):
        with patch(
            "messaging.adapters.whatsapp.urlopen_https",
            side_effect=graph_http_error(400),
        ) as mocked:
            self.send()
        self.assertEqual(mocked.call_count, 1)

    def test_server_error_retries_once(self):
        with patch(
            "messaging.adapters.whatsapp.urlopen_https",
            side_effect=[graph_http_error(503), graph_success()],
        ) as mocked:
            self.send()
        self.assertEqual(mocked.call_count, 2)

    def test_timeout_retries_once(self):
        with patch(
            "messaging.adapters.whatsapp.urlopen_https",
            side_effect=[TimeoutError("timed out"), graph_success()],
        ) as mocked:
            self.send()
        self.assertEqual(mocked.call_count, 2)

    def test_network_error_retries_once(self):
        with patch(
            "messaging.adapters.whatsapp.urlopen_https",
            side_effect=[URLError("temporary failure"), graph_success()],
        ) as mocked:
            self.send()
        self.assertEqual(mocked.call_count, 2)

    def test_failed_send_does_not_raise(self):
        with patch(
            "messaging.adapters.whatsapp.urlopen_https",
            side_effect=graph_http_error(500),
        ):
            self.send()

    @override_settings(WHATSAPP_ACCESS_TOKEN="", WHATSAPP_PHONE_NUMBER_ID="")
    def test_missing_credentials_skip_the_network(self):
        with patch("messaging.adapters.whatsapp.urlopen_https") as mocked:
            self.send()
        mocked.assert_not_called()
