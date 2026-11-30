"""Portal limitado del proveedor.

El proveedor solo ve los trabajos asignados a su empresa (tareas y mantenciones confirmadas),
puede actualizar los estados permitidos, comentar y subir evidencias. No ve residentes,
finanzas, otros proveedores ni asignaciones ajenas (ver `PortalProveedorMiddleware`).
"""
import mimetypes

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.http import FileResponse, Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.http import require_POST

from mantenciones.forms import ArchivosForm, EjecucionForm
from mantenciones.models import ArchivoMantencion, HistorialMantencion, Mantencion
from operaciones.forms import ComentarioForm
from operaciones.models import HistorialTarea, Tarea

ESTADOS_MANT_VISIBLES = (Mantencion.Estado.PROGRAMADA, Mantencion.Estado.EN_EJECUCION,
                         Mantencion.Estado.EN_REVISION, Mantencion.Estado.COMPLETADA)
# Lo que el proveedor puede hacer con una tarea: comenzarla o terminarla.
ESTADOS_TAREA_PROVEEDOR = [(Tarea.Estado.EN_PROCESO, 'En proceso'), (Tarea.Estado.COMPLETADA, 'Terminada')]


def proveedor_actual(request):
    proveedor = getattr(request.user, 'proveedor', None)
    if proveedor is None or not proveedor.activo:
        raise Http404
    return proveedor


def tareas_de(proveedor):
    return Tarea.objects.filter(proveedor=proveedor).exclude(estado=Tarea.Estado.CANCELADA)


def mantenciones_de(proveedor):
    return Mantencion.objects.filter(proveedor_registrado=proveedor, estado__in=ESTADOS_MANT_VISIBLES)


@login_required
def inicio(request):
    proveedor = proveedor_actual(request)
    tareas = tareas_de(proveedor).select_related('comunidad')
    mantenciones = mantenciones_de(proveedor).select_related('plan__comunidad')
    return render(request, 'portal/inicio.html', {
        'proveedor': proveedor,
        'tareas_pendientes': tareas.filter(estado__in=Tarea.ESTADOS_ABIERTOS).order_by('fecha_limite', 'creada'),
        'mant_pendientes': mantenciones.exclude(estado=Mantencion.Estado.COMPLETADA).order_by('fecha_programada'),
        'tareas_completadas': tareas.filter(estado=Tarea.Estado.COMPLETADA).order_by('-completada_en')[:10],
        'mant_completadas': mantenciones.filter(estado=Mantencion.Estado.COMPLETADA).order_by('-fecha_ejecucion')[:10],
    })


# ---------------------------------------------------------------------------
# Tareas
# ---------------------------------------------------------------------------
@login_required
def tarea(request, pk):
    proveedor = proveedor_actual(request)
    t = get_object_or_404(tareas_de(proveedor).select_related('comunidad'), pk=pk)
    return render(request, 'portal/tarea.html', {
        'proveedor': proveedor, 't': t, 'estados': ESTADOS_TAREA_PROVEEDOR,
        'comentarios': t.comentarios.select_related('autor'), 'comentario_form': ComentarioForm(),
    })


@login_required
@require_POST
def tarea_estado(request, pk):
    proveedor = proveedor_actual(request)
    t = get_object_or_404(tareas_de(proveedor), pk=pk)
    nuevo = request.POST.get('estado')
    if nuevo not in dict(ESTADOS_TAREA_PROVEEDOR) or not t.abierta:
        messages.error(request, 'Ese cambio de estado no está permitido.')
        return redirect('portal:tarea', pk=pk)
    if nuevo == Tarea.Estado.COMPLETADA and t.requiere_revision:
        nuevo = Tarea.Estado.EN_REVISION  # la administración valida el cierre
    if nuevo == t.estado:
        messages.info(request, 'La tarea ya estaba en ese estado.')
        return redirect('portal:tarea', pk=pk)
    anterior = t.get_estado_display()
    t.estado = nuevo
    t.completada_en = timezone.now() if nuevo == Tarea.Estado.COMPLETADA else None
    t.save(update_fields=['estado', 'completada_en', 'actualizada'])
    HistorialTarea.objects.create(tarea=t, usuario=request.user,
                                  accion=f'Proveedor cambió el estado de {anterior} a {t.get_estado_display()}')
    messages.success(request, f'Estado actualizado: {t.get_estado_display()}.')
    return redirect('portal:tarea', pk=pk)


@login_required
@require_POST
def tarea_comentar(request, pk):
    proveedor = proveedor_actual(request)
    t = get_object_or_404(tareas_de(proveedor), pk=pk)
    form = ComentarioForm(request.POST)
    if form.is_valid() and form.cleaned_data['texto'].strip():
        c = form.save(commit=False)
        c.tarea, c.autor = t, request.user
        c.save()
        HistorialTarea.objects.create(tarea=t, usuario=request.user, accion='Proveedor agregó un comentario')
        messages.success(request, 'Comentario enviado.')
    else:
        messages.error(request, 'El comentario no puede estar vacío.')
    return redirect(reverse('portal:tarea', args=[pk]) + '#comentarios')


# ---------------------------------------------------------------------------
# Mantenciones
# ---------------------------------------------------------------------------
@login_required
def mantencion(request, pk):
    proveedor = proveedor_actual(request)
    m = get_object_or_404(mantenciones_de(proveedor).select_related('plan__comunidad'), pk=pk)
    return render(request, 'portal/mantencion.html', {
        'proveedor': proveedor, 'm': m, 'plan': m.plan,
        'archivos': m.archivos.filter(subido_por=request.user) | m.archivos.filter(tipo='certificado'),
        'ejecucion_form': EjecucionForm(instance=m), 'archivos_form': ArchivosForm(),
    })


@login_required
@require_POST
def mantencion_iniciar(request, pk):
    proveedor = proveedor_actual(request)
    m = get_object_or_404(mantenciones_de(proveedor), pk=pk, estado=Mantencion.Estado.PROGRAMADA)
    m.estado = Mantencion.Estado.EN_EJECUCION
    m.save()
    HistorialMantencion.objects.create(mantencion=m, usuario=request.user, accion='Proveedor inició la ejecución')
    messages.success(request, 'Mantención en ejecución.')
    return redirect('portal:mantencion', pk=pk)


@login_required
@require_POST
def mantencion_ejecucion(request, pk):
    proveedor = proveedor_actual(request)
    m = get_object_or_404(mantenciones_de(proveedor), pk=pk,
                          estado__in=[Mantencion.Estado.PROGRAMADA, Mantencion.Estado.EN_EJECUCION])
    form = EjecucionForm(request.POST, instance=m)
    if form.is_valid():
        m = form.save(commit=False)
        m.estado = Mantencion.Estado.EN_REVISION  # siempre la valida la administración
        m.save()
        HistorialMantencion.objects.create(mantencion=m, usuario=request.user,
                                           accion='Proveedor registró la ejecución; queda en revisión')
        messages.success(request, 'Ejecución registrada. La administración la revisará.')
    else:
        for errores in form.errors.values():
            for error in errores:
                messages.error(request, error)
    return redirect('portal:mantencion', pk=pk)


@login_required
@require_POST
def mantencion_archivos(request, pk):
    proveedor = proveedor_actual(request)
    m = get_object_or_404(mantenciones_de(proveedor).exclude(estado=Mantencion.Estado.COMPLETADA), pk=pk)
    form = ArchivosForm(request.POST, request.FILES)
    if form.is_valid():
        for archivo in form.cleaned_data['archivos']:
            ArchivoMantencion.objects.create(mantencion=m, archivo=archivo, tipo=form.cleaned_data['tipo'],
                                             descripcion=form.cleaned_data['descripcion'], subido_por=request.user)
        HistorialMantencion.objects.create(mantencion=m, usuario=request.user,
                                           accion=f'Proveedor adjuntó {len(form.cleaned_data["archivos"])} archivo(s)')
        messages.success(request, 'Evidencias enviadas.')
    else:
        for errores in form.errors.values():
            for error in errores:
                messages.error(request, error)
    return redirect(reverse('portal:mantencion', args=[pk]) + '#archivos')


@login_required
def mantencion_archivo(request, pk, archivo_id):
    proveedor = proveedor_actual(request)
    m = get_object_or_404(mantenciones_de(proveedor), pk=pk)
    a = get_object_or_404(ArchivoMantencion, pk=archivo_id, mantencion=m)
    if a.subido_por_id != request.user.pk and a.tipo != 'certificado':
        raise Http404
    tipo, _ = mimetypes.guess_type(a.archivo.name)
    respuesta = FileResponse(a.archivo.open('rb'), content_type=tipo or 'application/octet-stream')
    respuesta['Content-Disposition'] = 'inline'
    respuesta['X-Content-Type-Options'] = 'nosniff'
    return respuesta
