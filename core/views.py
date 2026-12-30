from django.shortcuts import render
from django.views.decorators.http import require_POST

from animals.models import Animal, LostFound, Shelter
from story.models import Story
from .i18n import CODES, COOKIE
from .utils import go_back


def home(request):
    return render(request, 'home.html', {
        'pets': Animal.objects.exclude(status=Animal.Status.ADOPTED).order_by('-is_popular', '-created_at')[:5],
        'notices': LostFound.objects.filter(is_resolved=False)[:3],
        'stories': Story.objects.filter(is_approved=True).select_related('author')[:3],
        'counts': {
            'animals': Animal.objects.exclude(status=Animal.Status.ADOPTED).count(),
            'homes': Animal.objects.filter(status=Animal.Status.ADOPTED).count(),
            'shelters': Shelter.objects.count(),
        },
    })


@require_POST
def set_language(request):
    response = go_back(request, 'home')
    code = request.POST.get('language')
    if code in CODES:
        response.set_cookie(COOKIE, code, max_age=365 * 24 * 3600, samesite='Lax')
    return response
