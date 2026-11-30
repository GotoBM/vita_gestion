from django.contrib import messages
from django.contrib.auth.decorators import login_required, permission_required
from django.core.exceptions import PermissionDenied
from django.core.paginator import Paginator
from django.db import transaction
from django.db.models import Count, Q
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.http import require_POST

from comunidades.models import Comunidad
from incidencias.models import HistorialIncidencia, Incidencia
from mantenciones.models import HistorialMantencion, Mantencion
from accesos.alcance import (
    comunidades_de, incidencias_de, limitar_comunidades, mantenciones_de, tareas_de,
)
from .forms import CambioEstadoForm, ComentarioForm, TareaForm
from .models import HistorialTarea, Tarea

E = Tarea.Estado

CATEGORIA_DESDE_INCIDENCIA = {
    'agua': Tarea.Categoria.REPARACION,
    'electricidad': Tarea.Categoria.REPARACION,
    'infraestructura': Tarea.Categoria.REPARACION,
    'seguridad': Tarea.Categoria.SEGURIDAD,
    'aseo': Tarea.Categoria.LIMPIEZA,
}


def registrar(tarea, usuario, accion):
    HistorialTarea.objects.create(tarea=tarea, usuario=usuario, accion=accion[:200])


def puede_actualizar(usuario, tarea):
    """Quien tiene permiso de edición, o el responsable interno asignado."""
    return usuario.has_perm('operaciones.change_tarea') or (
        tarea.tipo_responsable == Tarea.TipoResponsable.INTERNO and tarea.responsable_id == usuario.pk
    )


def entero_o_none(valor):
    try:
        numero = int(valor)
    except (TypeError, ValueError):
        return None
    return numero if numero > 0 else None


@login_required
def lista(request):
    vista = 'kanban' if request.GET.get('vista') == 'kanban' else 'lista'
    q = request.GET.get('q', '').strip()
    comunidad_id = entero_o_none(request.GET.get('comunidad'))
    estado = request.GET.get('estado', '')
    prioridad = request.GET.get('prioridad', '')
    mias = request.GET.get('mias') == '1'

    base = tareas_de(request.user).select_related('comunidad', 'responsable')
    if comunidad_id:
        base = base.filter(comunidad_id=comunidad_id)
    if mias:
        base = base.filter(responsable=request.user, tipo_responsable=Tarea.TipoResponsable.INTERNO)
    if q:
        base = base.filter(
            Q(titulo__icontains=q) | Q(descripcion__icontains=q)
            | Q(proveedor_externo__icontains=q) | Q(comunidad__nombre__icontains=q)
        )

    hoy = timezone.localdate()
    indicadores = base.aggregate(
        pendientes=Count('pk', filter=Q(estado=E.PENDIENTE)),
        en_proceso=Count('pk', filter=Q(estado=E.EN_PROCESO)),
        atrasadas=Count('pk', filter=Q(estado__in=Tarea.ESTADOS_ABIERTOS, fecha_limite__lt=hoy)),
        completadas=Count('pk', filter=Q(estado=E.COMPLETADA)),
    )

    tareas = base
    if prioridad in Tarea.Prioridad.values:
        tareas = tareas.filter(prioridad=prioridad)

    filtros = request.GET.copy()
    filtros.pop('page', None)
    filtros_qs = filtros.urlencode()
    filtros.pop('vista', None)

    contexto = {
        'filtros_qs': filtros_qs, 'filtros_sin_vista': filtros.urlencode(),
        'vista': vista, 'q': q, 'comunidad_id': comunidad_id, 'estado': estado,
        'prioridad': prioridad, 'mias': mias, 'indicadores': indicadores,
        'comunidades': comunidades_de(request.user).order_by('nombre'),
        'estados': E.choices, 'prioridades': Tarea.Prioridad.choices,
        'admin_section': 'operaciones',
    }

    if vista == 'kanban':
        # El tablero muestra los estados activos y las completadas; las canceladas quedan en la lista.
        columnas = []
        for valor, nombre in E.choices:
            if valor == E.CANCELADA:
                continue
            columnas.append({'estado': valor, 'nombre': nombre, 'tareas': [t for t in tareas if t.estado == valor]})
        contexto['columnas'] = columnas
    else:
        if estado in E.values:
            tareas = tareas.filter(estado=estado)
        elif estado == 'atrasadas':
            tareas = tareas.filter(estado__in=Tarea.ESTADOS_ABIERTOS, fecha_limite__lt=hoy)
        page_obj = Paginator(tareas, 15).get_page(request.GET.get('page'))
        contexto.update({'tareas': page_obj, 'page_obj': page_obj, 'total': page_obj.paginator.count})

    return render(request, 'operaciones/lista.html', contexto)


@login_required
@permission_required('operaciones.add_tarea', raise_exception=True)
def crear(request):
    inicial = {}
    comunidad_id = entero_o_none(request.GET.get('comunidad'))
    if comunidad_id:
        inicial['comunidad'] = comunidad_id

    # Tarea generada desde una incidencia: se precargan sus datos y queda vinculada.
    incidencia = None
    incidencia_id = entero_o_none(request.GET.get('incidencia') or request.POST.get('incidencia'))
    if incidencia_id:
        incidencia = get_object_or_404(incidencias_de(request.user), pk=incidencia_id)
        inicial.update({
            'titulo': incidencia.titulo,
            'comunidad': incidencia.comunidad_id,
            'categoria': CATEGORIA_DESDE_INCIDENCIA.get(incidencia.categoria, Tarea.Categoria.OTRA),
            'prioridad': incidencia.prioridad,
            'responsable': incidencia.responsable_id,
            'descripcion': (
                f'Generada desde {incidencia.codigo} ({incidencia.ubicacion}).\n\n{incidencia.descripcion}'
            ),
        })

    # O desde una mantención.
    mantencion = None
    mantencion_id = entero_o_none(request.GET.get('mantencion') or request.POST.get('mantencion'))
    if mantencion_id and not incidencia:
        mantencion = get_object_or_404(mantenciones_de(request.user).select_related('plan'), pk=mantencion_id)
        plan = mantencion.plan
        inicial.update({
            'titulo': f'{plan.nombre} ({mantencion.fecha_programada:%d-%m-%Y})',
            'comunidad': plan.comunidad_id,
            'categoria': Tarea.Categoria.MANTENCION,
            'responsable': mantencion.responsable_id,
            'tipo_responsable': 'interno' if mantencion.responsable_id or not mantencion.proveedor else 'externo',
            'proveedor_externo': mantencion.proveedor,
            'proveedor': mantencion.proveedor_registrado_id,
            'fecha_limite': mantencion.fecha_programada.strftime('%Y-%m-%d'),
            'descripcion': f'Generada desde {mantencion.codigo} · {plan.instalacion}.\n\n{plan.descripcion}'.strip(),
        })

    origen = incidencia or mantencion
    form = limitar_comunidades(TareaForm(request.POST or None, initial=inicial), request.user)
    if form.is_valid():
        with transaction.atomic():
            tarea = form.save(commit=False)
            tarea.creada_por = request.user
            tarea.incidencia = incidencia
            tarea.mantencion = mantencion
            tarea.save()
            registrar(tarea, request.user, 'Creó la tarea' + (f' desde {origen.codigo}' if origen else ''))
            if mantencion:
                HistorialMantencion.objects.create(
                    mantencion=mantencion, usuario=request.user, accion=f'Generó la tarea {tarea.codigo}')
            if incidencia:
                if incidencia.estado in (Incidencia.Estado.REPORTADA, Incidencia.Estado.EN_EVALUACION):
                    incidencia.estado = Incidencia.Estado.ASIGNADA
                    incidencia.save(update_fields=['estado', 'actualizada'])
                HistorialIncidencia.objects.create(
                    incidencia=incidencia, usuario=request.user, accion=f'Generó la tarea {tarea.codigo}')
        messages.success(request, f'Tarea {tarea.codigo} creada.')
        return redirect('operaciones:detalle', pk=tarea.pk)
    return render(request, 'operaciones/form.html', {
        'form': form, 'titulo': 'Nueva tarea', 'incidencia': incidencia, 'mantencion': mantencion,
        'admin_section': 'operaciones',
    })


@login_required
def detalle(request, pk):
    tarea = get_object_or_404(
        tareas_de(request.user).select_related(
            'comunidad', 'responsable', 'creada_por', 'incidencia', 'mantencion__plan', 'proveedor'), pk=pk)
    return render(request, 'operaciones/detalle.html', {
        'tarea': tarea,
        'comentarios': tarea.comentarios.select_related('autor'),
        'historial': tarea.historial.select_related('usuario')[:30],
        'comentario_form': ComentarioForm(),
        'estado_form': CambioEstadoForm(initial={'estado': tarea.estado}),
        'puede_actualizar': puede_actualizar(request.user, tarea),
        'puede_validar': request.user.has_perm('operaciones.validar_tarea'),
        'admin_section': 'operaciones',
    })


@login_required
@permission_required('operaciones.change_tarea', raise_exception=True)
def editar(request, pk):
    tarea = get_object_or_404(tareas_de(request.user), pk=pk)
    form = limitar_comunidades(TareaForm(request.POST or None, instance=tarea), request.user)
    if form.is_valid():
        cambios = [form.fields[c].label for c in form.changed_data]
        form.save()
        if cambios:
            registrar(tarea, request.user, 'Editó: ' + ', '.join(cambios))
        messages.success(request, 'Tarea actualizada.')
        return redirect('operaciones:detalle', pk=pk)
    return render(request, 'operaciones/form.html', {
        'form': form, 'tarea': tarea, 'titulo': f'Editar {tarea.codigo}', 'admin_section': 'operaciones',
    })


@login_required
@require_POST
def cambiar_estado(request, pk):
    tarea = get_object_or_404(tareas_de(request.user), pk=pk)
    if not puede_actualizar(request.user, tarea):
        raise PermissionDenied

    form = CambioEstadoForm(request.POST)
    if not form.is_valid():
        for errores in form.errors.values():
            for error in errores:
                messages.error(request, error)
        return redirect('operaciones:detalle', pk=pk)

    nuevo = form.cleaned_data['estado']
    puede_validar = request.user.has_perm('operaciones.validar_tarea')

    # Las tareas que requieren revisión solo las cierra quien puede validarlas.
    if nuevo == E.COMPLETADA and tarea.requiere_revision and not puede_validar:
        nuevo = E.EN_REVISION
        messages.info(request, 'La tarea quedó en revisión: un administrador debe validar el cierre.')

    if nuevo == tarea.estado:
        messages.info(request, 'La tarea ya estaba en ese estado.')
        return redirect('operaciones:detalle', pk=pk)

    anterior = tarea.get_estado_display()
    tarea.estado = nuevo
    tarea.completada_en = timezone.now() if nuevo == E.COMPLETADA else None
    tarea.motivo_cancelacion = form.cleaned_data['motivo'].strip() if nuevo == E.CANCELADA else ''
    tarea.save(update_fields=['estado', 'completada_en', 'motivo_cancelacion', 'actualizada'])

    accion = f'Cambió el estado de {anterior} a {tarea.get_estado_display()}'
    if nuevo == E.CANCELADA:
        accion += f' (motivo: {tarea.motivo_cancelacion})'
    registrar(tarea, request.user, accion)
    if nuevo != E.EN_REVISION or puede_validar:
        messages.success(request, f'Estado actualizado a {tarea.get_estado_display()}.')
    return redirect('operaciones:detalle', pk=pk)


@login_required
@require_POST
def comentar(request, pk):
    tarea = get_object_or_404(tareas_de(request.user), pk=pk)
    form = ComentarioForm(request.POST)
    if form.is_valid() and form.cleaned_data['texto'].strip():
        comentario = form.save(commit=False)
        comentario.tarea, comentario.autor = tarea, request.user
        comentario.save()
        registrar(tarea, request.user, 'Agregó un comentario')
        messages.success(request, 'Comentario agregado.')
    else:
        messages.error(request, 'El comentario no puede estar vacío.')
    return redirect(reverse('operaciones:detalle', args=[pk]) + '#comentarios')
