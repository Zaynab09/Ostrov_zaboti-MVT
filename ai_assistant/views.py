import logging

from django.shortcuts import redirect, render
from django.views.decorators.http import require_POST

from core.i18n import tr
from .assistant import AssistantUnavailable, ask
from .forms import QuestionForm

logger = logging.getLogger(__name__)
KEEP = 10


def chat(request):
    """Переписка хранится в сессии, поэтому каждый видит только свою."""
    turns = request.session.get('chat', [])
    form = QuestionForm(request.POST or None)
    if request.method == 'POST' and form.is_valid():
        question = form.cleaned_data['message']
        turn = {'question': question}
        try:
            turn['reply'] = ask(question, turns[-4:])
        except AssistantUnavailable as error:
            logger.warning('ИИ-помощник недоступен: %s', error)
            turn['error'] = tr('Помощник временно недоступен. Попробуйте чуть позже.')
        request.session['chat'] = (turns + [turn])[-KEEP:]
        return redirect('chat')
    return render(request, 'ai_assistant/chat.html', {'turns': turns, 'form': form})


@require_POST
def clear(request):
    request.session.pop('chat', None)
    return redirect('chat')
