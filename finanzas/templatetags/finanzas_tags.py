from django import template

register = template.Library()


@register.filter
def clp(valor):
    """Formato de pesos chilenos: $1.234.567 (negativos con signo)."""
    if valor is None or valor == '':
        return '—'
    try:
        numero = int(round(float(valor)))
    except (TypeError, ValueError):
        return valor
    texto = f'{abs(numero):,}'.replace(',', '.')
    return f'-${texto}' if numero < 0 else f'${texto}'


@register.filter
def porcentaje(parte, total):
    try:
        return round(parte * 100 / total) if total else None
    except (TypeError, ValueError):
        return None
