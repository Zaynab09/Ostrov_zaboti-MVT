"""Перевод готовой страницы.

В шаблонах текст написан по-русски. Если посетитель выбрал другой язык,
мы находим в готовом HTML знакомые фразы и заменяем их словами из словаря.
"""
import re
from html import escape, unescape

from .i18n import current_language, dictionary

# Код, стили и поля ввода не трогаем: там может быть текст пользователя.
SKIP = re.compile(r'(<(script|style|textarea)\b.*?</\2>)', re.S)
TEXT = re.compile(r'>([^<>]*[А-Яа-яЁё][^<>]*)<')
ATTRIBUTE = re.compile(r'\b(placeholder|title|aria-label|data-confirm)="([^"]*)"')
# Фраза без значков и чисел по краям: «← Назад», «Участников: 5».
EDGES = re.compile(r'^([^А-Яа-яЁё]*)(.*?)([^А-Яа-яЁё]*)$', re.S)


def translate_phrase(text, words):
    """Перевести одну фразу. Незнакомый текст остаётся как есть."""
    if text.strip() in words:
        return text.replace(text.strip(), words[text.strip()])
    before, phrase, after = EDGES.match(text).groups()
    return before + words.get(phrase, phrase) + after


def translate_text(text, words):
    text = unescape(text)
    if text.strip() in words:
        return translate_phrase(text, words)
    # В одном теге бывает несколько фраз: на разных строках или через « · ».
    parts = re.split(r'(\n| · )', text)
    return ''.join(translate_phrase(part, words) for part in parts)


def translate_page(html, language):
    words = dictionary(language)

    def text(match):
        return '>' + escape(translate_text(match[1], words), quote=False) + '<'

    def attribute(match):
        return f'{match[1]}="{escape(translate_text(match[2], words))}"'

    result, position = [], 0
    for block in SKIP.finditer(html):
        result += [ATTRIBUTE.sub(attribute, TEXT.sub(text, html[position:block.start()])), block[0]]
        position = block.end()
    result.append(ATTRIBUTE.sub(attribute, TEXT.sub(text, html[position:])))
    return ''.join(result)


class TranslatePageMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        response = self.get_response(request)
        language = current_language()
        is_page = response.get('Content-Type', '').startswith('text/html') and not response.streaming
        if language != 'ru' and is_page and not request.path.startswith('/admin/'):
            response.content = translate_page(response.content.decode(), language).encode()
        return response
