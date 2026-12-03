"""Portal del comité (/comite/).

Cada sección depende de lo que la administración habilitó para esa comunidad (PermisoComite).
Los informes se arman con los mismos cálculos del módulo Informes, sobre una vista del usuario
limitada a la comunidad y a las secciones habilitadas, y se les quitan los nombres de
responsables, las unidades de quien reportó y, sin finanzas habilitadas, los costos.
"""
from datetime import timedelta

from django.contrib.auth.decorators import login_required
from django.db.models import Q
from django.http import Http404
from django.shortcuts import get_object_or_404, render
from django.utils import timezone

from documentos.models import Documento
from finanzas.servicio import periodo_de
from incidencias.models import Incidencia
from informes.models import RegistroInforme
from informes.reportes import Filtros, informe_incidencias, informe_mantenciones, informe_mensual
from mantenciones.models import Mantencion
from .acceso import comunicados_publicados, comunidad_comite, limpiar_para_comite, vista_comite
from .archivos import servir


def contexto(request, seccion):
    comunidades, comunidad, permisos = comunidad_comite(request, seccion if seccion != 'inicio' else None)
    return {'portal': 'comite', 'seccion': seccion, 'comunidades': comunidades, 'comunidad': comunidad,
            'permisos': permisos, 'qs': f'comunidad={comunidad.pk}'}


def periodo(request, por_defecto_anterior=False):
    valor = request.GET.get('periodo', '')
    if len(valor) == 7:
        return periodo_de(valor)
    actual = periodo_de('')
    return actual.anterior() if por_defecto_anterior else actual


def comunicados_de(comunidad):
    return comunicados_publicados().filter(comunidades=comunidad).distinct().order_by('-publicado_en')


def documentos_de(comunidad):
    return Documento.objects.filter(
        estado=Documento.Estado.VIGENTE,
        visibilidad__in=[Documento.Visibilidad.COMITE, Documento.Visibilidad.RESIDENTES],
    ).filter(Q(comunidad=comunidad) | Q(comunidad__isnull=True)).select_related('comunidad')


@login_required
def inicio(request):
    ctx = contexto(request, 'inicio')
    comunidad, permisos = ctx['comunidad'], ctx['permisos']
    hoy = timezone.localdate()
    if permisos.incidencias:
        incidencias = Incidencia.objects.filter(comunidad=comunidad)
        ctx['incidencias'] = {
            'abiertas': incidencias.filter(estado__in=Incidencia.ESTADOS_ABIERTOS).count(),
            'mes': incidencias.filter(fecha_reporte__date__gte=hoy.replace(day=1)).count(),
            'resueltas_mes': incidencias.filter(resuelta_en__date__gte=hoy.replace(day=1)).count(),
        }
    if permisos.mantenciones:
        ctx['mantenciones'] = Mantencion.objects.filter(
            plan__comunidad=comunidad, estado__in=Mantencion.ESTADOS_PENDIENTES,
            fecha_programada__lte=hoy + timedelta(days=45),
        ).exclude(estado=Mantencion.Estado.POR_CONFIRMAR).select_related('plan').order_by('fecha_programada')[:6]
    if permisos.comunicados:
        ctx['comunicados'] = comunicados_de(comunidad)[:4]
    if permisos.documentos:
        ctx['n_documentos'] = documentos_de(comunidad).count()
    return render(request, 'portales/comite/inicio.html', ctx)


@login_required
def comunicados(request):
    ctx = contexto(request, 'comunicados')
    ctx['comunicados'] = comunicados_de(ctx['comunidad'])[:100]
    return render(request, 'portales/comite/comunicados.html', ctx)


@login_required
def comunicado(request, pk):
    ctx = contexto(request, 'comunicados')
    ctx['c'] = get_object_or_404(comunicados_de(ctx['comunidad']), pk=pk)
    return render(request, 'portales/comunicado.html', ctx)


@login_required
def adjunto(request, pk, adjunto_id):
    ctx = contexto(request, 'comunicados')
    c = get_object_or_404(comunicados_de(ctx['comunidad']), pk=pk)
    adj = get_object_or_404(c.adjuntos, pk=adjunto_id)
    return servir(adj.archivo, adj.nombre_original, request, adj.previsualizable)


@login_required
def documentos(request):
    ctx = contexto(request, 'documentos')
    ctx['documentos'] = documentos_de(ctx['comunidad']).prefetch_related('versiones').order_by('categoria', 'nombre')
    return render(request, 'portales/documentos.html', ctx)


@login_required
def documento(request, pk):
    ctx = contexto(request, 'documentos')
    doc = get_object_or_404(documentos_de(ctx['comunidad']), pk=pk)
    version = doc.version_actual
    if version is None:
        raise Http404
    return servir(version.archivo, version.nombre_original, request, version.previsualizable)


def informe_modulo(request, seccion, construir, titulo):
    ctx = contexto(request, seccion)
    comunidad, permisos = ctx['comunidad'], ctx['permisos']
    p = periodo(request)
    vista = vista_comite(request.user, comunidad, permisos)
    r = limpiar_para_comite(construir(vista, Filtros(comunidad=comunidad, periodo=p)), con_costos=permisos.finanzas)
    ctx.update({'r': r, 'filas': list(zip(r.filas, r.enlaces)), 'periodo': p, 'titulo': titulo,
                'periodo_anterior': p.anterior().valor, 'periodo_siguiente': p.siguiente().valor})
    return render(request, 'portales/comite/modulo.html', ctx)


@login_required
def incidencias(request):
    return informe_modulo(request, 'incidencias', informe_incidencias, 'Estado de incidencias')


@login_required
def mantenciones(request):
    return informe_modulo(request, 'mantenciones', informe_mantenciones, 'Mantenciones')


@login_required
def informe(request):
    ctx = contexto(request, 'informes')
    comunidad, permisos = ctx['comunidad'], ctx['permisos']
    p = periodo(request, por_defecto_anterior=True)
    datos = informe_mensual(vista_comite(request.user, comunidad, permisos), comunidad, p)
    for slug in ('incidencias', 'mantenciones'):
        if slug in datos['secciones']:
            limpiar_para_comite(datos['secciones'][slug], con_costos=permisos.finanzas)
    datos['ejecutivo'] = [k for k in datos['ejecutivo'] if k['tipo'] != 'clp' or permisos.finanzas]
    imprimir = request.GET.get('formato') == 'pdf'
    RegistroInforme.objects.create(
        usuario=request.user, informe='mensual', titulo='Informe mensual (portal del comité)',
        formato=RegistroInforme.Formato.PDF if imprimir else RegistroInforme.Formato.PANTALLA,
        comunidad=comunidad, periodo=p.valor)
    ctx.update(datos)
    ctx.update({'periodo_anterior': p.anterior().valor, 'periodo_siguiente': p.siguiente().valor})
    return render(request, 'informes/imprimir_mensual.html' if imprimir else 'portales/comite/informe.html', ctx)
