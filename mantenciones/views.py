import calendar
import mimetypes
from datetime import date, timedelta

from django.contrib import messages
from django.contrib.auth.decorators import login_required, permission_required
from django.core.exceptions import PermissionDenied
from django.core.paginator import Paginator
from django.db import transaction
from django.db.models import Count, Q, Sum
from django.http import FileResponse, Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.utils.http import url_has_allowed_host_and_scheme
from django.views.decorators.http import require_POST

from comunidades.models import Comunidad
from incidencias.models import HistorialIncidencia, Incidencia
from accesos.alcance import comunidades_de, incidencias_de, limitar_comunidades, mantenciones_de, planes_de
from .forms import ArchivosForm, CancelarForm, EjecucionForm, MantencionForm, PlanForm
from .models import ArchivoMantencion, HistorialMantencion, Mantencion, PlanMantencion

E = Mantencion.Estado
PERMISO_CONFIRMAR = 'mantenciones.confirmar_mantencion'
MESES = ['enero', 'febrero', 'marzo', 'abril', 'mayo', 'junio', 'julio', 'agosto',
         'septiembre', 'octubre', 'noviembre', 'diciembre']
CATEGORIA_DESDE_INCIDENCIA = {
    'agua': 'agua_clima', 'electricidad': 'electricidad', 'seguridad': 'seguridad',
    'infraestructura': 'espacios_comunes', 'aseo': 'espacios_comunes',
}


def registrar(mantencion, usuario, accion):
    HistorialMantencion.objects.create(mantencion=mantencion, usuario=usuario, accion=accion[:250])


def puede_actualizar(usuario, m):
    return usuario.has_perm('mantenciones.change_mantencion') or usuario.has_perm(PERMISO_CONFIRMAR) \
        or (m.responsable_id and m.responsable_id == usuario.pk)


def entero_o_none(valor):
    try:
        numero = int(valor)
    except (TypeError, ValueError):
        return None
    return numero if numero > 0 else None


def mostrar_errores(request, form):
    for errores in form.errors.values():
        for error in errores:
            messages.error(request, error)


def volver(request, por_defecto):
    """Vuelve a la página indicada solo si es de este mismo sitio (evita redirecciones abiertas)."""
    destino = request.POST.get('volver', '')
    if destino and url_has_allowed_host_and_scheme(destino, {request.get_host()}, request.is_secure()):
        return redirect(destino)
    return redirect(por_defecto)


def ir_a(m, ancla=''):
    return redirect(reverse('mantenciones:detalle', args=[m.pk]) + ancla)


# ---------------------------------------------------------------------------
# Listado y calendario
# ---------------------------------------------------------------------------
@login_required
def lista(request):
    vista = 'calendario' if request.GET.get('vista') == 'calendario' else 'lista'
    comunidad_id = entero_o_none(request.GET.get('comunidad'))
    categoria = request.GET.get('categoria', '')
    estado = request.GET.get('estado', '')
    hoy = timezone.localdate()

    base = mantenciones_de(request.user).select_related('plan__comunidad', 'responsable')
    if comunidad_id:
        base = base.filter(plan__comunidad_id=comunidad_id)
    if categoria in PlanMantencion.Categoria.values:
        base = base.filter(plan__categoria=categoria)

    proximas_ids = [m.pk for m in base.filter(estado=E.PROGRAMADA, fecha_programada__gte=hoy,
                                              fecha_programada__lte=hoy + timedelta(days=60)) if m.proxima]
    vencidas = Q(estado__in=[E.POR_CONFIRMAR, E.PROGRAMADA], fecha_programada__lt=hoy)
    indicadores = base.aggregate(
        por_confirmar=Count('pk', filter=Q(estado=E.POR_CONFIRMAR, fecha_programada__gte=hoy)),
        vencidas=Count('pk', filter=vencidas),
        completadas_mes=Count('pk', filter=Q(estado=E.COMPLETADA, fecha_ejecucion__gte=hoy.replace(day=1))),
        costo_mes=Sum('costo', filter=Q(estado=E.COMPLETADA, fecha_ejecucion__gte=hoy.replace(day=1))),
    )
    indicadores['proximas'] = len(proximas_ids)

    filtros = request.GET.copy()
    filtros.pop('page', None)
    filtros_qs = filtros.urlencode()
    filtros.pop('vista', None)
    filtros.pop('mes', None)
    contexto = {
        'vista': vista, 'comunidad_id': comunidad_id, 'categoria': categoria, 'estado': estado,
        'indicadores': indicadores, 'filtros_qs': filtros_qs, 'filtros_sin_vista': filtros.urlencode(),
        'comunidades': comunidades_de(request.user).order_by('nombre'),
        'categorias': PlanMantencion.Categoria.choices,
        'estados': [('proxima', 'Próxima'), ('vencida', 'Vencida')] + list(E.choices),
        'puede_confirmar': request.user.has_perm(PERMISO_CONFIRMAR),
        'admin_section': 'mantenciones',
    }

    if vista == 'calendario':
        contexto.update(datos_calendario(request.GET.get('mes'), base, hoy))
    else:
        mantenciones = base
        if estado == 'vencida':
            mantenciones = mantenciones.filter(vencidas)
        elif estado == 'proxima':
            mantenciones = mantenciones.filter(pk__in=proximas_ids)
        elif estado in E.values:
            mantenciones = mantenciones.filter(estado=estado)
        else:
            # Por defecto: lo pendiente y lo reciente, sin arrastrar años de historial.
            mantenciones = mantenciones.filter(Q(estado__in=Mantencion.ESTADOS_PENDIENTES)
                                               | Q(fecha_programada__gte=hoy - timedelta(days=30)))
        page_obj = Paginator(mantenciones, 20).get_page(request.GET.get('page'))
        contexto.update({'mantenciones': page_obj, 'page_obj': page_obj, 'total': page_obj.paginator.count,
                         'por_confirmar': base.filter(estado=E.POR_CONFIRMAR, fecha_programada__gte=hoy)[:10]})
    return render(request, 'mantenciones/lista.html', contexto)


def datos_calendario(mes_texto, base, hoy):
    try:
        anio, mes = (int(x) for x in (mes_texto or '').split('-'))
        date(anio, mes, 1)
    except (TypeError, ValueError):
        anio, mes = hoy.year, hoy.month
    semanas = calendar.Calendar(firstweekday=0).monthdatescalendar(anio, mes)
    eventos = {}
    for m in base.filter(fecha_programada__range=(semanas[0][0], semanas[-1][-1])).exclude(estado=E.CANCELADA):
        eventos.setdefault(m.fecha_programada, []).append(m)
    anterior = date(anio, mes, 1) - timedelta(days=1)
    siguiente = date(anio, mes, 28) + timedelta(days=4)
    return {
        'semanas': [[{'fecha': d, 'del_mes': d.month == mes, 'hoy': d == hoy, 'eventos': eventos.get(d, [])}
                     for d in semana] for semana in semanas],
        'titulo_mes': f'{MESES[mes - 1].capitalize()} {anio}',
        'mes_anterior': f'{anterior:%Y-%m}', 'mes_siguiente': f'{siguiente:%Y-%m}', 'mes_actual': f'{hoy:%Y-%m}',
        'dias_semana': ['Lun', 'Mar', 'Mié', 'Jue', 'Vie', 'Sáb', 'Dom'],
    }


@login_required
@require_POST
def generar(request):
    """Propone las próximas fechas de todos los planes activos (también existe el comando `generar_mantenciones`)."""
    if not request.user.has_perm(PERMISO_CONFIRMAR):
        raise PermissionDenied
    creadas = sum(len(plan.generar_proximas(request.user)) for plan in planes_de(request.user).filter(activo=True))
    if creadas:
        messages.success(request, f'Se propusieron {creadas} fecha{"s" if creadas != 1 else ""}. Revísalas en "Por confirmar".')
    else:
        messages.info(request, 'No hay fechas nuevas que proponer por ahora.')
    return redirect('mantenciones:lista')


# ---------------------------------------------------------------------------
# Planes
# ---------------------------------------------------------------------------
@login_required
@permission_required('mantenciones.add_planmantencion', raise_exception=True)
def plan_crear(request):
    inicial = {'comunidad': entero_o_none(request.GET.get('comunidad'))}
    incidencia = None
    incidencia_id = entero_o_none(request.GET.get('incidencia') or request.POST.get('incidencia'))
    if incidencia_id:
        incidencia = get_object_or_404(incidencias_de(request.user), pk=incidencia_id)
        inicial.update({
            'nombre': incidencia.titulo, 'comunidad': incidencia.comunidad_id, 'instalacion': incidencia.ubicacion,
            'categoria': CATEGORIA_DESDE_INCIDENCIA.get(incidencia.categoria, 'otra'), 'tipo': 'programada',
            'frecuencia': 'unica', 'responsable': incidencia.responsable_id,
            'descripcion': f'Originada por {incidencia.codigo}.\n\n{incidencia.descripcion}',
        })
    form = limitar_comunidades(PlanForm(request.POST or None, initial=inicial), request.user)
    if form.is_valid():
        with transaction.atomic():
            plan = form.save(commit=False)
            plan.creado_por = request.user
            plan.save()
            # La primera fecha la define el administrador al crear el plan: queda confirmada,
            # salvo que requiera autorización y quien la crea no pueda autorizar.
            confirmada = not plan.requiere_autorizacion or request.user.has_perm(PERMISO_CONFIRMAR)
            primera = Mantencion.objects.create(
                plan=plan, fecha_programada=plan.fecha_inicio, responsable=plan.responsable,
                proveedor=plan.proveedor, proveedor_registrado=plan.proveedor_registrado, incidencia=incidencia,
                estado=E.PROGRAMADA if confirmada else E.POR_CONFIRMAR,
                confirmada_por=request.user if confirmada else None,
                confirmada_en=timezone.now() if confirmada else None,
            )
            registrar(primera, request.user, 'Programó la mantención' + ('' if confirmada else ' (pendiente de autorización)'))
            plan.generar_proximas(request.user)
            if incidencia:
                HistorialIncidencia.objects.create(
                    incidencia=incidencia, usuario=request.user, accion=f'Programó la mantención {primera.codigo}')
        messages.success(request, f'Plan creado. Primera fecha: {primera.codigo} el {primera.fecha_programada:%d-%m-%Y}.')
        return redirect('mantenciones:plan', pk=plan.pk)
    return render(request, 'mantenciones/plan_form.html', {
        'form': form, 'titulo': 'Programar mantención', 'incidencia': incidencia, 'admin_section': 'mantenciones',
    })


@login_required
def plan_detalle(request, pk):
    plan = get_object_or_404(planes_de(request.user).select_related('comunidad', 'responsable'), pk=pk)
    mantenciones = plan.mantenciones.select_related('responsable').order_by('-fecha_programada')
    return render(request, 'mantenciones/plan_detalle.html', {
        'plan': plan, 'mantenciones': mantenciones,
        'costo_total': mantenciones.filter(estado=E.COMPLETADA).aggregate(t=Sum('costo'))['t'],
        'puede_confirmar': request.user.has_perm(PERMISO_CONFIRMAR),
        'admin_section': 'mantenciones',
    })


@login_required
@permission_required('mantenciones.change_planmantencion', raise_exception=True)
def plan_editar(request, pk):
    plan = get_object_or_404(planes_de(request.user), pk=pk)
    form = limitar_comunidades(PlanForm(request.POST or None, instance=plan), request.user)
    if form.is_valid():
        form.save()
        messages.success(request, 'Plan actualizado. Los cambios aplican a las fechas que se propongan desde ahora.')
        return redirect('mantenciones:plan', pk=pk)
    return render(request, 'mantenciones/plan_form.html', {
        'form': form, 'plan': plan, 'titulo': f'Editar plan: {plan.nombre}', 'admin_section': 'mantenciones',
    })


@login_required
@require_POST
def plan_generar(request, pk):
    if not request.user.has_perm(PERMISO_CONFIRMAR):
        raise PermissionDenied
    plan = get_object_or_404(planes_de(request.user), pk=pk)
    creadas = plan.generar_proximas(request.user)
    messages.info(request, f'Se propusieron {len(creadas)} fecha(s).' if creadas else 'No hay fechas nuevas que proponer.')
    return redirect('mantenciones:plan', pk=pk)


# ---------------------------------------------------------------------------
# Una mantención (fecha concreta)
# ---------------------------------------------------------------------------
@login_required
def detalle(request, pk):
    m = get_object_or_404(mantenciones_de(request.user).select_related(
        'plan__comunidad', 'responsable', 'confirmada_por', 'incidencia', 'proveedor_registrado'), pk=pk)
    archivos = list(m.archivos.select_related('subido_por'))
    return render(request, 'mantenciones/detalle.html', {
        'm': m, 'plan': m.plan,
        'fotos': [a for a in archivos if a.es_imagen], 'documentos': [a for a in archivos if not a.es_imagen],
        'total_archivos': len(archivos),
        'historial': m.historial.select_related('usuario')[:30],
        'tareas': m.tareas.select_related('responsable'),
        'ejecucion_form': EjecucionForm(instance=m),
        'ajuste_form': MantencionForm(instance=m),
        'archivos_form': ArchivosForm(),
        'puede_actualizar': puede_actualizar(request.user, m),
        'puede_confirmar': request.user.has_perm(PERMISO_CONFIRMAR),
        'admin_section': 'mantenciones',
    })


@login_required
@require_POST
def confirmar(request, pk):
    if not request.user.has_perm(PERMISO_CONFIRMAR):
        raise PermissionDenied
    m = get_object_or_404(mantenciones_de(request.user), pk=pk, estado=E.POR_CONFIRMAR)
    m.estado, m.confirmada_por, m.confirmada_en = E.PROGRAMADA, request.user, timezone.now()
    m.save()
    registrar(m, request.user, 'Confirmó la fecha' + (' y autorizó el presupuesto' if m.plan.requiere_autorizacion else ''))
    messages.success(request, f'{m.codigo} confirmada para el {m.fecha_programada:%d-%m-%Y}.')
    return volver(request, reverse('mantenciones:detalle', args=[pk]))


@login_required
@require_POST
def ajustar(request, pk):
    """Reprogramar la fecha o cambiar responsable/proveedor."""
    m = get_object_or_404(mantenciones_de(request.user), pk=pk)
    if not (request.user.has_perm(PERMISO_CONFIRMAR) or request.user.has_perm('mantenciones.change_mantencion')):
        raise PermissionDenied
    if m.estado not in (E.POR_CONFIRMAR, E.PROGRAMADA):
        messages.error(request, 'Solo se pueden reprogramar fechas que aún no comienzan.')
        return ir_a(m)
    form = MantencionForm(request.POST, instance=m)
    if form.is_valid():
        cambios = [form.fields[c].label for c in form.changed_data]
        form.save()
        if cambios:
            registrar(m, request.user, 'Ajustó: ' + ', '.join(cambios))
        messages.success(request, 'Mantención actualizada.')
    else:
        mostrar_errores(request, form)
    return ir_a(m)


@login_required
@require_POST
def iniciar(request, pk):
    m = get_object_or_404(mantenciones_de(request.user), pk=pk)
    if not puede_actualizar(request.user, m):
        raise PermissionDenied
    if m.estado != E.PROGRAMADA:
        # Una fecha "Por confirmar" no se ejecuta sin aprobación administrativa.
        messages.error(request, 'Solo se puede iniciar una mantención confirmada (Programada).')
        return ir_a(m)
    m.estado = E.EN_EJECUCION
    m.save()
    registrar(m, request.user, 'Inició la ejecución')
    messages.success(request, 'Mantención en ejecución.')
    return ir_a(m)


@login_required
@require_POST
def registrar_ejecucion(request, pk):
    m = get_object_or_404(mantenciones_de(request.user), pk=pk)
    if not puede_actualizar(request.user, m):
        raise PermissionDenied
    if m.estado not in (E.PROGRAMADA, E.EN_EJECUCION):
        messages.error(request, 'Esta mantención no está en ejecución.')
        return ir_a(m)
    form = EjecucionForm(request.POST, instance=m)
    if not form.is_valid():
        mostrar_errores(request, form)
        return ir_a(m, '#ejecucion')
    m = form.save(commit=False)
    if request.user.has_perm(PERMISO_CONFIRMAR):
        completar(m, request.user, 'Registró la ejecución y la completó')
        messages.success(request, 'Mantención completada.')
    else:
        m.estado = E.EN_REVISION
        m.save()
        registrar(m, request.user, 'Registró la ejecución; queda en revisión administrativa')
        messages.info(request, 'Ejecución registrada. Un administrador debe validarla.')
    return ir_a(m)


def completar(m, usuario, accion):
    m.estado = E.COMPLETADA
    m.save()
    registrar(m, usuario, accion)
    nuevas = m.plan.generar_proximas(usuario)
    if nuevas:
        registrar(m, usuario, f'Se propuso la siguiente fecha: {nuevas[0].fecha_programada:%d-%m-%Y}')


@login_required
@require_POST
def validar(request, pk):
    if not request.user.has_perm(PERMISO_CONFIRMAR):
        raise PermissionDenied
    m = get_object_or_404(mantenciones_de(request.user), pk=pk, estado=E.EN_REVISION)
    if request.POST.get('decision') == 'devolver':
        m.estado = E.EN_EJECUCION
        m.save()
        registrar(m, request.user, 'Devolvió la mantención a ejecución: falta información o trabajo')
        messages.info(request, 'Mantención devuelta a ejecución.')
    else:
        completar(m, request.user, 'Validó la ejecución y la completó')
        messages.success(request, 'Mantención completada.')
    return ir_a(m)


@login_required
@require_POST
def cancelar(request, pk):
    m = get_object_or_404(mantenciones_de(request.user), pk=pk)
    if not (request.user.has_perm(PERMISO_CONFIRMAR) or request.user.has_perm('mantenciones.change_mantencion')):
        raise PermissionDenied
    if m.estado not in Mantencion.ESTADOS_PENDIENTES:
        messages.error(request, 'Esta mantención ya está cerrada.')
        return ir_a(m)
    form = CancelarForm(request.POST)
    if not form.is_valid():
        messages.error(request, 'Indica el motivo de la cancelación.')
        return ir_a(m)
    era_propuesta = m.estado == E.POR_CONFIRMAR
    m.estado, m.motivo_cancelacion = E.CANCELADA, form.cleaned_data['motivo'].strip()
    m.save()
    registrar(m, request.user, ('Descartó la fecha propuesta' if era_propuesta else 'Canceló la mantención')
              + f' (motivo: {m.motivo_cancelacion})')
    messages.success(request, 'Fecha descartada.' if era_propuesta else 'Mantención cancelada.')
    return volver(request, reverse('mantenciones:detalle', args=[pk]))


@login_required
@require_POST
def subir_archivos(request, pk):
    m = get_object_or_404(mantenciones_de(request.user), pk=pk)
    if not puede_actualizar(request.user, m):
        raise PermissionDenied
    form = ArchivosForm(request.POST, request.FILES)
    if form.is_valid():
        archivos, tipo = form.cleaned_data['archivos'], form.cleaned_data['tipo']
        for archivo in archivos:
            ArchivoMantencion.objects.create(mantencion=m, archivo=archivo, tipo=tipo,
                                             descripcion=form.cleaned_data['descripcion'], subido_por=request.user)
        etiqueta = dict(ArchivoMantencion.Tipo.choices)[tipo].lower()
        registrar(m, request.user, f'Adjuntó {len(archivos)} archivo{"s" if len(archivos) != 1 else ""} ({etiqueta})')
        messages.success(request, 'Archivos adjuntados.')
    else:
        mostrar_errores(request, form)
    return ir_a(m, '#archivos')


@login_required
def archivo(request, pk, archivo_id):
    """Entrega fotos y certificados privados solo a usuarios con sesión."""
    a = get_object_or_404(ArchivoMantencion, pk=archivo_id, mantencion_id=pk,
                          mantencion__in=mantenciones_de(request.user))
    try:
        contenido = a.archivo.open('rb')
    except FileNotFoundError:
        raise Http404('El archivo ya no está disponible.')
    tipo, _ = mimetypes.guess_type(a.archivo.name)
    respuesta = FileResponse(contenido, content_type=tipo or 'application/octet-stream')
    respuesta['Content-Disposition'] = 'inline'
    respuesta['Cache-Control'] = 'private, max-age=3600'
    respuesta['X-Content-Type-Options'] = 'nosniff'
    return respuesta
