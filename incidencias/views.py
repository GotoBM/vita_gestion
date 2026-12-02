import mimetypes

from django.contrib import messages
from django.contrib.auth.decorators import login_required, permission_required
from django.core.exceptions import PermissionDenied
from django.core.paginator import Paginator
from django.db import transaction
from django.db.models import Count, Q
from django.http import FileResponse, Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.http import require_POST

from comunidades.models import Comunidad
from accesos.alcance import (
    comunidades_de, incidencias_de, limitar_comunidades, limitar_unidades, residentes_de,
)
from .forms import CambioEstadoForm, ComentarioForm, FotosForm, IncidenciaForm
from .models import FotoIncidencia, HistorialIncidencia, Incidencia

E = Incidencia.Estado


def registrar(incidencia, usuario, accion):
    HistorialIncidencia.objects.create(incidencia=incidencia, usuario=usuario, accion=accion[:200])


def puede_actualizar(usuario, incidencia):
    """Quien tiene permiso de edición, o el responsable asignado."""
    return usuario.has_perm('incidencias.change_incidencia') or incidencia.responsable_id == usuario.pk


def guardar_fotos(incidencia, archivos, usuario, tipo, descripcion=''):
    for archivo in archivos:
        FotoIncidencia.objects.create(
            incidencia=incidencia, archivo=archivo, tipo=tipo, descripcion=descripcion, subida_por=usuario)


def limitar_form(form, usuario):
    """Comunidad, unidad y residente: solo opciones de las comunidades del usuario."""
    limitar_comunidades(form, usuario)
    limitar_unidades(form, usuario)
    if 'residente' in form.fields:
        form.fields['residente'].queryset = form.fields['residente'].queryset.filter(
            pk__in=residentes_de(usuario).values('pk'))
    return form


def entero_o_none(valor):
    try:
        numero = int(valor)
    except (TypeError, ValueError):
        return None
    return numero if numero > 0 else None


@login_required
def lista(request):
    q = request.GET.get('q', '').strip()
    comunidad_id = entero_o_none(request.GET.get('comunidad'))
    estado = request.GET.get('estado', '')
    prioridad = request.GET.get('prioridad', '')
    categoria = request.GET.get('categoria', '')

    base = incidencias_de(request.user).select_related('comunidad', 'responsable', 'residente')
    if comunidad_id:
        base = base.filter(comunidad_id=comunidad_id)
    if q:
        base = base.filter(
            Q(titulo__icontains=q) | Q(descripcion__icontains=q) | Q(ubicacion__icontains=q)
            | Q(reportante_nombre__icontains=q) | Q(comunidad__nombre__icontains=q)
        )

    inicio_mes = timezone.localdate().replace(day=1)
    indicadores = base.aggregate(
        abiertas=Count('pk', filter=Q(estado__in=Incidencia.ESTADOS_ABIERTOS)),
        urgentes=Count('pk', filter=Q(estado__in=Incidencia.ESTADOS_ABIERTOS, prioridad='urgente')),
        en_resolucion=Count('pk', filter=Q(estado=E.EN_RESOLUCION)),
        resueltas_mes=Count('pk', filter=Q(estado__in=[E.RESUELTA, E.CERRADA], resuelta_en__date__gte=inicio_mes)),
    )

    incidencias = base.annotate(num_fotos=Count('fotos'))
    if estado in E.values:
        incidencias = incidencias.filter(estado=estado)
    elif estado == 'abiertas':
        incidencias = incidencias.filter(estado__in=Incidencia.ESTADOS_ABIERTOS)
    if prioridad in Incidencia.Prioridad.values:
        incidencias = incidencias.filter(prioridad=prioridad)
    if categoria in Incidencia.Categoria.values:
        incidencias = incidencias.filter(categoria=categoria)

    filtros = request.GET.copy()
    filtros.pop('page', None)
    page_obj = Paginator(incidencias.order_by('-fecha_reporte', '-id'), 15).get_page(request.GET.get('page'))
    return render(request, 'incidencias/lista.html', {
        'incidencias': page_obj, 'page_obj': page_obj, 'total': page_obj.paginator.count,
        'q': q, 'comunidad_id': comunidad_id, 'estado': estado, 'prioridad': prioridad, 'categoria': categoria,
        'indicadores': indicadores, 'filtros_qs': filtros.urlencode(),
        'comunidades': comunidades_de(request.user).order_by('nombre'),
        'estados': E.choices, 'prioridades': Incidencia.Prioridad.choices,
        'categorias': Incidencia.Categoria.choices,
        'admin_section': 'incidencias',
    })


@login_required
@permission_required('incidencias.add_incidencia', raise_exception=True)
def crear(request):
    form = limitar_form(IncidenciaForm(request.POST or None, request.FILES or None,
                                       initial={'comunidad': entero_o_none(request.GET.get('comunidad'))}), request.user)
    if form.is_valid():
        with transaction.atomic():
            incidencia = form.save(commit=False)
            incidencia.registrada_por = request.user
            if incidencia.responsable_id:
                incidencia.estado = E.ASIGNADA
            incidencia.save()
            fotos = form.cleaned_data.get('fotos') or []
            guardar_fotos(incidencia, fotos, request.user, FotoIncidencia.Tipo.ANTES)
            registrar(incidencia, request.user, 'Registró la incidencia'
                      + (f' con {len(fotos)} fotografía{"s" if len(fotos) != 1 else ""}' if fotos else ''))
        messages.success(request, f'Incidencia {incidencia.codigo} registrada.')
        return redirect('incidencias:detalle', pk=incidencia.pk)
    return render(request, 'incidencias/form.html', {
        'form': form, 'titulo': 'Reportar incidencia', 'admin_section': 'incidencias',
    })


@login_required
def detalle(request, pk):
    incidencia = get_object_or_404(
        incidencias_de(request.user).select_related(
            'comunidad', 'unidad', 'residente', 'responsable', 'registrada_por'), pk=pk)
    fotos = list(incidencia.fotos.select_related('subida_por'))
    tareas = list(incidencia.tareas.select_related('responsable'))
    mantenciones = list(incidencia.mantenciones.select_related('plan'))
    return render(request, 'incidencias/detalle.html', {
        'incidencia': incidencia,
        'fotos_por_tipo': [
            (nombre, [f for f in fotos if f.tipo == valor]) for valor, nombre in FotoIncidencia.Tipo.choices
        ],
        'total_fotos': len(fotos),
        'tareas': tareas, 'mantenciones': mantenciones, 'total_vinculos': len(tareas) + len(mantenciones),
        'comentarios': incidencia.comentarios.select_related('autor'),
        'historial': incidencia.historial.select_related('usuario')[:30],
        'comentario_form': ComentarioForm(),
        'fotos_form': FotosForm(),
        'estados': E.choices,
        'puede_actualizar': puede_actualizar(request.user, incidencia),
        'admin_section': 'incidencias',
    })


@login_required
@permission_required('incidencias.change_incidencia', raise_exception=True)
def editar(request, pk):
    incidencia = get_object_or_404(incidencias_de(request.user), pk=pk)
    form = limitar_form(IncidenciaForm(request.POST or None, instance=incidencia), request.user)
    if form.is_valid():
        cambios = [form.fields[c].label for c in form.changed_data]
        form.save()
        if cambios:
            registrar(incidencia, request.user, 'Editó: ' + ', '.join(cambios))
        messages.success(request, 'Incidencia actualizada.')
        return redirect('incidencias:detalle', pk=pk)
    return render(request, 'incidencias/form.html', {
        'form': form, 'incidencia': incidencia, 'titulo': f'Editar {incidencia.codigo}',
        'admin_section': 'incidencias',
    })


@login_required
@require_POST
def cambiar_estado(request, pk):
    incidencia = get_object_or_404(incidencias_de(request.user), pk=pk)
    if not puede_actualizar(request.user, incidencia):
        raise PermissionDenied
    form = CambioEstadoForm(request.POST)
    if not form.is_valid():
        for errores in form.errors.values():
            for error in errores:
                messages.error(request, error)
        return redirect('incidencias:detalle', pk=pk)

    nuevo = form.cleaned_data['estado']
    if nuevo == incidencia.estado:
        messages.info(request, 'La incidencia ya estaba en ese estado.')
        return redirect('incidencias:detalle', pk=pk)
    if nuevo == E.CERRADA and not request.user.has_perm('incidencias.change_incidencia'):
        raise PermissionDenied  # el cierre definitivo lo hace la administración

    anterior = incidencia.get_estado_display()
    ahora = timezone.now()
    incidencia.estado = nuevo
    if nuevo == E.RESUELTA:
        incidencia.resuelta_en = ahora
    elif nuevo == E.CERRADA:
        incidencia.resuelta_en = incidencia.resuelta_en or ahora
        incidencia.cerrada_en = ahora
    elif nuevo in Incidencia.ESTADOS_ABIERTOS:
        incidencia.resuelta_en = incidencia.cerrada_en = None  # reabierta
    incidencia.justificacion = form.cleaned_data['justificacion'].strip() if nuevo == E.NO_PROCEDE else ''
    incidencia.save()

    accion = f'Cambió el estado de {anterior} a {incidencia.get_estado_display()}'
    if nuevo == E.NO_PROCEDE:
        accion += f' (justificación: {incidencia.justificacion})'
    registrar(incidencia, request.user, accion)
    messages.success(request, f'Estado actualizado a {incidencia.get_estado_display()}.')
    return redirect('incidencias:detalle', pk=pk)


@login_required
@require_POST
def subir_fotos(request, pk):
    incidencia = get_object_or_404(incidencias_de(request.user), pk=pk)
    if not puede_actualizar(request.user, incidencia):
        raise PermissionDenied
    form = FotosForm(request.POST, request.FILES)
    if form.is_valid():
        fotos = form.cleaned_data['fotos']
        tipo = form.cleaned_data['tipo']
        guardar_fotos(incidencia, fotos, request.user, tipo, form.cleaned_data['descripcion'])
        etiqueta = dict(FotoIncidencia.Tipo.choices)[tipo].lower()
        registrar(incidencia, request.user, f'Agregó {len(fotos)} fotografía{"s" if len(fotos) != 1 else ""} ({etiqueta})')
        messages.success(request, 'Fotografías agregadas.')
    else:
        for errores in form.errors.values():
            for error in errores:
                messages.error(request, error)
    return redirect(reverse('incidencias:detalle', args=[pk]) + '#fotos')


@login_required
def foto(request, pk, foto_id):
    """Entrega una fotografía privada solo a usuarios con sesión."""
    foto = get_object_or_404(FotoIncidencia, pk=foto_id, incidencia__in=incidencias_de(request.user), incidencia_id=pk)
    try:
        archivo = foto.archivo.open('rb')
    except FileNotFoundError:
        raise Http404('La fotografía ya no está disponible.')
    tipo, _ = mimetypes.guess_type(foto.archivo.name)
    respuesta = FileResponse(archivo, content_type=tipo or 'application/octet-stream')
    respuesta['Cache-Control'] = 'private, max-age=3600'
    respuesta['X-Content-Type-Options'] = 'nosniff'
    return respuesta


@login_required
@require_POST
def eliminar_foto(request, pk, foto_id):
    if not request.user.has_perm('incidencias.delete_fotoincidencia'):
        raise PermissionDenied
    foto = get_object_or_404(FotoIncidencia, pk=foto_id, incidencia__in=incidencias_de(request.user), incidencia_id=pk)
    foto.archivo.delete(save=False)
    foto.delete()
    registrar(foto.incidencia, request.user, f'Eliminó una fotografía ({foto.get_tipo_display().lower()})')
    messages.success(request, 'Fotografía eliminada.')
    return redirect(reverse('incidencias:detalle', args=[pk]) + '#fotos')


@login_required
@require_POST
def comentar(request, pk):
    incidencia = get_object_or_404(incidencias_de(request.user), pk=pk)
    form = ComentarioForm(request.POST)
    if form.is_valid() and form.cleaned_data['texto'].strip():
        comentario = form.save(commit=False)
        comentario.incidencia, comentario.autor = incidencia, request.user
        comentario.save()
        registrar(incidencia, request.user, 'Agregó un comentario')
        messages.success(request, 'Comentario agregado.')
    else:
        messages.error(request, 'El comentario no puede estar vacío.')
    return redirect(reverse('incidencias:detalle', args=[pk]) + '#comentarios')
