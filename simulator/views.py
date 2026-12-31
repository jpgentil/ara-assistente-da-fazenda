import json
import uuid

from django.http import JsonResponse
from django.shortcuts import render
from django.views.decorators.http import require_GET, require_POST

from assistant.service import handle_inbound
from messaging.adapters import InternalAdapter


@require_GET
def chat_page(request):
    return render(request, "simulator/chat.html")


@require_POST
def send_message(request):
    try:
        payload = json.loads(request.body.decode("utf-8") or "{}")
    except json.JSONDecodeError:
        return JsonResponse({"error": "invalid payload"}, status=400)

    text = str(payload.get("text") or "").strip()
    phone = str(payload.get("phone") or "").strip()
    as_audio = bool(payload.get("as_audio"))
    if not phone or not text:
        return JsonResponse({"error": "phone and text are required"}, status=400)

    body = {
        "external_id": str(payload.get("external_id") or uuid.uuid4()),
        "from_phone": phone,
    }
    if as_audio:
        body["audio"] = {
            "id": f"sim-{body['external_id']}",
            "mime_type": "audio/ogg",
            "transcript_hint": text,
        }
    else:
        body["text"] = text

    reply = handle_inbound(InternalAdapter.parse(body))
    return JsonResponse({"reply": reply, "external_id": body["external_id"]})
