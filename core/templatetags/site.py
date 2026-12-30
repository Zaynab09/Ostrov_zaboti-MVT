from django import template

from core.i18n import tr as translate

register = template.Library()


@register.simple_tag(takes_context=True)
def query(context, **changes):
    """Текущие параметры адреса с изменениями: {% query page=2 %}."""
    params = context['request'].GET.copy()
    for key, value in changes.items():
        if value in (None, ''):
            params.pop(key, None)
        else:
            params[key] = value
    return '?' + params.urlencode()


@register.filter
def stars(value):
    value = round(float(value or 0))
    return '★' * value + '☆' * (5 - value)


@register.filter
def age(months):
    months = int(months or 0)
    years, rest = divmod(months, 12)
    if not years:
        return f"{rest} {translate('мес.')}"
    text = f"{years} {translate('г.')}"
    return f"{text} {rest} {translate('мес.')}" if rest else text


@register.filter
def money(value):
    value = value or 0
    text = f'{value:,.2f}'.replace(',', ' ')
    return f"{text.removesuffix('.00')} {translate('сом.')}"
