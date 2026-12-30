from .i18n import LANGUAGES, current_language


def site(request):
    from market.models import CartItem

    count = notifications = 0
    shelters = False
    if getattr(request, 'user', None) and request.user.is_authenticated:
        count = CartItem.objects.filter(cart__user=request.user).count()
        notifications = request.user.notifications.filter(read_at=None).count()
        shelters = is_admin(request.user) or request.user.role == 'shelter'
    return {'site_languages': LANGUAGES, 'site_language': current_language(), 'cart_count': count,
            'notification_count': notifications, 'has_shelter_crm': shelters,
            'is_site_admin': is_admin(getattr(request, 'user', None))}


def is_admin(user):
    return bool(user and user.is_authenticated and (user.is_superuser or user.role == 'admin'))
