"""Что можно показывать в открытых объявлениях."""
import re

from .geography import DISTRICTS


def district_label(notice):
    if notice.district in DISTRICTS:
        return notice.district
    if notice.location in ('Парк', 'Сквер', 'Рынок'):
        return notice.location
    return next((d for d in DISTRICTS if d.casefold() in notice.location.casefold()), 'Душанбе')


def public_text(text):
    """Скрыть координаты, номера домов и квартир в свободном тексте."""
    return re.sub(r'\b\d+[\w.,/–-]*', '…', text)
