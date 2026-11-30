from django import template

register = template.Library()


@register.filter
def pesos(valor):
    """Formatea un monto en pesos chilenos: 1234567 -> $1.234.567. Vacío si no hay valor."""
    if valor in (None, ''):
        return ''
    try:
        numero = int(round(float(valor)))
    except (TypeError, ValueError):
        return valor
    signo = '-' if numero < 0 else ''
    return f'{signo}${abs(numero):,}'.replace(',', '.')
