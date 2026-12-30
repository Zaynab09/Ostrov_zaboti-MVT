"""Перевод интерфейса: русский текст служит ключом словаря."""
import json
from contextvars import ContextVar
from functools import lru_cache
from pathlib import Path

from django.utils import translation

LANGUAGES = (('ru', 'RU'), ('tg', 'TJ'), ('en', 'EN'))
CODES = {code for code, _ in LANGUAGES}
COOKIE = 'site_language'
_current = ContextVar('site_language', default='ru')
_folder = Path(__file__).parent / 'locale_data'


@lru_cache
def dictionary(code):
    words = {}
    for name in (f'{code}.json', f'{code}_extra.json'):
        file = _folder / name
        if file.exists():
            words.update(json.loads(file.read_text(encoding='utf-8')))
    return words


def current_language():
    return _current.get()


def tr(text):
    if text is None:
        return ''
    text = str(text)
    code = _current.get()
    if code == 'ru':
        return text
    key = text.strip()
    return text.replace(key, dictionary(code).get(key, key)) if key else text


class LanguageMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        code = request.COOKIES.get(COOKIE)
        code = code if code in CODES else 'ru'
        token = _current.set(code)
        # Встроенные сообщения Django тоже выводятся на выбранном языке.
        with translation.override(code):
            try:
                return self.get_response(request)
            finally:
                _current.reset(token)
