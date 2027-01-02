import hashlib
import hmac
import json
import logging

from django.conf import settings
from django.http import HttpResponse, JsonResponse
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_http_methods, require_POST

from assistant.service import handle_inbound
from messaging.adapters import InternalAdapter, WhatsAppAdapter

logger = logging.getLogger(__name__)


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


def _whatsapp_signature_is_valid(raw_body: bytes, header: str, secret: str) -> bool:
    if not secret or not header.startswith("sha256="):
        return False
    provided = header.removeprefix("sha256=")
    expected = hmac.new(secret.encode("utf-8"), raw_body, hashlib.sha256).hexdigest()
    if len(provided) != len(expected):
        return False
    return hmac.compare_digest(provided, expected)


def _reject_whatsapp_signature():
    logger.warning("Rejected WhatsApp webhook signature.")
    return HttpResponse("forbidden", status=403)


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

    raw_body = request.body
    signature = request.headers.get("X-Hub-Signature-256") or ""
    if not _whatsapp_signature_is_valid(raw_body, signature, settings.WHATSAPP_APP_SECRET):
        return _reject_whatsapp_signature()

    try:
        payload = json.loads(raw_body.decode("utf-8") or "{}")
    except json.JSONDecodeError:
        return JsonResponse({"error": "invalid payload"}, status=400)

    replies = []
    failed = False
    for message in WhatsAppAdapter.parse_messages(payload):
        try:
            reply = handle_inbound(message)
        except Exception:
            logger.exception("Inbound message failed and waits for redelivery.")
            failed = True
            continue
        try:
            WhatsAppAdapter.send_text(message.phone, reply)
        except Exception:
            logger.warning("WhatsApp send status=error message_id=")
        replies.append({"external_id": message.external_id, "reply": reply})
    return JsonResponse({"ok": not failed, "replies": replies}, status=500 if failed else 200)
