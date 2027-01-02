import re
from datetime import date
from decimal import Decimal, InvalidOperation

from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction

from assistant import clock
from assistant.expense_query import (
    UnsupportedQuestion,
    category_matches,
    parse_expense_query,
    question_kind,
)
from assistant.replies import (
    ask_correction,
    ask_farm,
    ask_yes_or_no,
    audio_failed,
    confirmation,
    empty_message,
    expense_list,
    expense_question_unsupported,
    expense_total,
    extraction_failed,
    farm_choice_failed,
    farm_selected,
    is_no,
    is_yes,
    lot_missing_on_farm,
    not_understood,
    parse_decimal_answer,
    parse_int_answer,
    pasture_missing_on_farm,
    permission_denied,
    plot_missing_on_farm,
    prompt_for,
    save_failed,
    saved,
    unknown_phone,
)
from extraction.dates import parse_day_only, parse_relative_date
from extraction.factory import get_extractor
from extraction.schema import ExtractionError
from herd.models import (
    Expense,
    FarmPhoneSession,
    FarmUser,
    Handling,
    Harvest,
    Lot,
    Pasture,
    PastureWork,
    Planting,
    Plot,
    Vaccination,
    Weighing,
)
from herd.permissions import can_record, can_view
from herd.phones import normalize_phone
from messaging.models import Conversation, InboundMessage
from messaging.types import InternalMessage
from transcription.base import TranscriptionError
from transcription.factory import get_transcriber

REQUIRED = {
    "weighing": ["lot_code", "weighed_on", "avg_weight_kg", "heads_weighed"],
    "vaccination": ["lot_code", "product", "applied_on", "next_dose_on"],
    "handling": ["lot_code", "kind", "done_on"],
    "pasture": ["pasture_name", "work_kind", "worked_on"],
    "planting": ["crop", "plot_name", "area_ha", "planted_on"],
    "harvest": ["crop", "plot_name", "harvested_on"],
    "expense": ["category", "amount", "spent_on", "paid", "due_on"],
}
PASTURE_LOT_KINDS = frozenset({"entrada", "saída"})
RECORD_BY_INTENT = {
    "weighing": Weighing,
    "vaccination": Vaccination,
    "handling": Handling,
    "pasture": PastureWork,
    "expense": Expense,
}


def handle_inbound(message: InternalMessage, today: date | None = None) -> str:
    today = today or clock.today()
    existing = InboundMessage.objects.filter(external_id=message.external_id).first()
    if existing:
        return existing.reply_text

    phone = normalize_phone(message.phone)
    try:
        with transaction.atomic():
            inbound = InboundMessage.objects.create(
                external_id=message.external_id,
                phone=phone,
                original_text=message.text or "",
                audio_ref=(message.audio.external_id if message.audio else ""),
                status=InboundMessage.Status.RECEIVED,
            )
    except IntegrityError:
        stored = InboundMessage.objects.get(external_id=message.external_id)
        return stored.reply_text

    reply = _process(inbound, message, today)
    inbound.reply_text = reply
    inbound.save(
        update_fields=[
            "reply_text",
            "status",
            "farm",
            "farm_user",
            "transcription",
            "original_text",
        ]
    )
    return reply


def _memberships(phone: str) -> list[FarmUser]:
    return list(
        FarmUser.objects.select_related("farm")
        .filter(phone=phone, is_active=True)
        .order_by("farm__name", "farm_id", "id")
    )


def _wants_farm_switch(text: str) -> bool:
    lowered = (text or "").strip().lower()
    return lowered in {"trocar fazenda", "mudar fazenda", "outra fazenda"}


def _match_farm_choice(text: str, memberships: list[FarmUser]) -> FarmUser | None:
    raw = (text or "").strip()
    if raw.isdigit():
        index = int(raw)
        if 1 <= index <= len(memberships):
            return memberships[index - 1]
        return None
    lowered = raw.lower()
    matches = [item for item in memberships if item.farm.name.lower() == lowered]
    if len(matches) == 1:
        return matches[0]
    return None


def _resolve_user(inbound: InboundMessage, text: str) -> tuple[FarmUser | None, str | None]:
    memberships = _memberships(inbound.phone)
    if not memberships:
        inbound.status = InboundMessage.Status.IGNORED
        return None, unknown_phone()

    if len(memberships) == 1:
        return memberships[0], None

    session, _ = FarmPhoneSession.objects.get_or_create(phone=inbound.phone)
    farms = [item.farm for item in memberships]
    if session.choosing_farm or _wants_farm_switch(text) or session.farm_user_id is None:
        if session.choosing_farm and not _wants_farm_switch(text):
            chosen = _match_farm_choice(text, memberships)
            if chosen is None:
                inbound.status = InboundMessage.Status.NEEDS_INFO
                return None, farm_choice_failed(farms)
            session.farm_user = chosen
            session.choosing_farm = False
            session.save(update_fields=["farm_user", "choosing_farm"])
            inbound.farm = chosen.farm
            inbound.farm_user = chosen
            inbound.status = InboundMessage.Status.NEEDS_INFO
            return None, farm_selected(chosen.farm.name)
        session.choosing_farm = True
        session.farm_user = None
        session.save(update_fields=["farm_user", "choosing_farm"])
        inbound.status = InboundMessage.Status.NEEDS_INFO
        return None, ask_farm(farms)

    current = next((item for item in memberships if item.id == session.farm_user_id), None)
    if current is None:
        session.choosing_farm = True
        session.farm_user = None
        session.save(update_fields=["farm_user", "choosing_farm"])
        inbound.status = InboundMessage.Status.NEEDS_INFO
        return None, ask_farm(farms)
    return current, None


def _deny_unless_allowed(user: FarmUser, intent: str, conversation, inbound) -> str | None:
    role = "" if user is None else user.role
    if can_record(role, intent or ""):
        return None
    if conversation is not None:
        _reset(conversation)
    inbound.status = InboundMessage.Status.REJECTED
    return permission_denied()


def _process(inbound: InboundMessage, message: InternalMessage, today: date) -> str:
    memberships = _memberships(inbound.phone)
    if not memberships:
        inbound.status = InboundMessage.Status.IGNORED
        return unknown_phone()

    text = (message.text or "").strip()
    if not text and message.audio:
        try:
            text = get_transcriber().transcribe(message.audio)
            inbound.transcription = text
        except TranscriptionError:
            inbound.status = InboundMessage.Status.FAILED
            if len(memberships) == 1:
                inbound.farm = memberships[0].farm
                inbound.farm_user = memberships[0]
            return audio_failed()

    user, reply = _resolve_user(inbound, text)
    if reply:
        return reply
    if user is None:
        inbound.status = InboundMessage.Status.IGNORED
        return unknown_phone()

    inbound.farm = user.farm
    inbound.farm_user = user

    if not text:
        inbound.status = InboundMessage.Status.NEEDS_INFO
        return empty_message()

    if not inbound.original_text:
        inbound.original_text = text

    query_reply = _handle_financial_query(user, inbound, text, today)
    if query_reply:
        return query_reply

    conversation, _ = Conversation.objects.get_or_create(farm_user=user)
    return _advance(conversation, user, inbound, text, today)


def _handle_financial_query(
    user: FarmUser, inbound: InboundMessage, text: str, today: date
) -> str | None:
    kind = question_kind(text)
    if kind is None:
        return None
    if not can_view(user.role, "expense"):
        inbound.status = InboundMessage.Status.REJECTED
        return permission_denied()
    try:
        query = parse_expense_query(text, today)
    except UnsupportedQuestion:
        inbound.status = InboundMessage.Status.NEEDS_INFO
        return expense_question_unsupported()

    expenses = Expense.objects.filter(farm=user.farm)
    scope = []
    if query.lot_code is not None:
        lot = _lot_by_code(user, query.lot_code)
        if lot is None:
            inbound.status = InboundMessage.Status.NEEDS_INFO
            return lot_missing_on_farm()
        expenses = expenses.filter(lot=lot)
        scope.append(lot.name)
    if query.period:
        expenses = expenses.filter(spent_on__range=(query.period.start, query.period.end))
        scope.append(query.period.label)
    if query.category_words:
        known = Expense.objects.filter(farm=user.farm).values_list("category", flat=True)
        matching = sorted({name for name in known if category_matches(name, query.category_words)})
        if not matching:
            inbound.status = InboundMessage.Status.NEEDS_INFO
            return expense_question_unsupported()
        expenses = expenses.filter(category__in=matching)
        scope.insert(
            0, " ".join(query.category_words) if len(matching) > 3 else " e ".join(matching)
        )

    rows = list(expenses.order_by("-spent_on", "-id"))
    total = sum((item.amount for item in rows), Decimal("0"))
    inbound.status = InboundMessage.Status.RECEIVED
    if kind == "list":
        return expense_list([(item.category, item.amount) for item in rows], total, scope)
    return expense_total(total, scope)


def _lots(user: FarmUser) -> list[Lot]:
    return list(Lot.objects.filter(farm=user.farm).order_by("code"))


def _has_lot_code(fields: dict) -> bool:
    return fields.get("lot_code") not in (None, "")


def _lot_by_code(user: FarmUser, code) -> Lot | None:
    if code in (None, ""):
        return None
    return Lot.objects.filter(farm=user.farm, code=int(code)).first()


def _pastures(user: FarmUser) -> list[Pasture]:
    return list(Pasture.objects.filter(farm=user.farm).order_by("name", "id"))


def _pasture_by_name(user: FarmUser, name) -> Pasture | None:
    raw = str(name or "").strip()
    if not raw:
        return None
    match = Pasture.objects.filter(farm=user.farm, name__iexact=raw).first()
    if match:
        return match
    numbered = re.search(r"\b(?:piquete|pasto)\s+(\d+)\b", raw.lower())
    if numbered:
        return (
            Pasture.objects.filter(
                farm=user.farm, name__iexact=f"Piquete {numbered.group(1)}"
            ).first()
            or Pasture.objects.filter(
                farm=user.farm, name__iexact=f"Pasto {numbered.group(1)}"
            ).first()
        )
    return None


def _plots(user: FarmUser) -> list[Plot]:
    return list(Plot.objects.filter(farm=user.farm).order_by("name", "id"))


def _plot_by_name(user: FarmUser, name) -> Plot | None:
    raw = str(name or "").strip()
    if not raw:
        return None
    match = Plot.objects.filter(farm=user.farm, name__iexact=raw).first()
    if match:
        return match
    numbered = re.search(r"\btalh[aã]o\s+(\d+)\b", raw.lower())
    if numbered:
        return Plot.objects.filter(
            farm=user.farm, name__iexact=f"Talhão {numbered.group(1)}"
        ).first()
    return None


def _advance(
    conversation: Conversation, user: FarmUser, inbound: InboundMessage, text: str, today: date
) -> str:
    if conversation.state == Conversation.State.CONFIRMING:
        return _handle_confirmation(conversation, user, inbound, text)
    if conversation.state == Conversation.State.CORRECTING:
        return _handle_correction(conversation, user, inbound, text, today)
    if conversation.state == Conversation.State.COLLECTING:
        return _handle_collecting(conversation, user, inbound, text, today)
    return _handle_new(conversation, user, inbound, text, today)


def _extract(user: FarmUser, text: str, today: date):
    lots = [{"code": lot.code, "name": lot.name} for lot in _lots(user)]
    pastures = [{"name": pasture.name} for pasture in _pastures(user)]
    return get_extractor().extract(text, today, lots, pastures)


def _handle_new(conversation, user, inbound, text, today) -> str:
    try:
        extraction = _extract(user, text, today)
    except ExtractionError:
        inbound.status = InboundMessage.Status.FAILED
        return extraction_failed()

    if extraction.intent == "unknown" and not extraction.fields:
        inbound.status = InboundMessage.Status.NEEDS_INFO
        return not_understood()

    if extraction.intent == "unknown":
        inbound.status = InboundMessage.Status.NEEDS_INFO
        return not_understood()

    denied = _deny_unless_allowed(user, extraction.intent, conversation, inbound)
    if denied:
        return denied

    draft = {
        "intent": extraction.intent,
        "fields": dict(extraction.fields),
        "uncertain": list(extraction.uncertain),
    }
    return _continue_draft(conversation, user, inbound, draft)


def _handle_correction(conversation, user, inbound, text, today) -> str:
    try:
        extraction = _extract(user, text, today)
    except ExtractionError:
        inbound.status = InboundMessage.Status.FAILED
        return extraction_failed()

    draft = conversation.draft or {"intent": "unknown", "fields": {}, "uncertain": []}
    if extraction.intent not in {"unknown", draft.get("intent")}:
        draft = {
            "intent": extraction.intent,
            "fields": dict(extraction.fields),
            "uncertain": list(extraction.uncertain),
        }
    else:
        fields = dict(draft.get("fields") or {})
        fields.update(extraction.fields)
        draft["fields"] = fields
        draft["uncertain"] = [
            item for item in (draft.get("uncertain") or []) if item not in extraction.fields
        ]
        if extraction.intent != "unknown":
            draft["intent"] = extraction.intent

    if draft.get("intent") == "expense" and _denies_lot_without_affirming(text):
        fields = dict(draft.get("fields") or {})
        fields.pop("lot_code", None)
        draft["fields"] = fields
        conversation.draft = draft
        conversation.state = Conversation.State.COLLECTING
        conversation.pending_field = "lot_or_general"
        conversation.source_message = conversation.source_message or inbound
        conversation.save()
        inbound.status = InboundMessage.Status.NEEDS_INFO
        return prompt_for("lot_or_general")

    if (
        draft.get("intent") == "expense"
        and _clears_expense_lot(text)
        and not _cites_lot(text, extraction)
    ):
        fields = dict(draft.get("fields") or {})
        fields.pop("lot_code", None)
        draft["fields"] = fields

    if draft.get("intent") in (None, "unknown"):
        inbound.status = InboundMessage.Status.NEEDS_INFO
        conversation.state = Conversation.State.CORRECTING
        conversation.save()
        return not_understood()

    denied = _deny_unless_allowed(user, draft.get("intent"), conversation, inbound)
    if denied:
        return denied

    conversation.source_message = conversation.source_message or inbound
    return _continue_draft(conversation, user, inbound, draft)


def _handle_collecting(conversation, user, inbound, text, today) -> str:
    draft = conversation.draft or {}
    denied = _deny_unless_allowed(user, draft.get("intent"), conversation, inbound)
    if denied:
        return denied
    field = conversation.pending_field
    fields = dict(draft.get("fields") or {})

    if field == "lot_or_general":
        if _clears_expense_lot(text) or "geral" in text.lower():
            fields.pop("lot_code", None)
        else:
            code = _parse_lot_answer(text)
            if code is None:
                inbound.status = InboundMessage.Status.NEEDS_INFO
                return prompt_for("lot_or_general")
            fields["lot_code"] = code
    elif field == "lot_confirm":
        lots = _lots(user)
        if is_yes(text) and len(lots) == 1:
            fields["lot_code"] = lots[0].code
        elif is_no(text):
            conversation.pending_field = "lot_code"
            conversation.draft = {**draft, "fields": fields}
            conversation.save()
            inbound.status = InboundMessage.Status.NEEDS_INFO
            return prompt_for("lot_code")
        else:
            code = _parse_lot_answer(text)
            if code is None:
                inbound.status = InboundMessage.Status.NEEDS_INFO
                return prompt_for("lot_confirm", lots[0].name if lots else "")
            fields["lot_code"] = code
    elif field == "pasture_confirm":
        pastures = _pastures(user)
        if is_yes(text) and len(pastures) == 1:
            fields["pasture_name"] = pastures[0].name
        elif is_no(text):
            conversation.pending_field = "pasture_name"
            conversation.draft = {**draft, "fields": fields}
            conversation.save()
            inbound.status = InboundMessage.Status.NEEDS_INFO
            return prompt_for("pasture_name")
        else:
            parsed = _parse_field("pasture_name", text, today)
            if parsed is None:
                inbound.status = InboundMessage.Status.NEEDS_INFO
                return prompt_for("pasture_confirm", pastures[0].name if pastures else "")
            fields["pasture_name"] = parsed
    elif field == "plot_confirm":
        plots = _plots(user)
        if is_yes(text) and len(plots) == 1:
            fields["plot_name"] = plots[0].name
        elif is_no(text):
            conversation.pending_field = "plot_name"
            conversation.draft = {**draft, "fields": fields}
            conversation.save()
            inbound.status = InboundMessage.Status.NEEDS_INFO
            return prompt_for("plot_name")
        else:
            parsed = _parse_field("plot_name", text, today)
            if parsed is None:
                inbound.status = InboundMessage.Status.NEEDS_INFO
                return prompt_for("plot_confirm", plots[0].name if plots else "")
            fields["plot_name"] = parsed
    else:
        parsed = _parse_field(field, text, today)
        if parsed is None:
            inbound.status = InboundMessage.Status.NEEDS_INFO
            lot = _lot_by_code(user, fields.get("lot_code"))
            return prompt_for(field, lot.name if lot else "")
        fields[field] = parsed

    draft["fields"] = fields
    draft["uncertain"] = [item for item in (draft.get("uncertain") or []) if item != field]
    return _continue_draft(conversation, user, inbound, draft)


def _handle_confirmation(conversation, user, inbound, text) -> str:
    intent = (conversation.draft or {}).get("intent")
    denied = _deny_unless_allowed(user, intent, conversation, inbound)
    if denied:
        return denied
    if is_yes(text):
        return _save_draft(conversation, user, inbound)
    if is_no(text):
        conversation.state = Conversation.State.CORRECTING
        conversation.pending_field = ""
        conversation.save()
        inbound.status = InboundMessage.Status.REJECTED
        if conversation.source_message_id:
            InboundMessage.objects.filter(pk=conversation.source_message_id).update(
                status=InboundMessage.Status.REJECTED
            )
        return ask_correction()
    inbound.status = InboundMessage.Status.AWAITING_CONFIRMATION
    return ask_yes_or_no()


def _normalize_draft(user, draft) -> dict:
    draft = {
        "intent": draft.get("intent"),
        "fields": dict(draft.get("fields") or {}),
        "uncertain": list(draft.get("uncertain") or []),
    }
    fields = draft["fields"]
    intent = draft.get("intent")
    if intent == "pasture" and fields.get("work_kind") not in PASTURE_LOT_KINDS:
        fields.pop("lot_code", None)
        fields.pop("lot_name", None)
    if intent == "pasture" and fields.get("pasture_name"):
        pasture = _pasture_by_name(user, fields.get("pasture_name"))
        if pasture is not None and pasture.farm_id == user.farm_id:
            fields["pasture_name"] = pasture.name
    lot = _lot_by_code(user, fields.get("lot_code"))
    if lot is not None and lot.farm_id == user.farm_id:
        fields["lot_code"] = lot.code
        fields["lot_name"] = lot.name
    else:
        fields.pop("lot_name", None)
    draft["fields"] = fields
    return draft


def _continue_draft(conversation, user, inbound, draft) -> str:
    draft = _normalize_draft(user, draft)
    fields = dict(draft.get("fields") or {})
    intent = draft.get("intent")
    denied = _deny_unless_allowed(user, intent, conversation, inbound)
    if denied:
        return denied

    lot = _lot_by_code(user, fields.get("lot_code"))
    if _has_lot_code(fields) and lot is None:
        fields.pop("lot_code", None)
        draft["fields"] = fields
        conversation.draft = draft
        conversation.state = Conversation.State.COLLECTING
        conversation.pending_field = "lot_code"
        conversation.source_message = conversation.source_message or inbound
        conversation.save()
        inbound.status = InboundMessage.Status.NEEDS_INFO
        return lot_missing_on_farm()

    if intent == "pasture" and fields.get("pasture_name"):
        pasture = _pasture_by_name(user, fields.get("pasture_name"))
        if pasture is None:
            fields.pop("pasture_name", None)
            draft["fields"] = fields
            conversation.draft = draft
            conversation.state = Conversation.State.COLLECTING
            conversation.pending_field = "pasture_name"
            conversation.source_message = conversation.source_message or inbound
            conversation.save()
            inbound.status = InboundMessage.Status.NEEDS_INFO
            return pasture_missing_on_farm()
        fields["pasture_name"] = pasture.name
        draft["fields"] = fields

    if intent in {"planting", "harvest"} and fields.get("plot_name"):
        plot = _plot_by_name(user, fields.get("plot_name"))
        if plot is None:
            fields.pop("plot_name", None)
            draft["fields"] = fields
            conversation.draft = draft
            conversation.state = Conversation.State.COLLECTING
            conversation.pending_field = "plot_name"
            conversation.source_message = conversation.source_message or inbound
            conversation.save()
            inbound.status = InboundMessage.Status.NEEDS_INFO
            return plot_missing_on_farm()
        fields["plot_name"] = plot.name
        draft["fields"] = fields

    missing = _missing_fields(intent, fields, draft.get("uncertain") or [])
    if "plot_name" in missing and not fields.get("plot_name"):
        plots = _plots(user)
        conversation.draft = draft
        conversation.state = Conversation.State.COLLECTING
        conversation.source_message = conversation.source_message or inbound
        inbound.status = InboundMessage.Status.NEEDS_INFO
        if len(plots) == 1:
            conversation.pending_field = "plot_confirm"
            conversation.save()
            return prompt_for("plot_confirm", plots[0].name)
        conversation.pending_field = "plot_name"
        conversation.save()
        return prompt_for("plot_name")

    if "pasture_name" in missing and not fields.get("pasture_name"):
        pastures = _pastures(user)
        conversation.draft = draft
        conversation.state = Conversation.State.COLLECTING
        conversation.source_message = conversation.source_message or inbound
        inbound.status = InboundMessage.Status.NEEDS_INFO
        if len(pastures) == 1:
            conversation.pending_field = "pasture_confirm"
            conversation.save()
            return prompt_for("pasture_confirm", pastures[0].name)
        conversation.pending_field = "pasture_name"
        conversation.save()
        return prompt_for("pasture_name")

    if "lot_code" in missing and not _has_lot_code(fields):
        lots = _lots(user)
        conversation.draft = draft
        conversation.state = Conversation.State.COLLECTING
        conversation.source_message = conversation.source_message or inbound
        inbound.status = InboundMessage.Status.NEEDS_INFO
        if len(lots) == 1:
            conversation.pending_field = "lot_confirm"
            conversation.save()
            return prompt_for("lot_confirm", lots[0].name)
        conversation.pending_field = "lot_code"
        conversation.save()
        return prompt_for("lot_code")

    if missing:
        field = missing[0]
        conversation.draft = draft
        conversation.state = Conversation.State.COLLECTING
        conversation.pending_field = field
        conversation.source_message = conversation.source_message or inbound
        conversation.save()
        inbound.status = InboundMessage.Status.NEEDS_INFO
        lot = _lot_by_code(user, fields.get("lot_code"))
        return prompt_for(field, lot.name if lot else "")

    conversation.draft = draft
    conversation.state = Conversation.State.CONFIRMING
    conversation.pending_field = ""
    conversation.source_message = conversation.source_message or inbound
    conversation.save()
    inbound.status = InboundMessage.Status.AWAITING_CONFIRMATION
    if conversation.source_message_id and conversation.source_message_id != inbound.id:
        InboundMessage.objects.filter(pk=conversation.source_message_id).update(
            status=InboundMessage.Status.AWAITING_CONFIRMATION
        )
    return confirmation(draft)


def _missing_fields(intent: str, fields: dict, uncertain: list) -> list[str]:
    required = list(REQUIRED.get(intent) or [])
    if intent == "expense" and fields.get("paid") is True:
        required = [name for name in required if name != "due_on"]
    if intent == "pasture" and fields.get("work_kind") in PASTURE_LOT_KINDS:
        required = ["lot_code", *required]
    missing = []
    for name in required:
        if name in uncertain or fields.get(name) in (None, ""):
            missing.append(name)
    return missing


def _denies_lot_without_affirming(text: str) -> bool:
    lowered = (text or "").lower()
    if not re.search(r"n(?:ão|ao)\s+(?:é|e)\s+d[oa]\s+lote\s*\d+", lowered):
        return False
    affirmed = []
    for match in re.finditer(r"\blote\s*(\d+)\b", lowered):
        prefix = lowered[: match.start()]
        if re.search(r"n(?:ão|ao)\s+(?:é|e)\s+d[oa]\s+$", prefix):
            continue
        affirmed.append(int(match.group(1)))
    return not affirmed


def _cites_lot(text: str, extraction) -> bool:
    if extraction.fields.get("lot_code") not in (None, ""):
        return True
    return bool(re.search(r"\blote\s*\d+\b", (text or "").lower()))


def _clears_expense_lot(text: str) -> bool:
    lowered = (text or "").lower()
    markers = (
        "não é de lote",
        "nao é de lote",
        "não é do lote",
        "nao é do lote",
        "nao e de lote",
        "nao e do lote",
        "despesa geral",
        "gasto geral",
        "sem lote",
    )
    return any(marker in lowered for marker in markers)


def _parse_lot_answer(text: str):
    lowered = text.lower()
    match = re.search(r"\blote\s*(\d+)\b", lowered)
    if match:
        return int(match.group(1))
    if re.fullmatch(r"\d+", lowered.strip()):
        return int(lowered.strip())
    return None


def _parse_field(field: str, text: str, today: date):
    if field == "lot_code":
        return _parse_lot_answer(text)
    if field in {
        "weighed_on",
        "applied_on",
        "spent_on",
        "next_dose_on",
        "due_on",
        "done_on",
        "worked_on",
        "planted_on",
        "harvested_on",
    }:
        parsed = parse_relative_date(text, today) or parse_day_only(text, today)
        return parsed.isoformat() if parsed else None
    if field == "area_ha":
        return _parse_area_ha(text)
    if field in {"avg_weight_kg", "amount"}:
        return parse_decimal_answer(text)
    if field == "heads_weighed":
        return parse_int_answer(text)
    if field == "paid":
        if is_yes(text):
            return True
        if is_no(text):
            return False
        return None
    if field in {
        "product",
        "category",
        "kind",
        "work_kind",
        "pasture_name",
        "crop",
        "plot_name",
        "variety",
    }:
        value = text.strip()
        if field in {"kind", "work_kind", "pasture_name", "crop", "plot_name"} and (
            is_yes(value) or is_no(value)
        ):
            return None
        if field in {"product", "kind"} and len(value) > 120:
            return None
        if field == "category" and len(value) > 80:
            return None
        if field == "work_kind" and len(value) > 40:
            return None
        if field == "work_kind":
            return _normalize_pasture_kind(value)
        return value or None
    return None


def _parse_area_ha(text: str):
    cleaned = (
        (text or "")
        .lower()
        .replace("hectares", "")
        .replace("hectare", "")
        .replace("ha", "")
        .replace(" ", "")
        .strip()
    )
    if not cleaned:
        return None
    if cleaned.count(",") == 1 and cleaned.count(".") >= 1:
        whole, fraction = cleaned.split(",", 1)
        if not re.fullmatch(r"\d{1,3}(?:\.\d{3})*", whole) or not re.fullmatch(
            r"\d{1,2}", fraction
        ):
            return None
        cleaned = whole.replace(".", "") + "." + fraction
    elif cleaned.count(",") == 1:
        whole, fraction = cleaned.split(",", 1)
        if not whole.isdigit() or not re.fullmatch(r"\d{1,2}", fraction):
            return None
        cleaned = whole + "." + fraction
    elif cleaned.count(".") > 1 or (
        cleaned.count(".") == 1
        and len(cleaned.split(".")[-1]) == 3
        and cleaned.split(".")[0].isdigit()
    ):
        if not re.fullmatch(r"\d{1,3}(?:\.\d{3})+", cleaned):
            return None
        cleaned = cleaned.replace(".", "")
    elif cleaned.count(".") == 1:
        whole, fraction = cleaned.split(".", 1)
        if not whole.isdigit() or not re.fullmatch(r"\d{1,2}", fraction):
            return None
    elif not cleaned.isdigit():
        return None
    try:
        value = Decimal(cleaned)
    except (InvalidOperation, ValueError):
        return None
    if value <= 0:
        return None
    return format(value, "f")


def _normalize_pasture_kind(value: str) -> str | None:
    lowered = (value or "").strip().lower()
    if not lowered:
        return None
    mapping = {
        "rocagem": "roçagem",
        "roçagem": "roçagem",
        "adubacao": "adubação",
        "adubação": "adubação",
        "reforma": "reforma",
        "entrada": "entrada",
        "saida": "saída",
        "saída": "saída",
    }
    return mapping.get(lowered, value.strip())


def _save_draft(conversation, user, inbound) -> str:
    draft = _normalize_draft(user, conversation.draft or {})
    intent = draft.get("intent")
    denied = _deny_unless_allowed(user, intent, conversation, inbound)
    if denied:
        return denied
    fields = draft.get("fields") or {}
    missing = _missing_fields(intent, fields, draft.get("uncertain") or [])
    lot = _lot_by_code(user, fields.get("lot_code"))
    pasture = _pasture_by_name(user, fields.get("pasture_name")) if intent == "pasture" else None
    plot = (
        _plot_by_name(user, fields.get("plot_name")) if intent in {"planting", "harvest"} else None
    )
    if intent == "pasture":
        lot_required = fields.get("work_kind") in PASTURE_LOT_KINDS
    elif intent in {"planting", "harvest"}:
        lot_required = False
    else:
        lot_required = intent != "expense" or _has_lot_code(fields)
    pasture_missing = intent == "pasture" and (pasture is None or pasture.farm_id != user.farm_id)
    plot_missing = intent in {"planting", "harvest"} and (
        plot is None or plot.farm_id != user.farm_id
    )
    if (
        missing
        or pasture_missing
        or plot_missing
        or (lot_required and (lot is None or lot.farm_id != user.farm_id))
    ):
        inbound.status = InboundMessage.Status.NEEDS_INFO
        return _continue_draft(conversation, user, inbound, draft)

    source = conversation.source_message or inbound
    if _saved_from_source(intent, source):
        return _mark_saved(conversation, inbound, source, intent)
    try:
        with transaction.atomic():
            if intent == "weighing":
                Weighing.objects.create(
                    farm=user.farm,
                    lot=lot,
                    weighed_on=date.fromisoformat(fields["weighed_on"]),
                    avg_weight_kg=Decimal(str(fields["avg_weight_kg"])),
                    heads_weighed=int(fields["heads_weighed"]),
                    source_message=source,
                )
            elif intent == "vaccination":
                Vaccination.objects.create(
                    farm=user.farm,
                    lot=lot,
                    product=fields["product"],
                    applied_on=date.fromisoformat(fields["applied_on"]),
                    next_dose_on=date.fromisoformat(fields["next_dose_on"]),
                    source_message=source,
                )
            elif intent == "handling":
                Handling.objects.create(
                    farm=user.farm,
                    lot=lot,
                    kind=fields["kind"],
                    done_on=date.fromisoformat(fields["done_on"]),
                    source_message=source,
                )
            elif intent == "pasture":
                PastureWork.objects.create(
                    farm=user.farm,
                    pasture=pasture,
                    lot=lot,
                    kind=fields["work_kind"],
                    worked_on=date.fromisoformat(fields["worked_on"]),
                    source_message=source,
                )
            elif intent == "planting":
                Planting.objects.create(
                    farm=user.farm,
                    plot=plot,
                    crop=fields["crop"],
                    area_ha=Decimal(str(fields["area_ha"])),
                    planted_on=date.fromisoformat(fields["planted_on"]),
                    variety=fields.get("variety") or "",
                    source_message=source,
                )
            elif intent == "harvest":
                Harvest.objects.create(
                    farm=user.farm,
                    plot=plot,
                    crop=fields["crop"],
                    harvested_on=date.fromisoformat(fields["harvested_on"]),
                    source_message=source,
                )
            elif intent == "expense":
                due = fields.get("due_on")
                Expense.objects.create(
                    farm=user.farm,
                    lot=lot,
                    category=fields["category"],
                    amount=Decimal(str(fields["amount"])),
                    spent_on=date.fromisoformat(fields["spent_on"]),
                    due_on=date.fromisoformat(due) if due else None,
                    paid=bool(fields["paid"]),
                    source_message=source,
                )
            else:
                inbound.status = InboundMessage.Status.FAILED
                return not_understood()
    except IntegrityError:
        return _mark_saved(conversation, inbound, source, intent)
    except ValidationError:
        if _saved_from_source(intent, source):
            return _mark_saved(conversation, inbound, source, intent)
        inbound.status = InboundMessage.Status.NEEDS_INFO
        conversation.state = Conversation.State.CORRECTING
        conversation.pending_field = ""
        conversation.save()
        return save_failed()

    return _mark_saved(conversation, inbound, source, intent)


def _saved_from_source(intent, source) -> bool:
    model = RECORD_BY_INTENT.get(intent)
    if model is None or source is None:
        return False
    return model.objects.filter(source_message=source).exists()


def _mark_saved(conversation, inbound, source, intent) -> str:
    InboundMessage.objects.filter(pk=source.pk).update(status=InboundMessage.Status.SAVED)
    inbound.status = InboundMessage.Status.SAVED
    _reset(conversation)
    return saved(intent)


def _reset(conversation: Conversation) -> None:
    conversation.state = Conversation.State.IDLE
    conversation.draft = {}
    conversation.pending_field = ""
    conversation.source_message = None
    conversation.save()
