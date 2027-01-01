from django.db import transaction

from herd.models import Farm, FarmUser


def role_for_new_membership(farm: Farm) -> str:
    if FarmUser.objects.filter(farm=farm).exists():
        return FarmUser.Role.WORKER
    return FarmUser.Role.OWNER


def assign_role_for_new_membership(user: FarmUser) -> None:
    if user.role:
        return
    user.role = role_for_new_membership(user.farm)


def save_new_membership(user: FarmUser, *args, **kwargs) -> None:
    with transaction.atomic():
        Farm.objects.select_for_update().get(pk=user.farm_id)
        assign_role_for_new_membership(user)
        super(FarmUser, user).save(*args, **kwargs)
