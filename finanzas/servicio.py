"""Cálculos del módulo: períodos, totales, presupuesto versus real y morosidad.

Todos reciben consultas ya filtradas por `accesos.alcance.movimientos_de`, de modo que
los totales nunca incluyen comunidades ajenas ni remuneraciones sin permiso.
"""
import calendar
from dataclasses import dataclass
from datetime import date

from django.db.models import Count, Max, Min, Q, Sum
from django.utils import timezone

from .models import CategoriaFinanciera, Movimiento, PresupuestoLinea, RegistroFinanzas, Tipo

E = Movimiento.Estado
MESES = ['enero', 'febrero', 'marzo', 'abril', 'mayo', 'junio', 'julio', 'agosto', 'septiembre', 'octubre',
         'noviembre', 'diciembre']


@dataclass
class Periodo:
    valor: str      # '2026-12' o '2026'
    desde: date
    hasta: date
    anual: bool

    @property
    def etiqueta(self):
        return f'Año {self.desde.year}' if self.anual else f'{MESES[self.desde.month - 1].capitalize()} {self.desde.year}'

    @property
    def anio(self):
        return self.desde.year

    @property
    def meses(self):
        return 12 if self.anual else 1

    def anterior(self):
        if self.anual:
            return periodo_de(str(self.anio - 1))
        mes = self.desde.month - 1 or 12
        anio = self.anio - (1 if self.desde.month == 1 else 0)
        return periodo_de(f'{anio}-{mes:02d}')

    def siguiente(self):
        if self.anual:
            return periodo_de(str(self.anio + 1))
        mes = self.desde.month % 12 + 1
        anio = self.anio + (1 if self.desde.month == 12 else 0)
        return periodo_de(f'{anio}-{mes:02d}')


def periodo_de(valor):
    """'YYYY-MM' (mes) o 'YYYY' (año). Cualquier otra cosa: el mes actual."""
    hoy = timezone.localdate()
    try:
        if valor and len(valor) == 4:
            anio = int(valor)
            if 2000 <= anio <= 2100:
                return Periodo(str(anio), date(anio, 1, 1), date(anio, 12, 31), True)
        elif valor and len(valor) == 7 and valor[4] == '-':
            anio, mes = int(valor[:4]), int(valor[5:])
            if 2000 <= anio <= 2100 and 1 <= mes <= 12:
                return Periodo(valor, date(anio, mes, 1), date(anio, mes, calendar.monthrange(anio, mes)[1]), False)
    except ValueError:
        pass
    return periodo_de(f'{hoy.year}-{hoy.month:02d}')


def registrar(usuario, accion, comunidad=None, movimiento=None):
    RegistroFinanzas.objects.create(usuario=usuario, accion=accion[:250], movimiento=movimiento,
                                    comunidad=comunidad or (movimiento.comunidad if movimiento else None))


def vigentes(movimientos):
    return movimientos.exclude(estado=E.ANULADO)


def totales(movimientos, periodo):
    """Ingresos, egresos y saldo del período (devengado: por fecha del movimiento)."""
    del_periodo = vigentes(movimientos).filter(fecha__range=(periodo.desde, periodo.hasta))
    sumas = del_periodo.aggregate(
        ingresos=Sum('monto', filter=Q(tipo=Tipo.INGRESO), default=0),
        egresos=Sum('monto', filter=Q(tipo=Tipo.EGRESO), default=0),
        cobrado=Sum('monto', filter=Q(tipo=Tipo.INGRESO, estado=E.PAGADO), default=0),
        pagado=Sum('monto', filter=Q(tipo=Tipo.EGRESO, estado=E.PAGADO), default=0),
        cantidad=Count('pk'),
    )
    sumas['saldo'] = sumas['ingresos'] - sumas['egresos']
    sumas['flujo'] = sumas['cobrado'] - sumas['pagado']
    return sumas


def pendientes_resumen(movimientos):
    """Pendientes de todos los períodos (no dependen del selector de período)."""
    hoy = timezone.localdate()
    pendientes = movimientos.filter(estado=E.PENDIENTE)
    return pendientes.aggregate(
        por_pagar=Sum('monto', filter=Q(tipo=Tipo.EGRESO), default=0),
        por_pagar_vencido=Sum('monto', filter=Q(tipo=Tipo.EGRESO, vence__lt=hoy), default=0),
        por_cobrar=Sum('monto', filter=Q(tipo=Tipo.INGRESO), default=0),
        por_cobrar_vencido=Sum('monto', filter=Q(tipo=Tipo.INGRESO, vence__lt=hoy), default=0),
        vencidos=Count('pk', filter=Q(vence__lt=hoy)),
    )


def por_categoria(movimientos, periodo):
    filas = vigentes(movimientos).filter(fecha__range=(periodo.desde, periodo.hasta)).values(
        'categoria', 'categoria__nombre', 'tipo').annotate(total=Sum('monto'), n=Count('pk')).order_by(
        'tipo', '-total')
    return {Tipo.INGRESO: [f for f in filas if f['tipo'] == Tipo.INGRESO],
            Tipo.EGRESO: [f for f in filas if f['tipo'] == Tipo.EGRESO]}


def categorias_visibles(usuario):
    categorias = CategoriaFinanciera.objects.all()
    if not usuario.has_perm('finanzas.ver_remuneraciones'):
        categorias = categorias.exclude(restringida=True)
    return categorias


def presupuesto_vs_real(usuario, movimientos, comunidad_ids, periodo):
    """Por categoría: presupuesto del período (anual o anual/12) contra lo real devengado."""
    lineas = PresupuestoLinea.objects.filter(comunidad_id__in=comunidad_ids, anio=periodo.anio,
                                             categoria__in=categorias_visibles(usuario))
    presupuestado = {}
    for categoria_id, monto in lineas.values_list('categoria').annotate(total=Sum('monto')):
        presupuestado[categoria_id] = round(monto * periodo.meses / 12)
    real = dict(vigentes(movimientos).filter(fecha__range=(periodo.desde, periodo.hasta)).values_list(
        'categoria').annotate(total=Sum('monto')))
    filas = []
    for categoria in categorias_visibles(usuario).filter(Q(pk__in=presupuestado) | Q(pk__in=real)):
        p, r = presupuestado.get(categoria.pk, 0), real.get(categoria.pk, 0)
        ejecucion = round(r * 100 / p) if p else None
        if categoria.tipo == Tipo.EGRESO:
            alerta = ejecucion is not None and ejecucion > 100
        else:
            alerta = ejecucion is not None and ejecucion < 90
        filas.append({'categoria': categoria, 'presupuesto': p, 'real': r, 'diferencia': r - p,
                      'ejecucion': ejecucion, 'barra': min(ejecucion or 0, 100), 'alerta': alerta})
    return filas


def morosidad(movimientos):
    """Deuda de gastos comunes vencida por unidad (todos los períodos)."""
    hoy = timezone.localdate()
    filas = movimientos.filter(
        tipo=Tipo.INGRESO, categoria__es_gasto_comun=True, estado=E.PENDIENTE, vence__lt=hoy, unidad__isnull=False,
    ).values('unidad', 'unidad__identificador', 'unidad__torre', 'comunidad__nombre').annotate(
        deuda=Sum('monto'), cuotas=Count('pk'), desde=Min('vence'), ultima=Max('vence')).order_by('-deuda')
    for f in filas:
        f['dias'] = (hoy - f['desde']).days
    return list(filas)


def gastos_comunes(movimientos, periodo):
    """Cobro del período por unidad: emitido, pagado y pendiente."""
    filas = vigentes(movimientos).filter(
        tipo=Tipo.INGRESO, categoria__es_gasto_comun=True, fecha__range=(periodo.desde, periodo.hasta),
    ).values('unidad', 'unidad__identificador', 'unidad__torre', 'comunidad__nombre').annotate(
        emitido=Sum('monto'), pagado=Sum('monto', filter=Q(estado=E.PAGADO), default=0),
    ).order_by('comunidad__nombre', 'unidad__torre', 'unidad__identificador')
    filas = list(filas)
    for f in filas:
        f['pendiente'] = f['emitido'] - f['pagado']
    total_emitido = sum(f['emitido'] for f in filas)
    total_pagado = sum(f['pagado'] for f in filas)
    return {
        'filas': filas, 'emitido': total_emitido, 'pagado': total_pagado, 'pendiente': total_emitido - total_pagado,
        'recaudacion': round(total_pagado * 100 / total_emitido) if total_emitido else None,
    }
