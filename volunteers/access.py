from functools import wraps

from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.shortcuts import redirect

from accounts.models import User
from core.utils import is_admin
from .models import ShelterStaff, VolunteerProfile


def managed_shelters(user):
    return ShelterStaff.objects.filter(user=user).values('shelter_id')


def can_manage(user, shelter_id):
    return is_admin(user) or (user.is_authenticated and user.role == User.Role.SHELTER
                              and managed_shelters(user).filter(shelter_id=shelter_id).exists())


def is_manager(user, shelter_id):
    """Менеджер приюта, а не просто сотрудник: ведёт финансы и список сотрудников."""
    return is_admin(user) or (can_manage(user, shelter_id)
                              and managed_shelters(user).filter(shelter_id=shelter_id, position=ShelterStaff.Position.MANAGER).exists())


def shelter_team(shelter_id):
    """Кому сообщать новости приюта. Если сотрудников нет, администраторам сайта."""
    team = User.objects.filter(is_active=True, role=User.Role.SHELTER, shelter_memberships__shelter_id=shelter_id) if shelter_id else User.objects.none()
    return list(team) or list(User.objects.filter(is_active=True, role=User.Role.ADMIN))


def is_staff(user):
    return is_admin(user) or (user.is_authenticated and user.role == User.Role.SHELTER and managed_shelters(user).exists())


def is_member(user):
    return is_staff(user) or (user.is_authenticated and user.role == User.Role.VOLUNTEER)


def is_volunteer(user):
    return user.is_authenticated and user.role == User.Role.VOLUNTEER


def require_shelter(user, shelter_id):
    if not can_manage(user, shelter_id):
        raise PermissionDenied


def guarded(check):
    def decorator(view):
        @wraps(view)
        @login_required
        def wrapper(request, *args, **kwargs):
            if not check(request.user):
                raise PermissionDenied
            return view(request, *args, **kwargs)
        return wrapper
    return decorator


member_required = guarded(is_member)
staff_required = guarded(is_staff)


def profile_required(view):
    """Волонтёр с заполненной анкетой. Анкета попадает в request.volunteer."""
    @guarded(is_volunteer)
    def wrapper(request, *args, **kwargs):
        request.volunteer = VolunteerProfile.objects.filter(user=request.user).first()
        if request.volunteer is None:
            return redirect('volunteer-profile')
        return view(request, *args, **kwargs)
    return wraps(view)(wrapper)
