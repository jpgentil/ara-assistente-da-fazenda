import json
import urllib.error
import urllib.request
from datetime import date

from django.conf import settings

from assistant.http import urlopen_https
from extraction.base import Extractor
from extraction.schema import Extraction, ExtractionError, validate_extraction

SYSTEM_PROMPT = """Você extrai dados de mensagens de fazendeiros.
Responda só com JSON neste formato:
{
  "intent": "weighing" | "vaccination" | "handling" | "pasture"
    | "planting" | "harvest" | "expense" | "unknown",
  "confidence": "high" | "low",
  "fields": {},
  "missing": [],
  "uncertain": []
}
Campos permitidos: lot_code, weighed_on, avg_weight_kg, heads_weighed,
product, applied_on, next_dose_on, kind, done_on, pasture_name, work_kind, worked_on,
crop, plot_name, area_ha, planted_on, variety, harvested_on,
category, amount, spent_on, due_on, paid.
Datas em YYYY-MM-DD. Não invente valor, data, lote, peso, produto, manejo,
pasto, cultura, talhão, área ou quantidade.
Se um dado não estiver na mensagem, omita o campo.
No plantio, area_ha é a área em hectares. Se a unidade não for dita, use hectare.
variety só entra se a mensagem disser a variedade.
plot_name é o talhão citado. Talhão não é lote de gado.
No manejo, kind é o tipo dito, como vermifugação, castração, desmama, marcação ou troca de pasto.
Se a mensagem só disser manejo, sem o tipo, omita kind.
No pasto, work_kind é entrada, saída, roçagem, adubação ou reforma.
pasture_name é o piquete ou pasto citado. Se não citar, omita pasture_name.
Na entrada e na saída o lote é obrigatório. Na roçagem, adubação e reforma o lote é opcional.
Na despesa, o lote é opcional. Se a mensagem não citar lote, omita lot_code.
Se a correção disser que não é de lote, que é despesa geral ou que é sem lote, omita lot_code.
Numa correção que cita lote negado e lote novo, como "não é do lote 1, é do lote 2",
lot_code é o lote afirmado, nunca o lote negado.
Se a correção negar um lote e não afirmar outro, sem lote afirmado, omita lot_code.
hoje e ontem podem ser resolvidos com a data informada.
"vence dia 10" é o próximo dia 10 a partir de hoje, inclusive hoje.
"daqui a 30 dias" só vira next_dose_on se a data da aplicação estiver clara.
"""


class OpenAIExtractor(Extractor):
    def extract(
        self, text: str, today: date, lots: list[dict], pastures: list[dict] | None = None
    ) -> Extraction:
        if not settings.OPENAI_API_KEY:
            raise ExtractionError("OPENAI_API_KEY is not set")

        user_prompt = {
            "today": today.isoformat(),
            "lots": lots,
            "pastures": pastures or [],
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
        except (
            urllib.error.URLError,
            TimeoutError,
            KeyError,
            IndexError,
            ValueError,
            json.JSONDecodeError,
        ) as exc:
            raise ExtractionError("extraction request failed") from exc
        return validate_extraction(parsed)
