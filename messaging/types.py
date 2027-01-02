from dataclasses import dataclass, field


@dataclass(frozen=True)
class AudioInput:
    external_id: str = ""
    mime_type: str = ""
    transcript_hint: str = ""
    content_base64: str = ""


@dataclass
class InternalMessage:
    external_id: str
    phone: str
    text: str = ""
    audio: AudioInput | None = None
    raw: dict = field(default_factory=dict)
