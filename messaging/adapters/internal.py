from messaging.types import AudioInput, InternalMessage


class InternalAdapter:
    """Parse the assistant's own webhook payload."""

    @staticmethod
    def parse(payload: dict) -> InternalMessage:
        external_id = str(payload.get("external_id") or "").strip()
        phone = str(payload.get("from_phone") or payload.get("phone") or "").strip()
        if not external_id or not phone:
            raise ValueError("external_id and from_phone are required")

        audio = None
        audio_payload = payload.get("audio")
        if isinstance(audio_payload, dict):
            audio = AudioInput(
                external_id=str(audio_payload.get("id") or ""),
                mime_type=str(audio_payload.get("mime_type") or ""),
                transcript_hint=str(audio_payload.get("transcript_hint") or ""),
                content_base64=str(audio_payload.get("content_base64") or ""),
            )

        return InternalMessage(
            external_id=external_id,
            phone=phone,
            text=str(payload.get("text") or "").strip(),
            audio=audio,
            raw=payload,
        )
