from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.db.models import Q
from django.shortcuts import get_object_or_404, redirect, render

from core.i18n import tr
from core.utils import post_action
from . import service, vision
from .forms import SearchForm
from .models import Match


@login_required
def photo_search(request):
    """Загруженное для поиска фото нигде не сохраняется."""
    ready = vision.is_ready()
    form = SearchForm(request.POST or None, request.FILES or None)
    results = None
    if ready and request.method == 'POST' and form.is_valid():
        photo = form.cleaned_data['photo']
        photo.seek(0)
        results = service.search(photo, form.cleaned_data['species'])
    return render(request, 'finder/search.html', {'form': form, 'results': results, 'ready': ready})


@post_action
def review_match(request, pk):
    """Автор любого из двух объявлений отвечает, его ли это питомец."""
    row = get_object_or_404(Match.objects.filter(Q(lost__author=request.user) | Q(found__author=request.user)), pk=pk)
    status = request.POST.get('status')
    if status in (Match.Status.CONFIRMED, Match.Status.DISMISSED):
        row.status = status
        row.save(update_fields=['status'])
    mine, other = (row.lost, row.found) if row.lost.author_id == request.user.pk else (row.found, row.lost)
    if status == Match.Status.CONFIRMED:
        messages.success(request, tr('Напишите автору и договоритесь о встрече. Когда питомец вернётся домой, завершите поиск.'))
        return redirect('notice', other.pk)
    return redirect('notice', mine.pk)
