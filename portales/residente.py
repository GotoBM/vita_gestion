"""Portal de residentes (/mi-comunidad/).

El residente ve los comunicados que le corresponden, los documentos que la administración
publicó para residentes, las mantenciones próximas de sus comunidades y solo sus propias
incidencias. No tiene acceso a Finanzas ni a datos de otros residentes (ver PortalesMiddleware).
"""
from datetime import timedelta

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.db import transaction
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone

from incidencias.models import FotoIncidencia, HistorialIncidencia, Incidencia
from mantenciones.models import Mantencion
from .acceso import (comunicados_residente, comunidades_residente, documentos_residente, relaciones_vigentes,
                     residente_actual)
from .archivos import servir
from .forms import IncidenciaResidenteForm, PerfilResidenteForm

MANT_VISIBLES = (Mantencion.Estado.PROGRAMADA, Mantencion.Estado.EN_EJECUCION)


def contexto(request, seccion):
    residente = residente_actual(request)
    relaciones = list(relaciones_vigentes(residente))
    return {'residente': residente, 'relaciones': relaciones, 'seccion': seccion, 'portal': 'residente',
            'comunidades': list(comunidades_residente(relaciones))}


def mantenciones_proximas(comunidades, dias=60):
    hoy = timezone.localdate()
    return Mantencion.objects.filter(
        plan__comunidad__in=comunidades, estado__in=MANT_VISIBLES,
        fecha_programada__range=(hoy, hoy + timedelta(days=dias)),
    ).select_related('plan__comunidad').order_by('fecha_programada')


def mis_incidencias(residente):
    return Incidencia.objects.filter(residente=residente).select_related('comunidad', 'unidad')


@login_required
def inicio(request):
    ctx = contexto(request, 'inicio')
    ctx.update({
        'comunicados': comunicados_residente(ctx['relaciones'])[:4],
        'mantenciones': mantenciones_proximas(ctx['comunidades'])[:6],
        'incidencias': mis_incidencias(ctx['residente']).order_by('-fecha_reporte')[:5],
    })
    return render(request, 'portales/residente/inicio.html', ctx)


@login_required
def comunicados(request):
    ctx = contexto(request, 'comunicados')
    ctx['comunicados'] = comunicados_residente(ctx['relaciones'])
    return render(request, 'portales/residente/comunicados.html', ctx)


def comunicado_visible(ctx, pk):
    comunicado = next((c for c in comunicados_residente(ctx['relaciones']) if c.pk == pk), None)
    if comunicado is None:
        raise Http404
    return comunicado


@login_required
def comunicado(request, pk):
    ctx = contexto(request, 'comunicados')
    ctx['c'] = comunicado_visible(ctx, pk)
    return render(request, 'portales/comunicado.html', ctx)


@login_required
def adjunto(request, pk, adjunto_id):
    ctx = contexto(request, 'comunicados')
    adj = get_object_or_404(comunicado_visible(ctx, pk).adjuntos, pk=adjunto_id)
    return servir(adj.archivo, adj.nombre_original, request, adj.previsualizable)


@login_required
def documentos(request):
    ctx = contexto(request, 'documentos')
    ctx['documentos'] = documentos_residente(ctx['relaciones']).prefetch_related('versiones').order_by(
        'categoria', 'nombre')
    return render(request, 'portales/documentos.html', ctx)


@login_required
def documento(request, pk):
    ctx = contexto(request, 'documentos')
    doc = get_object_or_404(documentos_residente(ctx['relaciones']), pk=pk)
    version = doc.version_actual
    if version is None:
        raise Http404
    return servir(version.archivo, version.nombre_original, request, version.previsualizable)


@login_required
def incidencias(request):
    ctx = contexto(request, 'incidencias')
    ctx['incidencias'] = mis_incidencias(ctx['residente']).order_by('-fecha_reporte')
    return render(request, 'portales/residente/incidencias.html', ctx)


@login_required
def reportar(request):
    ctx = contexto(request, 'incidencias')
    if not ctx['relaciones']:
        messages.error(request, 'No tienes una unidad vigente asociada. Contacta a la administración.')
        return redirect('portal_residente:incidencias')
    form = IncidenciaResidenteForm(request.POST or None, request.FILES or None, relaciones=ctx['relaciones'])
    if form.is_valid():
        residente = ctx['residente']
        with transaction.atomic():
            incidencia = form.save(commit=False)
            incidencia.comunidad = incidencia.unidad.comunidad
            incidencia.origen = Incidencia.Origen.RESIDENTE
            incidencia.residente = residente
            incidencia.reportante_nombre = residente.nombre_completo[:150]
            incidencia.registrada_por = request.user
            incidencia.save()
            fotos = form.cleaned_data.get('fotos') or []
            for archivo in fotos:
                FotoIncidencia.objects.create(incidencia=incidencia, archivo=archivo, tipo=FotoIncidencia.Tipo.ANTES,
                                              subida_por=request.user)
            HistorialIncidencia.objects.create(
                incidencia=incidencia, usuario=request.user,
                accion='Reportada desde el portal de residentes' + (f' con {len(fotos)} foto(s)' if fotos else ''))
        messages.success(request, f'Recibimos tu reporte {incidencia.codigo}. Te avisaremos de su avance aquí.')
        return redirect('portal_residente:incidencia', pk=incidencia.pk)
    ctx['form'] = form
    return render(request, 'portales/residente/reportar.html', ctx)


@login_required
def incidencia(request, pk):
    ctx = contexto(request, 'incidencias')
    inc = get_object_or_404(mis_incidencias(ctx['residente']).prefetch_related('fotos'), pk=pk)
    ctx['inc'] = inc
    return render(request, 'portales/residente/incidencia.html', ctx)


@login_required
def foto(request, pk, foto_id):
    ctx = contexto(request, 'incidencias')
    f = get_object_or_404(FotoIncidencia, pk=foto_id, incidencia_id=pk, incidencia__residente=ctx['residente'])
    return servir(f.archivo, f.archivo.name.rsplit('/', 1)[-1], request, True)


@login_required
def perfil(request):
    ctx = contexto(request, 'perfil')
    form = PerfilResidenteForm(request.POST or None, instance=ctx['residente'])
    if form.is_valid():
        form.save()
        messages.success(request, 'Tus datos quedaron guardados.')
        return redirect('portal_residente:perfil')
    ctx['form'] = form
    return render(request, 'portales/residente/perfil.html', ctx)
