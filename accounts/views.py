from django.contrib import messages
from django.contrib.auth import login
from django.contrib.auth.decorators import login_required
from django.db import transaction
from django.db.models import Q
from django.http import Http404
from django.shortcuts import redirect, render
from django.views.decorators.cache import never_cache

from animals.models import Animal
from core.i18n import tr
from core.images import photo_response
from core.utils import notify
from .forms import ProfileForm, RegisterForm
from .models import Profile
from .tasks import send_welcome_email_task


def register(request):
    if request.user.is_authenticated:
        return redirect('profile')
    form = RegisterForm(request.POST or None)
    if request.method == 'POST' and form.is_valid():
        with transaction.atomic():
            user = form.save()
            notify(send_welcome_email_task, user.email, user.username)
        login(request, user)
        messages.success(request, tr('Аккаунт создан'))
        return redirect('profile')
    return render(request, 'accounts/register.html', {'form': form})


@login_required
@never_cache
def profile(request):
    user = request.user
    saved = [int(key) for key in user.saved_animals.values_list('key', flat=True) if key.isascii() and key.isdecimal()]
    visible = Q(story__is_approved=True) | Q(story__author=user)
    return render(request, 'accounts/profile.html', {
        'profile': Profile.objects.get_or_create(user=user)[0],
        'saved_animals': Animal.objects.filter(pk__in=saved),
        'favorites': user.favorites.select_related('product'),
        'orders': user.orders.prefetch_related('items__product').order_by('-pk')[:5],
        'visits': user.appointments.select_related('pet', 'doctor__user')[:5],
        'applications': user.foster_applications.select_related('animal')[:5],
        'pets': user.pets.order_by('-pk'),
        'animals': user.added_animals.all()[:5],
        'notices': user.lost_found_posts.all()[:5],
        'stories': user.stories.all()[:5],
        'comments': user.story_comments.filter(visible).select_related('story').order_by('-pk')[:5],
        'product_reviews': user.review_user.select_related('product')[:5],
        'doctor_reviews': user.doctor_reviews.select_related('doctor__user')[:5],
        'support': user.animal_support.select_related('animal').order_by('-pk')[:5],
        'payments': user.payments.filter(status='paid', fund__isnull=False)[:5],
        'followups': user.followups.filter(is_active=True).select_related('animal'),
        'subscriptions': user.mapsubscription_set.all(),
        'stats': {
            'orders': user.orders.count(), 'visits': user.appointments.count(),
            'applications': user.foster_applications.count(),
            'favorites': len(saved) + user.favorites.count(),
        },
    })


@login_required
def edit_profile(request):
    row, _ = Profile.objects.get_or_create(user=request.user)
    form = ProfileForm(request.POST or None, request.FILES or None, instance=row)
    if request.method == 'POST' and form.is_valid():
        with transaction.atomic():
            form.save()
        messages.success(request, tr('Профиль сохранён'))
        return redirect('profile')
    return render(request, 'form_page.html', {'form': form, 'title': 'Настройки профиля', 'back': '/profile/'})


@login_required
@never_cache
def profile_photo(request):
    row = Profile.objects.filter(user=request.user).first()
    if not row or not row.avatar:
        raise Http404
    return photo_response(row.avatar)


def reset_sent(request):
    return render(request, 'accounts/reset_sent.html')
