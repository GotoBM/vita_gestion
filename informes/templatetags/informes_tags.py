from datetime import date, datetime

from django import template

from finanzas.templatetags.finanzas_tags import clp

register = template.Library()


def miles(n):
    if isinstance(n, float):
        entero, decimal = f'{n:,.1f}'.split('.')
        return entero.replace(',', '.') + (f',{decimal}' if decimal != '0' else '')
    return f'{n:,}'.replace(',', '.')


@register.filter
def valor(v, tipo='numero'):
    """Formato de un valor del informe según su tipo de columna o indicador."""
    if v is None or v == '':
        return '—'
    if tipo == 'clp':
        return clp(v)
    if tipo == 'pct':
        return f'{v}%'
    if tipo == 'dias':
        return f'{miles(v)} día{"s" if v != 1 else ""}'
    if isinstance(v, datetime):
        return v.strftime('%d-%m-%Y %H:%M')
    if isinstance(v, date):
        return v.strftime('%d-%m-%Y')
    if isinstance(v, (int, float)) and not isinstance(v, bool):
        return miles(v)
    return v


@register.filter
def celdas(fila, columnas):
    """[(valor_formateado, tipo)] para recorrer una fila junto a sus columnas."""
    return [(valor(v, tipo), tipo) for v, (_, tipo) in zip(fila, columnas)]


@register.filter
def proporcion(parte, total):
    try:
        return max(2, round(parte * 100 / total)) if total else 0
    except (TypeError, ZeroDivisionError):
        return 0


class Numerador:
    """Numera secciones que pueden omitirse sin dejar saltos (1, 2, 3...)."""
    def __init__(self):
        self.n = 0

    def siguiente(self):
        self.n += 1
        return self.n


@register.simple_tag
def numerador():
    return Numerador()
