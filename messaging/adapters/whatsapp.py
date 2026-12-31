"""Official WhatsApp Cloud API adapter.

Phase 1 only translates Meta payloads into the internal message format.
Sending replies through Meta is left for the official API hookup.
"""

from messaging.types import AudioInput, InternalMessage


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
    def send_text(phone: str, text: str) -> None:
        """Placeholder until the official API credentials are wired."""
        return None
