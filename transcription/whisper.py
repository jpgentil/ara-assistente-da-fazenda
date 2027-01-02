import base64
import json
import urllib.error
import urllib.request

from django.conf import settings

from assistant.http import urlopen_https
from messaging.types import AudioInput
from transcription.base import Transcriber, TranscriptionError, TranscriptionUnavailable


class WhisperTranscriber(Transcriber):
    def transcribe(self, audio: AudioInput) -> str:
        if not settings.WHISPER_API_KEY:
            raise TranscriptionError("WHISPER_API_KEY is not set")
        if not audio.content_base64:
            raise TranscriptionError("audio content is missing")

        boundary = "----farmassistant"
        filename = "audio.ogg"
        content = base64.b64decode(audio.content_base64)
        body = (
            (
                f"--{boundary}\r\n"
                f'Content-Disposition: form-data; name="model"\r\n\r\n'
                f"{settings.WHISPER_MODEL}\r\n"
                f"--{boundary}\r\n"
                f'Content-Disposition: form-data; name="file"; filename="{filename}"\r\n'
                f"Content-Type: {audio.mime_type or 'application/octet-stream'}\r\n\r\n"
            ).encode()
            + content
            + f"\r\n--{boundary}--\r\n".encode()
        )

        request = urllib.request.Request(
            f"{settings.WHISPER_BASE_URL.rstrip('/')}/audio/transcriptions",
            data=body,
            method="POST",
            headers={
                "Authorization": f"Bearer {settings.WHISPER_API_KEY}",
                "Content-Type": f"multipart/form-data; boundary={boundary}",
            },
        )
        try:
            with urlopen_https(request, timeout=60) as response:
                payload = json.loads(response.read().decode("utf-8"))
        except (urllib.error.URLError, TimeoutError) as exc:
            raise TranscriptionUnavailable("transcription provider is unavailable") from exc
        except (
            ValueError,
            json.JSONDecodeError,
        ) as exc:
            raise TranscriptionError("transcription request failed") from exc

        text = str(payload.get("text") or "").strip()
        if not text:
            raise TranscriptionError("empty transcription")
        return text
