import contextlib
import json
import logging
import urllib.error
import urllib.request

from django.conf import settings

from assistant.http import urlopen_https
from messaging.types import AudioInput, InternalMessage

logger = logging.getLogger(__name__)

SEND_TIMEOUT_SECONDS = 8
MAX_TEXT_LENGTH = 4096


class WhatsAppAdapter:
    @staticmethod
    def parse_messages(payload: dict) -> list[InternalMessage]:
        messages = []
        for entry in payload.get("entry") or []:
            for change in entry.get("changes") or []:
                value = change.get("value") or {}
                for item in value.get("messages") or []:
                    parsed = WhatsAppAdapter._parse_one(item)
                    if parsed is not None:
                        messages.append(parsed)
        return messages

    @staticmethod
    def _parse_one(item: dict) -> InternalMessage | None:
        external_id = str(item.get("id") or "").strip()
        phone = str(item.get("from") or "").strip()
        if not external_id or not phone:
            return None

        kind = item.get("type")
        text = ""
        audio = None
        if kind == "text":
            text = str((item.get("text") or {}).get("body") or "").strip()
        elif kind == "audio":
            audio_data = item.get("audio") or {}
            audio = AudioInput(
                external_id=str(audio_data.get("id") or ""),
                mime_type=str(audio_data.get("mime_type") or ""),
            )
        else:
            return None

        return InternalMessage(
            external_id=external_id,
            phone=phone,
            text=text,
            audio=audio,
            raw=item,
        )

    @staticmethod
    def send_text(phone: str, text: str) -> bool:
        token = str(getattr(settings, "WHATSAPP_ACCESS_TOKEN", "") or "").strip()
        phone_number_id = str(getattr(settings, "WHATSAPP_PHONE_NUMBER_ID", "") or "").strip()
        version = str(getattr(settings, "WHATSAPP_GRAPH_VERSION", "") or "v27.0").strip() or "v27.0"
        recipient = str(phone or "").strip()
        body_text = str(text or "").strip()
        if not token or not phone_number_id or not recipient or not body_text:
            return True

        payload = json.dumps(
            {
                "messaging_product": "whatsapp",
                "recipient_type": "individual",
                "to": recipient,
                "type": "text",
                "text": {"body": body_text[:MAX_TEXT_LENGTH]},
            }
        ).encode("utf-8")
        request = urllib.request.Request(
            f"https://graph.facebook.com/{version}/{phone_number_id}/messages",
            data=payload,
            method="POST",
            headers={
                "Authorization": f"Bearer {token}",
                "Content-Type": "application/json",
            },
        )

        for attempt in range(2):
            try:
                with urlopen_https(request, timeout=SEND_TIMEOUT_SECONDS) as response:
                    status = getattr(response, "status", None) or response.getcode()
                    raw = response.read().decode("utf-8") or "{}"
                message_id = WhatsAppAdapter._message_id(raw)
                logger.info("WhatsApp send status=%s message_id=%s", status, message_id)
                return True
            except urllib.error.HTTPError as exc:
                status = exc.code
                with contextlib.suppress(OSError):
                    exc.close()
                if 400 <= status < 500:
                    logger.warning("WhatsApp send status=%s message_id=", status)
                    return status != 429
                if attempt == 0 and 500 <= status <= 599:
                    continue
                logger.warning("WhatsApp send status=%s message_id=", status)
                return False
            except (TimeoutError, urllib.error.URLError, OSError):
                if attempt == 0:
                    continue
                logger.warning("WhatsApp send status=timeout message_id=")
                return False
            except (ValueError, json.JSONDecodeError, TypeError, KeyError):
                logger.warning("WhatsApp send status=invalid message_id=")
                return True
        return False

    @staticmethod
    def _message_id(raw: str) -> str:
        try:
            payload = json.loads(raw)
        except json.JSONDecodeError:
            return ""
        messages = payload.get("messages") or []
        if not messages:
            return ""
        return str((messages[0] or {}).get("id") or "")
