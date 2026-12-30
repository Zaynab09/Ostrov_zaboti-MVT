"""QR-паспорт: настройки владельца и открытая страница для нашедшего."""
from io import BytesIO

import qrcode
from django.conf import settings
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.db import transaction
from django.http import FileResponse, Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.utils.crypto import salted_hmac
from qrcode.image.svg import SvgPathFillImage

from core.i18n import tr
from core.images import photo_response, private
from core.utils import notify
from .forms import FoundReportForm, PrivacyForm
from .models import PassportReportLimit, Pet, PetPrivacySettings
from .tasks import notify_found


def public_settings(slug):
    return get_object_or_404(PetPrivacySettings.objects.select_related('pet', 'pet__owner'), published=True, pet__public_slug=slug)


def passport_url(request, pet):
    route = reverse('pet-passport-page', args=[pet.public_slug])
    origin = settings.PET_PASSPORT_ORIGIN.rstrip('/')
    return origin + route if origin else request.build_absolute_uri(route)


@login_required
def passport_settings(request, pk):
    pet = get_object_or_404(Pet, pk=pk, owner=request.user)
    row, _ = PetPrivacySettings.objects.get_or_create(pet=pet)
    form = PrivacyForm(request.POST or None, instance=row)
    if request.method == 'POST' and form.is_valid():
        form.save()
        messages.success(request, tr('Паспорт сохранён'))
        return redirect('passport-settings', pk)
    return private(render(request, 'clinic/passport_settings.html', {'form': form, 'pet': pet, 'saved': PetPrivacySettings.objects.get(pet=pet),
                                                                     'url': passport_url(request, pet)}))


@login_required
def qr(request, pk, extension):
    pet = get_object_or_404(Pet, pk=pk, owner=request.user)
    if extension not in ('png', 'svg'):
        raise Http404
    code = qrcode.QRCode(error_correction=qrcode.constants.ERROR_CORRECT_Q, box_size=32, border=4)
    code.add_data(passport_url(request, pet))
    code.make(fit=True)
    output = BytesIO()
    code.make_image(**({'image_factory': SvgPathFillImage} if extension == 'svg' else {})).save(output)
    output.seek(0)
    return private(FileResponse(output, as_attachment='download' in request.GET, filename=f'pet-passport.{extension}'))


def limited(key, limit, now):
    """Посчитать сообщение. True, если лимит за час исчерпан."""
    key = salted_hmac('pet-passport-report-limit', key, algorithm='sha256').hexdigest()
    bucket, _ = PassportReportLimit.objects.select_for_update().get_or_create(key=key, defaults={'window_started': now})
    if (now - bucket.window_started).total_seconds() >= 3600:
        bucket.window_started, bucket.count = now, 0
    if bucket.count >= limit:
        return True
    bucket.count += 1
    bucket.save(update_fields=['window_started', 'count'])
    return False


def public_card(request, slug):
    config = public_settings(slug)
    form = FoundReportForm(request.POST or None)
    if request.method == 'POST':
        if not config.accept_reports:
            raise Http404
        if form.is_valid():
            now = timezone.now()
            with transaction.atomic():
                blocked = limited('source:' + request.META.get('REMOTE_ADDR', ''), 120, now) or limited(f'pet:{slug}', 8, now)
                if not blocked:
                    form.instance.pet = config.pet
                    notify(notify_found, form.save().pk)
            if blocked:
                form.add_error(None, tr('Слишком много сообщений. Попробуйте позже.'))
                return private(render(request, 'clinic/passport.html', {'config': config, 'pet': config.pet, 'form': form}, status=429))
            messages.success(request, tr('Спасибо! Владелец получит ваше сообщение.'))
            return redirect('pet-passport-page', slug)
    return private(render(request, 'clinic/passport.html', {'config': config, 'pet': config.pet, 'form': form}))


def public_photo(request, slug):
    config = public_settings(slug)
    if not config.show_photo or not config.pet.photo:
        raise Http404
    return photo_response(config.pet.photo)
