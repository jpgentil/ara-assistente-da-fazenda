import re
from collections.abc import Callable
from dataclasses import dataclass
from datetime import date

from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction

from assistant import clock
from assistant.expense_answers import answer_expense_question
from assistant.external import ExternalCallNeeded, ExternalCalls, Extract, Transcribe
from assistant.records import LOT_FIELD, UNKNOWN_INTENT, Draft, Field, read_lot
from assistant.replies import (
    ask_again,
    ask_correction,
    ask_farm,
    ask_lot_confirm,
    ask_lot_or_general,
    ask_to_repeat,
    ask_yes_or_no,
    audio_failed,
    cancelled_without_saving,
    confirmation,
    empty_message,
    extraction_failed,
    farm_choice_failed,
    farm_selected,
    is_no,
    is_yes,
    lot_missing_on_farm,
    not_understood,
    permission_denied,
    unknown_phone,
)
from extraction.schema import Extraction, ExtractionError
from herd.models import FarmPhoneSession, FarmUser, Lot
from herd.permissions import can_record
from herd.phones import normalize_phone
from messaging.models import Conversation, InboundMessage
from messaging.types import AudioInput, InternalMessage
from transcription.base import TranscriptionError

MAX_ROUNDS = 5
LOT_CONFIRM = "lot_confirm"
LOT_OR_GENERAL = "lot_or_general"


@dataclass(frozen=True)
class Turn:
    conversation: Conversation
    user: FarmUser
    inbound: InboundMessage
    text: str
    today: date
    calls: ExternalCalls


def handle_inbound(message: InternalMessage, today: date | None = None) -> str:
    inbound, created = receive(message)
    return answer(
        inbound.pk, today or clock.today(), message.audio, ExternalCalls(), redelivered=not created
    )


def receive(message: InternalMessage) -> tuple[InboundMessage, bool]:
    return InboundMessage.objects.get_or_create(
        external_id=message.external_id,
        defaults={
            "phone": normalize_phone(message.phone),
            "original_text": message.text or "",
            "audio_ref": message.audio.external_id if message.audio else "",
        },
    )


def answer(
    pk: int,
    today: date,
    audio: AudioInput | None,
    calls: ExternalCalls,
    redelivered: bool = False,
    on_reply: Callable[[InboundMessage], None] | None = None,
) -> str:
    try:
        for _ in range(MAX_ROUNDS):
            try:
                with transaction.atomic():
                    return _reply_once(pk, today, audio, calls, redelivered, on_reply)
            except ExternalCallNeeded as needed:
                call = needed.call
            calls.make(call)
        raise RuntimeError("The message kept asking for external calls.")
    except Exception:
        InboundMessage.objects.filter(pk=pk, reply_text="").update(
            status=InboundMessage.Status.FAILED
        )
        raise


def give_up(pk: int, on_reply: Callable[[InboundMessage], None]) -> None:
    with transaction.atomic():
        inbound = InboundMessage.objects.select_for_update().get(pk=pk)
        if inbound.reply_text:
            return
        inbound.status = InboundMessage.Status.FAILED
        inbound.reply_text = ask_to_repeat()
        inbound.save(update_fields=["reply_text", "status"])
        on_reply(inbound)


def _reply_once(pk, today, audio, calls, redelivered, on_reply) -> str:
    inbound = InboundMessage.objects.select_for_update().get(pk=pk)
    if inbound.reply_text:
        return inbound.reply_text
    if redelivered and _conversation_moved_on(inbound):
        inbound.status = InboundMessage.Status.FAILED
        inbound.reply_text = ask_to_repeat()
    else:
        inbound.reply_text = _process(inbound, audio, today, calls)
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
    if on_reply:
        on_reply(inbound)
    return inbound.reply_text


def _conversation_moved_on(inbound: InboundMessage) -> bool:
    later = InboundMessage.objects.filter(phone=inbound.phone, pk__gt=inbound.pk)
    return later.exclude(reply_text="").exists()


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

    session, _ = FarmPhoneSession.objects.select_for_update().get_or_create(phone=inbound.phone)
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


def _process(
    inbound: InboundMessage, audio: AudioInput | None, today: date, calls: ExternalCalls
) -> str:
    memberships = _memberships(inbound.phone)
    if not memberships:
        inbound.status = InboundMessage.Status.IGNORED
        return unknown_phone()

    text = inbound.original_text.strip()
    if not text and audio:
        try:
            text = calls.result(Transcribe(audio))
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

    query_reply = answer_expense_question(user, inbound, text, today)
    if query_reply:
        return query_reply

    conversation, _ = Conversation.objects.select_for_update().get_or_create(farm_user=user)
    return _advance(Turn(conversation, user, inbound, text, today, calls))


def _advance(turn: Turn) -> str:
    handlers = {
        Conversation.State.CONFIRMING: _handle_confirmation,
        Conversation.State.CORRECTING: _handle_correction,
        Conversation.State.COLLECTING: _handle_collecting,
    }
    return handlers.get(Conversation.State(turn.conversation.state), _handle_new)(turn)


def _deny_unless_allowed(turn: Turn, draft: Draft) -> str | None:
    if can_record(turn.user.role, draft.intent):
        return None
    _reset(turn.conversation)
    turn.inbound.status = InboundMessage.Status.REJECTED
    return permission_denied()


def _lots(turn: Turn) -> list[Lot]:
    return list(turn.user.farm.lots.order_by("code"))


def _lot_of(turn: Turn, draft: Draft) -> Lot | None:
    code = draft.fields.get(LOT_FIELD)
    return turn.user.farm.lots.filter(code=code).first() if code else None


def _extract(turn: Turn) -> Extraction:
    lots = tuple((lot.code, lot.name) for lot in _lots(turn))
    return turn.calls.result(Extract(turn.text, turn.today, lots))


def _handle_new(turn: Turn) -> str:
    try:
        extraction = _extract(turn)
    except ExtractionError:
        turn.inbound.status = InboundMessage.Status.FAILED
        return extraction_failed()

    if extraction.intent == UNKNOWN_INTENT:
        turn.inbound.status = InboundMessage.Status.NEEDS_INFO
        return not_understood()

    draft = Draft(extraction.intent, dict(extraction.fields), list(extraction.uncertain))
    return _deny_unless_allowed(turn, draft) or _continue_draft(turn, draft)


def _handle_correction(turn: Turn) -> str:
    conversation = turn.conversation
    try:
        extraction = _extract(turn)
    except ExtractionError:
        turn.inbound.status = InboundMessage.Status.FAILED
        return extraction_failed()

    draft = _corrected(Draft.load(conversation.draft), extraction)
    if draft.intent == UNKNOWN_INTENT:
        turn.inbound.status = InboundMessage.Status.NEEDS_INFO
        return not_understood()

    if not draft.record.requires_lot:
        if _denies_lot_without_affirming(turn.text):
            draft.fields.pop(LOT_FIELD, None)
            return _ask(turn, draft, LOT_OR_GENERAL, ask_lot_or_general())
        if _clears_lot(turn.text) and not _cites_lot(turn.text, extraction):
            draft.fields.pop(LOT_FIELD, None)

    denied = _deny_unless_allowed(turn, draft)
    if denied:
        return denied
    conversation.source_message = turn.inbound
    return _continue_draft(turn, draft)


def _corrected(draft: Draft, extraction: Extraction) -> Draft:
    if extraction.intent not in {UNKNOWN_INTENT, draft.intent}:
        return Draft(extraction.intent, dict(extraction.fields), list(extraction.uncertain))
    return Draft(
        draft.intent,
        {**draft.fields, **extraction.fields},
        [name for name in draft.uncertain if name not in extraction.fields],
    )


def _handle_collecting(turn: Turn) -> str:
    draft = Draft.load(turn.conversation.draft)
    denied = _deny_unless_allowed(turn, draft)
    if denied:
        return denied
    pending = turn.conversation.pending_field
    if pending == "amount" and is_no(turn.text):
        _reset(turn.conversation)
        turn.inbound.status = InboundMessage.Status.REJECTED
        return cancelled_without_saving()

    if pending == LOT_OR_GENERAL:
        unclear = _collect_lot_or_general(turn, draft)
    elif pending == LOT_CONFIRM:
        unclear = _collect_lot_confirm(turn, draft)
    else:
        unclear = _collect_field(turn, draft, draft.record.field(pending))
    if unclear:
        turn.inbound.status = InboundMessage.Status.NEEDS_INFO
        return unclear

    draft.uncertain = [name for name in draft.uncertain if name != pending]
    return _continue_draft(turn, draft)


def _collect_field(turn: Turn, draft: Draft, field: Field) -> str | None:
    value = field.read_answer(turn.text, turn.today)
    if value is None:
        return ask_again(field.prompt)
    draft.fields[field.name] = value
    return None


def _collect_lot_or_general(turn: Turn, draft: Draft) -> str | None:
    if _clears_lot(turn.text) or "geral" in turn.text.lower():
        draft.fields.pop(LOT_FIELD, None)
        return None
    code = read_lot(turn.text)
    if code is None:
        return ask_lot_or_general()
    draft.fields[LOT_FIELD] = code
    return None


def _collect_lot_confirm(turn: Turn, draft: Draft) -> str | None:
    lots = _lots(turn)
    if is_no(turn.text):
        return _ask(turn, draft, LOT_FIELD, draft.record.field(LOT_FIELD).prompt)
    confirmed = is_yes(turn.text) and len(lots) == 1
    code = lots[0].code if confirmed else read_lot(turn.text)
    if code is None:
        return ask_lot_confirm(lots[0].name if lots else "")
    draft.fields[LOT_FIELD] = code
    return None


def _handle_confirmation(turn: Turn) -> str:
    conversation, inbound = turn.conversation, turn.inbound
    draft = Draft.load(conversation.draft)
    denied = _deny_unless_allowed(turn, draft)
    if denied:
        return denied
    if is_yes(turn.text):
        return _save_draft(turn, draft)
    if is_no(turn.text):
        conversation.state = Conversation.State.CORRECTING
        conversation.pending_field = ""
        conversation.save()
        inbound.status = InboundMessage.Status.REJECTED
        _mark_source(turn, InboundMessage.Status.REJECTED)
        return ask_correction()
    inbound.status = InboundMessage.Status.AWAITING_CONFIRMATION
    return ask_yes_or_no()


def _keep_draft(turn: Turn, draft: Draft, state: Conversation.State, pending: str) -> None:
    conversation = turn.conversation
    conversation.draft = draft.dump()
    conversation.state = state
    conversation.pending_field = pending
    conversation.source_message = conversation.source_message or turn.inbound
    conversation.save()


def _ask(turn: Turn, draft: Draft, pending: str, question: str) -> str:
    _keep_draft(turn, draft, Conversation.State.COLLECTING, pending)
    turn.inbound.status = InboundMessage.Status.NEEDS_INFO
    return question


def _mark_source(turn: Turn, status: InboundMessage.Status) -> None:
    source_id = turn.conversation.source_message_id
    if source_id and source_id != turn.inbound.pk:
        InboundMessage.objects.filter(pk=source_id).update(status=status)


def _continue_draft(turn: Turn, draft: Draft) -> str:
    lot = _lot_of(turn, draft)
    if draft.fields.get(LOT_FIELD) and lot is None:
        draft.fields.pop(LOT_FIELD)
        return _ask(turn, draft, LOT_FIELD, lot_missing_on_farm())

    missing = draft.missing
    if missing:
        return _ask_missing(turn, draft, missing[0])

    rejected = _rejected_fields(draft.record.build(turn.user.farm, lot, draft.fields), draft.fields)
    if rejected:
        draft.fields = {name: value for name, value in draft.fields.items() if name not in rejected}
        return ask_again(_continue_draft(turn, draft))

    _keep_draft(turn, draft, Conversation.State.CONFIRMING, "")
    turn.inbound.status = InboundMessage.Status.AWAITING_CONFIRMATION
    _mark_source(turn, InboundMessage.Status.AWAITING_CONFIRMATION)
    return confirmation(draft.record.describe(draft.fields, lot.name if lot else ""))


def _ask_missing(turn: Turn, draft: Draft, field: Field) -> str:
    if field.name == LOT_FIELD and not draft.fields.get(LOT_FIELD):
        lots = _lots(turn)
        if len(lots) == 1:
            return _ask(turn, draft, LOT_CONFIRM, ask_lot_confirm(lots[0].name))
    return _ask(turn, draft, field.name, field.prompt)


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
    if extraction.fields.get("lot_code"):
        return True
    return bool(re.search(r"\blote\s*\d+\b", (text or "").lower()))


def _clears_lot(text: str) -> bool:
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


def _rejected_fields(record, fields: dict) -> set[str]:
    try:
        record.clean_fields()
    except ValidationError as error:
        return set(error.message_dict) & set(fields)
    return set()


def _save_draft(turn: Turn, draft: Draft) -> str:
    lot = _lot_of(turn, draft)
    lot_expected = draft.record.requires_lot or bool(draft.fields.get(LOT_FIELD))
    if draft.missing or (lot_expected and lot is None):
        return _continue_draft(turn, draft)

    source = turn.conversation.source_message or turn.inbound
    record = draft.record.build(turn.user.farm, lot, draft.fields)
    record.source_message = source
    try:
        with transaction.atomic():
            record.save()
    except (IntegrityError, ValidationError):
        if not draft.record.model.objects.filter(source_message=source).exists():
            raise

    InboundMessage.objects.filter(pk=source.pk).update(status=InboundMessage.Status.SAVED)
    turn.inbound.status = InboundMessage.Status.SAVED
    _reset(turn.conversation)
    return draft.record.saved_reply


def _reset(conversation: Conversation) -> None:
    conversation.state = Conversation.State.IDLE
    conversation.draft = {}
    conversation.pending_field = ""
    conversation.source_message = None
    conversation.save()
