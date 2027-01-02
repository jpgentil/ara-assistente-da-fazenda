import json
import urllib.error
import urllib.request
from datetime import date

from django.conf import settings

from assistant.http import urlopen_https
from assistant.records import FIELD_KINDS, RECORDS, UNKNOWN_INTENT
from extraction.base import Extractor
from extraction.schema import (
    Extraction,
    ExtractionError,
    ExtractionUnavailable,
    validate_extraction,
)

INTENT_OPTIONS = " | ".join(f'"{intent}"' for intent in (*RECORDS, UNKNOWN_INTENT))
SYSTEM_PROMPT = f"""Você extrai dados de mensagens de fazendeiros.
Responda só com JSON neste formato:
{{
  "intent": {INTENT_OPTIONS},
  "confidence": "high" | "low",
  "fields": {{}},
  "missing": [],
  "uncertain": []
}}
Campos permitidos: {", ".join(FIELD_KINDS)}.
Datas em YYYY-MM-DD. Não invente valor, data, lote, peso, produto ou quantidade.
Se um dado não estiver na mensagem, omita o campo.
Na despesa, o lote é opcional. Se a mensagem não citar lote, omita lot_code.
Se a correção disser que não é de lote, que é despesa geral ou que é sem lote, omita lot_code.
Numa correção que cita lote negado e lote novo, como "não é do lote 1, é do lote 2",
lot_code é o lote afirmado, nunca o lote negado.
Se a correção negar um lote e não afirmar outro, sem lote afirmado, omita lot_code.
hoje e ontem podem ser resolvidos com a data informada.
Pesagem, vacina aplicada e compra já aconteceram: "31/12" sem ano é o 31/12 mais recente,
nunca uma data depois de hoje.
"vence dia 10" é o próximo dia 10 a partir de hoje, inclusive hoje.
"daqui a 30 dias" só vira next_dose_on se a data da aplicação estiver clara.
"""


class OpenAIExtractor(Extractor):
    def extract(self, text: str, today: date, lots: list[dict]) -> Extraction:
        if not settings.OPENAI_API_KEY:
            raise ExtractionError("OPENAI_API_KEY is not set")

        user_prompt = {
            "today": today.isoformat(),
            "lots": lots,
            "message": text,
        }
        body = json.dumps(
            {
                "model": settings.OPENAI_MODEL,
                "temperature": 0,
                "response_format": {"type": "json_object"},
                "messages": [
                    {"role": "system", "content": SYSTEM_PROMPT},
                    {"role": "user", "content": json.dumps(user_prompt, ensure_ascii=False)},
                ],
            }
        ).encode("utf-8")
        request = urllib.request.Request(
            f"{settings.OPENAI_BASE_URL.rstrip('/')}/chat/completions",
            data=body,
            method="POST",
            headers={
                "Authorization": f"Bearer {settings.OPENAI_API_KEY}",
                "Content-Type": "application/json",
            },
        )
        try:
            with urlopen_https(request, timeout=45) as response:
                payload = json.loads(response.read().decode("utf-8"))
            content = payload["choices"][0]["message"]["content"]
            parsed = json.loads(content)
        except (urllib.error.URLError, TimeoutError) as exc:
            raise ExtractionUnavailable("extraction provider is unavailable") from exc
        except (
            KeyError,
            IndexError,
            ValueError,
            json.JSONDecodeError,
        ) as exc:
            raise ExtractionError("extraction request failed") from exc
        return validate_extraction(parsed, today)
