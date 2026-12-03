"""Construcción de los informes.

Cada informe parte de las consultas de `accesos.alcance` (nunca de `Model.objects`), así que
solo incluye comunidades y registros que el usuario puede ver, y cada sección exige el permiso
de su módulo. El resultado es un diccionario genérico (indicadores, desgloses, columnas y filas)
que se muestra en pantalla, se imprime a PDF o se exporta a CSV y Excel.
"""
from dataclasses import dataclass, field
from urllib.parse import urlencode

from django.contrib.auth import get_user_model
from django.db.models import Avg, Count, Q, Sum
from django.urls import reverse
from django.utils import timezone

from accesos.alcance import (comunicados_de, comunidades_visibles, es_global, incidencias_de, mantenciones_de,
                             movimientos_de, tareas_de)
from comunicaciones.models import Comunicado
from finanzas.templatetags.finanzas_tags import clp
from finanzas.servicio import Periodo, categorias_visibles, pendientes_resumen, periodo_de, por_categoria, totales
from incidencias.models import Incidencia
from mantenciones.models import Mantencion, PlanMantencion
from operaciones.models import Tarea
from proveedores.models import CategoriaProveedor, Proveedor

LIMITE_FILAS = 2000


def nombre_usuario(u):
    if u is None:
        return ''
    return u.get_full_name() or u.username


def entero(valor):
    try:
        return int(valor)
    except (TypeError, ValueError):
        return None


@dataclass
class Filtros:
    comunidad: object = None
    periodo: Periodo = None
    categoria: str = ''
    responsable: int = None
    estado: str = ''
    tipo: str = ''
    prioridad: str = ''
    observaciones: str = ''

    @classmethod
    def desde(cls, datos, usuario):
        comunidades = comunidades_visibles(usuario)
        comunidad = comunidades.filter(pk=entero(datos.get('comunidad'))).first() if datos.get('comunidad') else None
        return cls(
            comunidad=comunidad, periodo=periodo_de(datos.get('periodo', '')),
            categoria=(datos.get('categoria') or '').strip()[:40], responsable=entero(datos.get('responsable')),
            estado=(datos.get('estado') or '').strip()[:20], tipo=(datos.get('tipo') or '').strip()[:20],
            prioridad=(datos.get('prioridad') or '').strip()[:20],
            observaciones=(datos.get('observaciones') or '').strip()[:1500],
        )

    def query(self, sin_periodo=False, **extra):
        datos = {'comunidad': self.comunidad.pk if self.comunidad else '',
                 'periodo': '' if sin_periodo else self.periodo.valor, 'categoria': self.categoria,
                 'responsable': self.responsable or '', 'estado': self.estado, 'tipo': self.tipo,
                 'prioridad': self.prioridad}
        datos.update(extra)
        return urlencode({k: v for k, v in datos.items() if v})

    def descripcion(self):
        partes = [self.comunidad.nombre if self.comunidad else 'Todas las comunidades', self.periodo.etiqueta]
        for nombre, valor in (('categoría', self.categoria), ('estado', self.estado), ('tipo', self.tipo),
                              ('prioridad', self.prioridad)):
            if valor:
                partes.append(f'{nombre} {valor}')
        if self.responsable:
            partes.append(f'responsable #{self.responsable}')
        return ' · '.join(partes)[:300]


@dataclass
class Resultado:
    indicadores: list = field(default_factory=list)   # dicts: etiqueta, valor, nota, tipo ('numero'|'clp'|'pct'|'dias')
    desgloses: list = field(default_factory=list)     # dicts: titulo, filas [(etiqueta, n)], total
    columnas: list = field(default_factory=list)      # (titulo, tipo) con tipo 'texto'|'fecha'|'numero'|'clp'
    filas: list = field(default_factory=list)         # listas de valores
    enlaces: list = field(default_factory=list)       # URL del registro de cada fila ('' si no hay)
    total_filas: int = 0
    opciones: dict = field(default_factory=dict)      # opciones de los selectores de filtro
    nota: str = ''

    def indicador(self, etiqueta, valor, nota='', tipo='numero', alerta=False):
        self.indicadores.append({'etiqueta': etiqueta, 'valor': valor, 'nota': nota, 'tipo': tipo, 'alerta': alerta})

    def desglose(self, titulo, filas):
        filas = [(etiqueta, n) for etiqueta, n in filas if n]
        self.desgloses.append({'titulo': titulo, 'filas': filas, 'total': sum(n for _, n in filas) or 0})

    def limitar(self):
        self.total_filas = len(self.filas)
        self.filas, self.enlaces = self.filas[:LIMITE_FILAS], self.enlaces[:LIMITE_FILAS]
        if self.total_filas > LIMITE_FILAS:
            self.nota = f'Se muestran las primeras {LIMITE_FILAS} de {self.total_filas} filas; acota los filtros.'
        return self


def porcentaje(parte, total):
    return round(parte * 100 / total) if total else None


def contar_por(consulta, campo, choices):
    nombres = dict(choices)
    return [(nombres.get(valor, valor or 'Sin dato'), n)
            for valor, n in consulta.order_by().values_list(campo).annotate(n=Count('pk', distinct=True))]


def responsables(consulta, campo='responsable'):
    Usuario = get_user_model()
    ids = consulta.order_by().exclude(**{f'{campo}__isnull': True}).values_list(campo, flat=True).distinct()
    return [(u.pk, nombre_usuario(u)) for u in Usuario.objects.filter(pk__in=list(ids)).order_by(
        'first_name', 'last_name', 'username')]


def en_comunidad(consulta, filtros, ruta='comunidad'):
    return consulta.filter(**{ruta: filtros.comunidad}) if filtros.comunidad else consulta


# ---------------------------------------------------------------------------
# Informes por módulo
# ---------------------------------------------------------------------------
def informe_operativo(usuario, filtros):
    hoy = timezone.localdate()
    p = filtros.periodo
    base = en_comunidad(tareas_de(usuario), filtros)
    r = Resultado(opciones={
        'categoria': Tarea.Categoria.choices, 'estado': Tarea.Estado.choices, 'prioridad': Tarea.Prioridad.choices,
        'responsable': responsables(base)})
    # Una tarea entra al período si se creó, vencía o se completó en él.
    consulta = base.filter(Q(creada__date__range=(p.desde, p.hasta)) | Q(fecha_limite__range=(p.desde, p.hasta))
                           | Q(completada_en__date__range=(p.desde, p.hasta)))
    if filtros.categoria in Tarea.Categoria.values:
        consulta = consulta.filter(categoria=filtros.categoria)
    if filtros.estado in Tarea.Estado.values:
        consulta = consulta.filter(estado=filtros.estado)
    if filtros.prioridad in Tarea.Prioridad.values:
        consulta = consulta.filter(prioridad=filtros.prioridad)
    if filtros.responsable:
        consulta = consulta.filter(responsable_id=filtros.responsable)
    consulta = consulta.distinct()

    tareas = list(consulta.select_related('comunidad', 'responsable', 'proveedor').order_by('fecha_limite', 'pk'))
    completadas = [t for t in tareas if t.estado == Tarea.Estado.COMPLETADA]
    abiertas = [t for t in tareas if t.estado in Tarea.ESTADOS_ABIERTOS]
    atrasadas = [t for t in abiertas if t.fecha_limite and t.fecha_limite < hoy]
    con_plazo = [t for t in completadas if t.fecha_limite and t.completada_en]
    a_tiempo = [t for t in con_plazo if timezone.localtime(t.completada_en).date() <= t.fecha_limite]
    r.indicador('Tareas del período', len(tareas), f'{len(abiertas)} abiertas')
    r.indicador('Completadas', len(completadas))
    r.indicador('Atrasadas', len(atrasadas), 'Abiertas con fecha límite vencida', alerta=bool(atrasadas))
    r.indicador('Cumplidas a tiempo', porcentaje(len(a_tiempo), len(con_plazo)),
                f'{len(a_tiempo)} de {len(con_plazo)} con plazo', tipo='pct')
    r.desglose('Por estado', contar_por(consulta, 'estado', Tarea.Estado.choices))
    r.desglose('Por categoría', contar_por(consulta, 'categoria', Tarea.Categoria.choices))
    r.desglose('Por prioridad', contar_por(consulta, 'prioridad', Tarea.Prioridad.choices))

    r.columnas = [('Código', 'texto'), ('Tarea', 'texto'), ('Comunidad', 'texto'), ('Categoría', 'texto'),
                  ('Prioridad', 'texto'), ('Responsable', 'texto'), ('Fecha límite', 'fecha'), ('Estado', 'texto'),
                  ('Completada', 'fecha')]
    for t in tareas:
        responsable = nombre_usuario(t.responsable) or (t.proveedor.nombre_visible if t.proveedor else '') \
            or t.proveedor_externo
        r.filas.append([t.codigo, t.titulo, t.comunidad.nombre, t.get_categoria_display(), t.get_prioridad_display(),
                        responsable, t.fecha_limite, t.get_estado_display(),
                        timezone.localtime(t.completada_en).date() if t.completada_en else None])
        r.enlaces.append(reverse('operaciones:detalle', args=[t.pk]))
    return r.limitar()


def informe_incidencias(usuario, filtros):
    p = filtros.periodo
    base = en_comunidad(incidencias_de(usuario), filtros)
    r = Resultado(opciones={
        'categoria': Incidencia.Categoria.choices, 'estado': Incidencia.Estado.choices,
        'prioridad': Incidencia.Prioridad.choices, 'tipo': Incidencia.Origen.choices,
        'responsable': responsables(base)})
    consulta = base.filter(fecha_reporte__date__range=(p.desde, p.hasta))
    if filtros.categoria in Incidencia.Categoria.values:
        consulta = consulta.filter(categoria=filtros.categoria)
    if filtros.estado in Incidencia.Estado.values:
        consulta = consulta.filter(estado=filtros.estado)
    if filtros.prioridad in Incidencia.Prioridad.values:
        consulta = consulta.filter(prioridad=filtros.prioridad)
    if filtros.tipo in Incidencia.Origen.values:
        consulta = consulta.filter(origen=filtros.tipo)
    if filtros.responsable:
        consulta = consulta.filter(responsable_id=filtros.responsable)

    incidencias = list(consulta.select_related('comunidad', 'unidad', 'responsable').order_by('fecha_reporte', 'pk'))
    abiertas = [i for i in incidencias if i.estado in Incidencia.ESTADOS_ABIERTOS]
    resueltas = [i for i in incidencias if i.resuelta_en]
    dias = [(i.resuelta_en - i.fecha_reporte).total_seconds() / 86400 for i in resueltas]
    r.indicador('Reportadas', len(incidencias))
    r.indicador('Abiertas', len(abiertas), 'Aún sin resolver', alerta=bool(abiertas))
    r.indicador('Resueltas o cerradas', len(resueltas),
                f'{porcentaje(len(resueltas), len(incidencias)) or 0}% de las reportadas')
    r.indicador('Tiempo medio de resolución', round(sum(dias) / len(dias), 1) if dias else None,
                'Desde el reporte hasta resolverla', tipo='dias')
    r.desglose('Por categoría', contar_por(consulta, 'categoria', Incidencia.Categoria.choices))
    r.desglose('Por estado', contar_por(consulta, 'estado', Incidencia.Estado.choices))
    r.desglose('Por prioridad', contar_por(consulta, 'prioridad', Incidencia.Prioridad.choices))

    r.columnas = [('Código', 'texto'), ('Incidencia', 'texto'), ('Comunidad', 'texto'), ('Ubicación', 'texto'),
                  ('Categoría', 'texto'), ('Prioridad', 'texto'), ('Reportada', 'fecha'), ('Responsable', 'texto'),
                  ('Estado', 'texto'), ('Días en resolver', 'numero')]
    for i in incidencias:
        resolucion = round((i.resuelta_en - i.fecha_reporte).total_seconds() / 86400, 1) if i.resuelta_en else None
        # El comité ve el estado general, no qué unidad reportó (dato personal del residente).
        con_unidad = i.unidad and not getattr(usuario, 'es_comite', False)
        ubicacion = i.ubicacion + (f' · unidad {i.unidad.identificador}' if con_unidad else '')
        r.filas.append([i.codigo, i.titulo, i.comunidad.nombre, ubicacion, i.get_categoria_display(),
                        i.get_prioridad_display(), timezone.localtime(i.fecha_reporte).date(),
                        nombre_usuario(i.responsable), i.get_estado_display(), resolucion])
        r.enlaces.append(reverse('incidencias:detalle', args=[i.pk]))
    return r.limitar()


def informe_mantenciones(usuario, filtros):
    hoy = timezone.localdate()
    p = filtros.periodo
    base = en_comunidad(mantenciones_de(usuario), filtros, 'plan__comunidad')
    r = Resultado(opciones={
        'categoria': PlanMantencion.Categoria.choices, 'estado': Mantencion.Estado.choices,
        'tipo': PlanMantencion.Tipo.choices, 'responsable': responsables(base)})
    consulta = base.filter(fecha_programada__range=(p.desde, p.hasta))
    if filtros.categoria in PlanMantencion.Categoria.values:
        consulta = consulta.filter(plan__categoria=filtros.categoria)
    if filtros.tipo in PlanMantencion.Tipo.values:
        consulta = consulta.filter(plan__tipo=filtros.tipo)
    if filtros.estado in Mantencion.Estado.values:
        consulta = consulta.filter(estado=filtros.estado)
    if filtros.responsable:
        consulta = consulta.filter(responsable_id=filtros.responsable)

    mantenciones = list(consulta.select_related('plan__comunidad', 'responsable', 'proveedor_registrado').order_by(
        'fecha_programada', 'pk'))
    vigentes = [m for m in mantenciones if m.estado != Mantencion.Estado.CANCELADA]
    completadas = [m for m in vigentes if m.estado == Mantencion.Estado.COMPLETADA]
    atrasadas = [m for m in vigentes if m.estado in Mantencion.ESTADOS_PENDIENTES and m.fecha_programada < hoy]
    vencidas = [m for m in vigentes if m.fecha_programada <= hoy]
    costo = sum(int(m.costo or 0) for m in completadas)
    r.indicador('Programadas', len(vigentes), f'{len(mantenciones) - len(vigentes)} canceladas')
    r.indicador('Completadas', len(completadas))
    r.indicador('Atrasadas', len(atrasadas), 'Fecha pasada y sin completar', alerta=bool(atrasadas))
    r.indicador('Cumplimiento', porcentaje(len([m for m in vencidas if m.estado == Mantencion.Estado.COMPLETADA]),
                                           len(vencidas)), 'Completadas de las que ya debían hacerse', tipo='pct')
    r.indicador('Costo ejecutado', costo, 'Suma del costo final registrado', tipo='clp')
    r.desglose('Por estado', contar_por(consulta, 'estado', Mantencion.Estado.choices))
    r.desglose('Por categoría', contar_por(consulta, 'plan__categoria', PlanMantencion.Categoria.choices))
    r.desglose('Por tipo', contar_por(consulta, 'plan__tipo', PlanMantencion.Tipo.choices))

    r.columnas = [('Fecha', 'fecha'), ('Mantención', 'texto'), ('Instalación', 'texto'), ('Comunidad', 'texto'),
                  ('Tipo', 'texto'), ('Responsable', 'texto'), ('Proveedor', 'texto'), ('Estado', 'texto'),
                  ('Ejecutada', 'fecha'), ('Costo', 'clp')]
    for m in mantenciones:
        proveedor = m.proveedor_registrado.nombre_visible if m.proveedor_registrado else m.proveedor
        r.filas.append([m.fecha_programada, m.plan.nombre, m.plan.instalacion, m.plan.comunidad.nombre,
                        m.plan.get_tipo_display(), nombre_usuario(m.responsable), proveedor, m.get_estado_display(),
                        m.fecha_ejecucion, int(m.costo) if m.costo is not None else None])
        r.enlaces.append(reverse('mantenciones:detalle', args=[m.pk]))
    return r.limitar()


def informe_proveedores(usuario, filtros):
    hoy = timezone.localdate()
    p = filtros.periodo
    proveedores = Proveedor.objects.all()
    if filtros.comunidad:
        proveedores = proveedores.filter(comunidades=filtros.comunidad)
    elif not es_global(usuario):
        proveedores = proveedores.filter(comunidades__in=comunidades_visibles(usuario))
    r = Resultado(opciones={'categoria': [(str(c.pk), c.nombre) for c in CategoriaProveedor.objects.filter(activa=True)],
                            'estado': Proveedor.Estado.choices})
    if entero(filtros.categoria):
        proveedores = proveedores.filter(categorias=entero(filtros.categoria))
    if filtros.estado in Proveedor.Estado.values:
        proveedores = proveedores.filter(estado=filtros.estado)
    proveedores = list(proveedores.distinct().prefetch_related('categorias').annotate(
        prom_cumplimiento=Avg('evaluaciones__cumplimiento'), prom_calidad=Avg('evaluaciones__calidad')).order_by(
        'nombre'))
    ids = [pv.pk for pv in proveedores]

    # Trabajos del período en comunidades visibles: tareas y mantenciones asignadas al proveedor.
    tareas = en_comunidad(tareas_de(usuario), filtros).filter(
        proveedor_id__in=ids, creada__date__range=(p.desde, p.hasta))
    mantenciones = en_comunidad(mantenciones_de(usuario), filtros, 'plan__comunidad').filter(
        proveedor_registrado_id__in=ids, fecha_programada__range=(p.desde, p.hasta)).exclude(
        estado=Mantencion.Estado.CANCELADA)
    trabajos, hechos = {}, {}
    for pk, estado in tareas.values_list('proveedor', 'estado'):
        trabajos[pk] = trabajos.get(pk, 0) + 1
        hechos[pk] = hechos.get(pk, 0) + (estado == Tarea.Estado.COMPLETADA)
    for pk, estado in mantenciones.values_list('proveedor_registrado', 'estado'):
        trabajos[pk] = trabajos.get(pk, 0) + 1
        hechos[pk] = hechos.get(pk, 0) + (estado == Mantencion.Estado.COMPLETADA)
    vencidos = dict(Proveedor.objects.filter(pk__in=ids, documentos__vence__lt=hoy).values_list('pk').annotate(
        n=Count('documentos', distinct=True)))

    notas = []
    r.columnas = [('Proveedor', 'texto'), ('RUT', 'texto'), ('Servicios', 'texto'), ('Estado', 'texto'),
                  ('Trabajos del período', 'numero'), ('Completados', 'numero'), ('Nota (1 a 5)', 'numero'),
                  ('Documentos vencidos', 'numero')]
    for pv in proveedores:
        nota = (round((pv.prom_cumplimiento + pv.prom_calidad) / 2, 1)
                if pv.prom_cumplimiento is not None else None)
        if nota is not None:
            notas.append(nota)
        r.filas.append([pv.nombre_visible, pv.rut_formateado, ', '.join(c.nombre for c in pv.categorias.all()),
                        pv.get_estado_display(), trabajos.get(pv.pk, 0), hechos.get(pv.pk, 0), nota,
                        vencidos.get(pv.pk, 0)])
        r.enlaces.append(reverse('proveedores:detalle', args=[pv.pk]))
    activos = sum(1 for pv in proveedores if pv.activo)
    con_vencidos = sum(1 for pv in proveedores if vencidos.get(pv.pk))
    r.indicador('Proveedores', len(proveedores), f'{activos} activos')
    r.indicador('Trabajos del período', sum(trabajos.values()), f'{sum(hechos.values())} completados')
    r.indicador('Nota promedio', round(sum(notas) / len(notas), 1) if notas else None, 'Cumplimiento y calidad',
                tipo='nota')
    r.indicador('Con documentos vencidos', con_vencidos, 'Revisar certificados y seguros', alerta=bool(con_vencidos))
    r.desglose('Trabajos por proveedor', sorted(((pv.nombre_visible, trabajos.get(pv.pk, 0)) for pv in proveedores),
                                                key=lambda f: -f[1])[:10])
    return r.limitar()


def informe_finanzas(usuario, filtros):
    p = filtros.periodo
    base = en_comunidad(movimientos_de(usuario), filtros)
    categorias = categorias_visibles(usuario)
    r = Resultado(opciones={
        'categoria': [(str(c.pk), f'{c.get_tipo_display()} · {c.nombre}') for c in categorias.order_by(
            'tipo', 'orden', 'nombre')],
        'tipo': [('ingreso', 'Ingresos'), ('egreso', 'Egresos')],
        'estado': [('pendiente', 'Pendiente'), ('pagado', 'Pagado o cobrado'), ('anulado', 'Anulado')]})
    filtrada = base
    if entero(filtros.categoria):
        filtrada = filtrada.filter(categoria_id=entero(filtros.categoria))
    if filtros.tipo in ('ingreso', 'egreso'):
        filtrada = filtrada.filter(tipo=filtros.tipo)
    if filtros.estado in ('pendiente', 'pagado', 'anulado'):
        filtrada = filtrada.filter(estado=filtros.estado)
    t = totales(filtrada, p)
    pend = pendientes_resumen(filtrada)
    r.indicador('Ingresos', t['ingresos'], f'Cobrado {clp(t["cobrado"])}', tipo='clp')
    r.indicador('Egresos', t['egresos'], f'Pagado {clp(t["pagado"])}', tipo='clp')
    r.indicador('Resultado', t['saldo'], 'Ingresos menos egresos del período', tipo='clp', alerta=t['saldo'] < 0)
    r.indicador('Vencidos', pend['vencidos'], 'Por pagar o cobrar con plazo cumplido (todos los períodos)',
                alerta=bool(pend['vencidos']))
    cats = por_categoria(filtrada, p)
    r.desglose('Ingresos por categoría', [(f['categoria__nombre'], f['total']) for f in cats['ingreso']])
    r.desglose('Egresos por categoría', [(f['categoria__nombre'], f['total']) for f in cats['egreso']])
    for d in r.desgloses:
        d['clp'] = True

    r.columnas = [('Fecha', 'fecha'), ('Código', 'texto'), ('Descripción', 'texto'), ('Comunidad', 'texto'),
                  ('Categoría', 'texto'), ('Tipo', 'texto'), ('Estado', 'texto'), ('Vence', 'fecha'),
                  ('Monto', 'clp')]
    movimientos = filtrada.filter(fecha__range=(p.desde, p.hasta)).select_related('comunidad', 'categoria').order_by(
        'fecha', 'pk')
    for m in movimientos:
        estado = 'Cobrado' if m.estado == 'pagado' and m.tipo == 'ingreso' else m.get_estado_display()
        r.filas.append([m.fecha, m.codigo, m.descripcion, m.comunidad.nombre, m.categoria.nombre, m.get_tipo_display(),
                        estado, m.vence, m.monto_con_signo])
        r.enlaces.append(reverse('finanzas:detalle', args=[m.pk]))
    if not usuario.has_perm('finanzas.ver_remuneraciones'):
        r.nota = 'No incluye remuneraciones (requieren un permiso específico).'
    return r.limitar()


def informe_general(usuario, filtros):
    """Una fila por comunidad con lo esencial de cada módulo que el usuario puede ver."""
    hoy = timezone.localdate()
    p = filtros.periodo
    rango = (p.desde, p.hasta)
    comunidades = list((comunidades_visibles(usuario).filter(pk=filtros.comunidad.pk) if filtros.comunidad
                        else comunidades_visibles(usuario)).order_by('nombre'))
    ids = [c.pk for c in comunidades]
    r = Resultado()
    columnas, datos = [('Comunidad', 'texto')], {}

    def agregar(titulo, tipo, valores):
        columnas.append((titulo, tipo))
        datos[titulo] = valores

    if usuario.has_perm('incidencias.view_incidencia'):
        inc = incidencias_de(usuario).filter(comunidad_id__in=ids)
        agregar('Incidencias reportadas', 'numero', dict(inc.filter(fecha_reporte__date__range=rango).order_by()
                                                         .values_list('comunidad').annotate(n=Count('pk'))))
        agregar('Incidencias abiertas', 'numero', dict(inc.filter(estado__in=Incidencia.ESTADOS_ABIERTOS).order_by()
                                                       .values_list('comunidad').annotate(n=Count('pk'))))
    if usuario.has_perm('operaciones.view_tarea'):
        tar = tareas_de(usuario).filter(comunidad_id__in=ids)
        agregar('Tareas completadas', 'numero', dict(tar.filter(completada_en__date__range=rango).order_by()
                                                     .values_list('comunidad').annotate(n=Count('pk'))))
        agregar('Tareas atrasadas', 'numero', dict(tar.filter(estado__in=Tarea.ESTADOS_ABIERTOS, fecha_limite__lt=hoy)
                                                   .order_by().values_list('comunidad').annotate(n=Count('pk'))))
    if usuario.has_perm('mantenciones.view_mantencion'):
        man = mantenciones_de(usuario).filter(plan__comunidad_id__in=ids, fecha_programada__range=rango).exclude(
            estado=Mantencion.Estado.CANCELADA)
        agregar('Mantenciones programadas', 'numero', dict(man.order_by().values_list('plan__comunidad').annotate(
            n=Count('pk'))))
        agregar('Mantenciones completadas', 'numero', dict(man.filter(estado=Mantencion.Estado.COMPLETADA).order_by()
                                                           .values_list('plan__comunidad').annotate(n=Count('pk'))))
    if usuario.has_perm('comunicaciones.view_comunicado'):
        com = comunicados_de(usuario).filter(estado=Comunicado.Estado.PUBLICADO, publicado_en__date__range=rango)
        agregar('Comunicados publicados', 'numero', dict(
            com.filter(comunidades__in=ids).order_by().values_list('comunidades').annotate(n=Count('pk', distinct=True))))
    if usuario.has_perm('finanzas.view_movimiento'):
        mov = movimientos_de(usuario).filter(comunidad_id__in=ids, fecha__range=rango).exclude(estado='anulado')
        agregar('Resultado financiero', 'clp', {
            c: (i or 0) - (e or 0) for c, i, e in mov.order_by().values_list('comunidad').annotate(
                i=Sum('monto', filter=Q(tipo='ingreso')), e=Sum('monto', filter=Q(tipo='egreso')))})

    r.columnas = columnas
    for c in comunidades:
        r.filas.append([c.nombre] + [datos[titulo].get(c.pk, 0) for titulo, _ in columnas[1:]])
        r.enlaces.append('')
    for i, (titulo, tipo) in enumerate(columnas[1:], start=1):
        if titulo in ('Incidencias reportadas', 'Incidencias abiertas', 'Tareas atrasadas', 'Mantenciones completadas',
                      'Comunicados publicados', 'Resultado financiero'):
            total = sum(f[i] for f in r.filas)
            if tipo == 'clp':
                alerta = total < 0
            else:
                alerta = titulo in ('Incidencias abiertas', 'Tareas atrasadas') and total > 0
            r.indicador(titulo, total, tipo=tipo, alerta=alerta)
    r.indicador('Comunidades', len(comunidades))
    r.indicadores.insert(0, r.indicadores.pop())
    if len(columnas) == 1:
        r.nota = 'Tu rol no tiene acceso a ningún módulo con datos para este resumen.'
    return r.limitar()


# ---------------------------------------------------------------------------
# Registro de informes disponibles
# ---------------------------------------------------------------------------
@dataclass
class Informe:
    slug: str
    titulo: str
    descripcion: str
    icono: str
    permiso: str
    construir: object
    filtros: tuple = ()
    etiquetas: dict = field(default_factory=dict)


INFORMES = {i.slug: i for i in [
    Informe('general', 'Resumen general', 'Lo esencial de cada comunidad: incidencias, tareas, mantenciones, '
            'comunicados y resultado financiero autorizado.', 'bi-grid-1x2', '', informe_general),
    Informe('operativo', 'Operativo', 'Tareas del período: cumplimiento de plazos, atrasos y carga por responsable.',
            'bi-list-check', 'operaciones.view_tarea', informe_operativo,
            ('categoria', 'estado', 'prioridad', 'responsable')),
    Informe('incidencias', 'Incidencias', 'Reportes del período por categoría y estado, y tiempo medio de resolución.',
            'bi-exclamation-diamond', 'incidencias.view_incidencia', informe_incidencias,
            ('categoria', 'estado', 'prioridad', 'tipo', 'responsable'), {'tipo': 'Origen'}),
    Informe('mantenciones', 'Mantenciones', 'Programadas, completadas y atrasadas, con cumplimiento y costo ejecutado.',
            'bi-tools', 'mantenciones.view_mantencion', informe_mantenciones,
            ('categoria', 'tipo', 'estado', 'responsable')),
    Informe('proveedores', 'Proveedores', 'Trabajos del período, evaluación y documentos vencidos por proveedor.',
            'bi-truck', 'proveedores.view_proveedor', informe_proveedores, ('categoria', 'estado')),
    Informe('finanzas', 'Finanzas', 'Ingresos, egresos y resultado por categoría, con el detalle de movimientos.',
            'bi-wallet2', 'finanzas.view_movimiento', informe_finanzas, ('tipo', 'categoria', 'estado')),
]}

ETIQUETAS_FILTRO = {'categoria': 'Categoría', 'estado': 'Estado', 'prioridad': 'Prioridad', 'tipo': 'Tipo',
                    'responsable': 'Responsable'}


def puede_ver(usuario, informe):
    return usuario.has_perm('informes.generar_informe') and (not informe.permiso or usuario.has_perm(informe.permiso))


def disponibles(usuario):
    return [i for i in INFORMES.values() if puede_ver(usuario, i)]


# ---------------------------------------------------------------------------
# Informe mensual de comunidad
# ---------------------------------------------------------------------------
def informe_mensual(usuario, comunidad, periodo, observaciones=''):
    """Secciones del informe mensual. Cada una aparece solo si el usuario tiene permiso sobre su módulo."""
    hoy = timezone.localdate()
    filtros = Filtros(comunidad=comunidad, periodo=periodo, observaciones=observaciones)
    secciones = {}
    for slug in ('incidencias', 'mantenciones', 'operativo', 'proveedores', 'finanzas'):
        informe = INFORMES[slug]
        if usuario.has_perm(informe.permiso):
            secciones[slug] = informe.construir(usuario, filtros)
    if 'proveedores' in secciones:  # solo los que trabajaron en el mes
        res = secciones['proveedores']
        pares = [(f, e) for f, e in zip(res.filas, res.enlaces) if f[4]]
        res.filas, res.enlaces = [f for f, _ in pares], [e for _, e in pares]

    comunicados = None
    if usuario.has_perm('comunicaciones.view_comunicado'):
        comunicados = list(comunicados_de(usuario).filter(
            comunidades=comunidad, estado=Comunicado.Estado.PUBLICADO,
            publicado_en__date__range=(periodo.desde, periodo.hasta)).order_by('publicado_en'))

    # Resumen ejecutivo: un indicador clave de cada sección.
    ejecutivo = []
    for slug, claves in (('incidencias', ((0, 'Incidencias reportadas'), (1, 'Incidencias abiertas'))),
                         ('mantenciones', ((1, 'Mantenciones completadas'), (3, 'Cumplimiento de mantenciones'))),
                         ('operativo', ((1, 'Tareas completadas'), (2, 'Tareas atrasadas'))),
                         ('finanzas', ((2, 'Resultado financiero'),))):
        if slug in secciones:
            ejecutivo += [{**secciones[slug].indicadores[i], 'etiqueta': etiqueta} for i, etiqueta in claves]
    if comunicados is not None:
        ejecutivo.append({'etiqueta': 'Comunicados publicados', 'valor': len(comunicados), 'nota': '',
                          'tipo': 'numero', 'alerta': False})

    actividad = []
    if 'operativo' in secciones:
        actividad.append(('Tareas creadas', tareas_de(usuario).filter(
            comunidad=comunidad, creada__date__range=(periodo.desde, periodo.hasta)).count()))
    if 'incidencias' in secciones:
        actividad.append(('Incidencias registradas', secciones['incidencias'].indicadores[0]['valor']))
    if usuario.has_perm('documentos.view_documento'):
        from accesos.alcance import documentos_de
        actividad.append(('Documentos cargados o actualizados', documentos_de(usuario).filter(
            comunidad=comunidad, actualizado__date__range=(periodo.desde, periodo.hasta)).count()))
    if comunicados is not None:
        actividad.append(('Comunicados publicados', len(comunicados)))
    if 'finanzas' in secciones:
        actividad.append(('Movimientos financieros registrados', len(secciones['finanzas'].filas)))

    # Acciones pendientes: lo abierto hoy, sin importar el período.
    pendientes = []
    if 'incidencias' in secciones:
        n = incidencias_de(usuario).filter(comunidad=comunidad, estado__in=Incidencia.ESTADOS_ABIERTOS).count()
        if n:
            pendientes.append(f'{n} incidencia{"s" if n != 1 else ""} abierta{"s" if n != 1 else ""}.')
    if 'operativo' in secciones:
        n = tareas_de(usuario).filter(comunidad=comunidad, estado__in=Tarea.ESTADOS_ABIERTOS,
                                      fecha_limite__lt=hoy).count()
        if n:
            pendientes.append(f'{n} tarea{"s" if n != 1 else ""} con plazo vencido.')
    if 'mantenciones' in secciones:
        n = mantenciones_de(usuario).filter(plan__comunidad=comunidad, estado__in=Mantencion.ESTADOS_PENDIENTES,
                                            fecha_programada__lt=hoy).count()
        if n:
            pendientes.append(f'{n} mantención{"es" if n != 1 else ""} atrasada{"s" if n != 1 else ""}.')
        n = mantenciones_de(usuario).filter(plan__comunidad=comunidad,
                                            estado=Mantencion.Estado.POR_CONFIRMAR).count()
        if n:
            pendientes.append(f'{n} fecha{"s" if n != 1 else ""} de mantención por confirmar.')
    if 'finanzas' in secciones:
        n = movimientos_de(usuario).filter(comunidad=comunidad, estado='pendiente', vence__lt=hoy).count()
        if n:
            pendientes.append(f'{n} pago{"s" if n != 1 else ""} o cobro{"s" if n != 1 else ""} vencido{"s" if n != 1 else ""}.')
    return {'comunidad': comunidad, 'periodo': periodo, 'secciones': secciones, 'comunicados': comunicados,
            'ejecutivo': ejecutivo, 'actividad': actividad, 'pendientes': pendientes,
            'observaciones': observaciones, 'generado': timezone.localtime()}
