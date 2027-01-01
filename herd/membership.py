import time

from django.db import IntegrityError, OperationalError, transaction

from herd.models import Farm, FarmUser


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
    last_error = None
    for attempt in range(8):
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
            last_error = exc
            time.sleep(0.05 * (attempt + 1))
    raise last_error
