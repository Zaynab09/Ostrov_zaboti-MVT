from django.db.models import Q
from django.utils import timezone


def medical_pets(queryset, user):
    if not user or not user.is_authenticated:
        return queryset.none()
    return queryset.filter(
        Q(owner=user) | Q(access_grants__user=user, access_grants__expires_at__gt=timezone.now())
    ).distinct()


def can_read_medical(pet, user):
    return bool(user and user.is_authenticated and (
        pet.owner_id == user.pk or pet.access_grants.filter(
            user=user, expires_at__gt=timezone.now()
        ).exists()
    ))


def can_write_medical(pet, user):
    """Владелец или врач, которому владелец разрешил вести карту."""
    return bool(user and user.is_authenticated and (pet.owner_id == user.pk or (user.role == "doctor" and pet.access_grants.filter(
        user=user, can_write=True, expires_at__gt=timezone.now()
    ).exists())))
