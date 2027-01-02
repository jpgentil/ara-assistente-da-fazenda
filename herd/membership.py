import time

from django.db import IntegrityError, OperationalError, transaction

from herd.models import Farm, FarmUser

RETRYABLE_SQLSTATES = frozenset({"40001", "40P01", "55P03"})
MAX_ATTEMPTS = 8
RETRYABLE_MARKERS = (
    "database is locked",
    "database table is locked",
    "database schema is locked",
    "deadlock detected",
    "could not serialize access",
    "lock timeout",
    "canceling statement due to lock timeout",
)


def _operational_error_sqlstate(exc: OperationalError) -> str:
    for item in (exc, exc.__cause__, exc.__context__):
        if item is None:
            continue
        sqlstate = getattr(item, "sqlstate", None) or getattr(item, "pgcode", None)
        if sqlstate:
            return str(sqlstate)
    return ""


def is_retryable_operational_error(exc: OperationalError) -> bool:
    if _operational_error_sqlstate(exc) in RETRYABLE_SQLSTATES:
        return True
    text = " ".join(
        str(part).lower() for part in (exc, exc.__cause__, exc.__context__) if part is not None
    )
    return any(marker in text for marker in RETRYABLE_MARKERS)


def role_for_new_membership(farm: Farm) -> str:
    if FarmUser.objects.filter(farm=farm).exists():
        return FarmUser.Role.WORKER
    return FarmUser.Role.OWNER


def assign_role_for_new_membership(user: FarmUser) -> None:
    if user.role:
        return
    user.role = role_for_new_membership(user.farm)
    user.auto_assigned = True


def save_new_membership(user: FarmUser, *args, **kwargs) -> None:
    auto_role = not user.role
    for attempt in range(MAX_ATTEMPTS):
        if auto_role:
            user.role = ""
        try:
            with transaction.atomic():
                Farm.objects.select_for_update().get(pk=user.farm_id)
                assign_role_for_new_membership(user)
                try:
                    with transaction.atomic():
                        super(FarmUser, user).save(*args, **kwargs)
                except IntegrityError:
                    if not auto_role or user.role != FarmUser.Role.OWNER:
                        raise
                    user.role = FarmUser.Role.WORKER
                    user.auto_assigned = True
                    super(FarmUser, user).save(*args, **kwargs)
            return
        except OperationalError as exc:
            if not is_retryable_operational_error(exc) or attempt == MAX_ATTEMPTS - 1:
                raise
            time.sleep(0.05 * (attempt + 1))
