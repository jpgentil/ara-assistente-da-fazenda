import hmac
import json

from django.conf import settings
from django.http import HttpResponse, JsonResponse
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_http_methods, require_POST

from assistant.service import handle_inbound
from messaging.adapters import InternalAdapter, WhatsAppAdapter


def _unauthorized():
    return JsonResponse({"error": "unauthorized"}, status=401)


def _tokens_match(provided: str, expected: str) -> bool:
    if not expected:
        return False
    return hmac.compare_digest(provided.encode("utf-8"), expected.encode("utf-8"))


def _check_token(request) -> bool:
    expected = settings.WEBHOOK_TOKEN
    if not expected:
        return True
    provided = request.headers.get("X-Webhook-Token") or ""
    return _tokens_match(provided, expected)


@csrf_exempt
@require_POST
def internal_webhook(request):
    if not _check_token(request):
        return _unauthorized()
    try:
        payload = json.loads(request.body.decode("utf-8") or "{}")
        message = InternalAdapter.parse(payload)
    except (ValueError, json.JSONDecodeError):
        return JsonResponse({"error": "invalid payload"}, status=400)

    reply = handle_inbound(message)
    return JsonResponse({"reply": reply})


@csrf_exempt
@require_http_methods(["GET", "POST"])
def whatsapp_webhook(request):
    if request.method == "GET":
        mode = request.GET.get("hub.mode")
        token = request.GET.get("hub.verify_token") or ""
        challenge = request.GET.get("hub.challenge", "")
        expected = settings.WHATSAPP_VERIFY_TOKEN
        if mode == "subscribe" and _tokens_match(token, expected):
            return HttpResponse(challenge, content_type="text/plain")
        return HttpResponse("forbidden", status=403)

    try:
        payload = json.loads(request.body.decode("utf-8") or "{}")
    except json.JSONDecodeError:
        return JsonResponse({"error": "invalid payload"}, status=400)

    replies = []
    for message in WhatsAppAdapter.parse_messages(payload):
        reply = handle_inbound(message)
        WhatsAppAdapter.send_text(message.phone, reply)
        replies.append({"external_id": message.external_id, "reply": reply})
    return JsonResponse({"ok": True, "replies": replies})
