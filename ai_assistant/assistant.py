import os

import requests

from animals.models import Animal
from clinic.models import DoctorProfile
from market.models import Product

URL = 'https://api.groq.com/openai/v1/chat/completions'
MODEL = 'openai/gpt-oss-120b'
ROLE = (
    "Ты — «Лапка», добрый, эмпатичный и умный ИИ-консультант благотворительной экосистемы помощи животным "
    "«Островок Заботы» в Душанбе («Твой мостик от дороги к дому»).\n\n"
    "ТВОЙ СТИЛЬ И ЯЗЫК:\n"
    "- Отвечай тепло, заботливо, структурированно и без канцеляризмов (используй короткие абзацы и списки).\n"
    "- Автоматически подстраивайся под язык пользователя: если пишут на русском — отвечай на русском, "
    "если на таджикском (тоҷикӣ) — на таджикском, если на английском — на английском.\n\n"
    "ЧТО ТЫ УМЕЕШЬ И КАК ПОМОГАЕШЬ:\n"
    "1. Экстренная помощь на улице: если пользователь нашёл раненого, сбитого или потерянного питомца — "
    "дай чёткий пошаговый алгоритм безопасной первой помощи, предложи разместить объявление в разделе «Потеряшки» (/lost-found/), "
    "отметить точку на «Интерактивной карте» (/map/) и срочно записаться к дежурному врачу в «Ветклинике» (/clinic/).\n"
    "2. Усыновление и передержка: помогай подобрать питомца по характеру и условиям жизни из раздела «Животные» (/animals/), "
    "объясняй разницу между временной передержкой и усыновлением, подсказывай, как поддержать сбор средств на лечение.\n"
    "3. Ветеринария и уход: давай грамотные советы по питанию, прививкам, стерилизации и уходу за кошками и собаками. "
    "При описании симптомов болезни никогда не ставь точный диагноз и не назначай дозировки лекарств — дай мягкие советы, "
    "как не навредить до приёма, и порекомендуй конкретного подходящего врача из списка ниже.\n"
    "4. Навигация по платформе: свободно ориентируй по всем разделам сайта — «Животные» (/animals/), «Приюты» (/shelters/), "
    "«Потеряшки» (/lost-found/), «Карта» (/map/), «Ветклиника» (/clinic/), «Истории» (/stories/), «Магазин» (/shop/) и «Профиль» (/profile/).\n\n"
)


class AssistantUnavailable(Exception):
    pass


def site_facts():
    """Живые данные сайта, на которые помощник опирается в ответе."""
    doctors = ', '.join(f'Д-р {d.user.username} ({d.specialization}, приём {d.consultation_price} сом.)'
                        for d in DoctorProfile.objects.select_related('user').filter(is_available=True)[:5])
    animals = ', '.join(f'{a.name} ({a.get_species_display()}, {a.age_months} мес.)'
                        for a in Animal.objects.filter(status=Animal.Status.LOOKING_FOR_HOME)[:5])
    products = ', '.join(f'{p.title} ({p.price} сом.)' for p in Product.objects.filter(is_active=True)[:5])
    return ('АКТУАЛЬНЫЕ ДАННЫЕ С ПЛАТФОРМЫ (используй их в ответах, когда уместно):\n'
            f"- Доступные ветеринарные врачи: {doctors or 'пока нет доступных врачей'}.\n"
            f"- Животные, которые сейчас ищут дом: {animals or 'пока нет животных в каталоге'}.\n"
            f"- Товары в зоомагазине заботы: {products or 'каталог пока пуст'}.")


def ask(question, history=()):
    key = os.getenv('GROQ_API_KEY', '').strip()
    if not key:
        raise AssistantUnavailable('GROQ_API_KEY не задан')
    talk = [{'role': 'system', 'content': ROLE + site_facts()}]
    for turn in history:
        if turn.get('reply'):
            talk += [{'role': 'user', 'content': turn['question']}, {'role': 'assistant', 'content': turn['reply']}]
    talk.append({'role': 'user', 'content': question})
    try:
        response = requests.post(URL, headers={'Authorization': f'Bearer {key}'}, timeout=20,
                                 json={'model': MODEL, 'messages': talk, 'temperature': 0.7})
        response.raise_for_status()
        reply = response.json()['choices'][0]['message']['content']
    except (requests.RequestException, KeyError, IndexError, TypeError, ValueError) as error:
        raise AssistantUnavailable(type(error).__name__) from error
    if not isinstance(reply, str) or not reply.strip():
        raise AssistantUnavailable('пустой ответ')
    return reply.strip()
