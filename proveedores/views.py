import mimetypes

from django.contrib import messages
from django.contrib.auth import get_user_model
from django.contrib.auth.decorators import login_required, permission_required
from django.core.paginator import Paginator
from django.db import transaction
from django.db.models import Avg, Count, Q
from django.http import FileResponse, Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.views.decorators.http import require_POST

from comunidades.models import Comunidad
from mantenciones.models import Mantencion
from operaciones.models import Tarea
from accesos.alcance import comunidades_de, mantenciones_de, tareas_de
from .forms import AccesoPortalForm, DesactivarForm, DocumentoForm, EvaluacionForm, ProveedorForm
from .models import CategoriaProveedor, DocumentoProveedor, HistorialProveedor, Proveedor

PESTANAS = [
    ('general', 'General'), ('servicios', 'Servicios y comunidades'), ('trabajos', 'Trabajos'),
    ('documentos', 'Documentos'), ('evaluacion', 'Evaluación'),
]


def registrar(proveedor, usuario, accion):
    HistorialProveedor.objects.create(proveedor=proveedor, usuario=usuario, accion=accion[:250])


def entero_o_none(valor):
    try:
        numero = int(valor)
    except (TypeError, ValueError):
        return None
    return numero if numero > 0 else None


def ir_a(proveedor, pestana='general'):
    return redirect(reverse('proveedores:detalle', args=[proveedor.pk]) + f'?tab={pestana}')


@login_required
@permission_required('proveedores.view_proveedor', raise_exception=True)
def lista(request):
    q = request.GET.get('q', '').strip()
    categoria_id = entero_o_none(request.GET.get('categoria'))
    comunidad_id = entero_o_none(request.GET.get('comunidad'))
    estado = request.GET.get('estado', 'activo')

    proveedores = Proveedor.objects.prefetch_related('categorias').annotate(
        nota_cumplimiento=Avg('evaluaciones__cumplimiento'), nota_calidad=Avg('evaluaciones__calidad'),
        trabajos_abiertos=Count('tareas', filter=Q(tareas__estado__in=Tarea.ESTADOS_ABIERTOS), distinct=True),
        num_comunidades=Count('comunidades', distinct=True),
    )
    if estado in Proveedor.Estado.values:
        proveedores = proveedores.filter(estado=estado)
    if q:
        proveedores = proveedores.filter(Q(nombre__icontains=q) | Q(nombre_fantasia__icontains=q)
                                         | Q(rut__icontains=q.replace('.', '')) | Q(contacto__icontains=q))
    if categoria_id:
        proveedores = proveedores.filter(categorias__id=categoria_id)
    if comunidad_id:
        proveedores = proveedores.filter(comunidades__id=comunidad_id)

    page_obj = Paginator(proveedores.distinct().order_by('nombre', 'pk'), 12).get_page(request.GET.get('page'))
    for p in page_obj:
        notas = [n for n in (p.nota_cumplimiento, p.nota_calidad) if n is not None]
        p.nota_media = round(sum(notas) / len(notas), 1) if notas else None
    filtros = request.GET.copy()
    filtros.pop('page', None)
    return render(request, 'proveedores/lista.html', {
        'proveedores': page_obj, 'page_obj': page_obj, 'total': page_obj.paginator.count,
        'q': q, 'categoria_id': categoria_id, 'comunidad_id': comunidad_id, 'estado': estado,
        'filtros_qs': filtros.urlencode(),
        'categorias': CategoriaProveedor.objects.filter(activa=True),
        'comunidades': comunidades_de(request.user).order_by('nombre'),
        'admin_section': 'proveedores',
    })


@login_required
@permission_required('proveedores.add_proveedor', raise_exception=True)
def crear(request):
    form = ProveedorForm(request.POST or None, initial={'comunidades': [entero_o_none(request.GET.get('comunidad'))]})
    if form.is_valid():
        proveedor = form.save()
        registrar(proveedor, request.user, 'Registró el proveedor')
        messages.success(request, f'Proveedor {proveedor.nombre_visible} registrado.')
        return ir_a(proveedor)
    return render(request, 'proveedores/form.html', {
        'form': form, 'titulo': 'Nuevo proveedor', 'admin_section': 'proveedores'})


@login_required
@permission_required('proveedores.change_proveedor', raise_exception=True)
def editar(request, pk):
    proveedor = get_object_or_404(Proveedor, pk=pk)
    form = ProveedorForm(request.POST or None, instance=proveedor)
    if form.is_valid():
        cambios = [form.fields[c].label for c in form.changed_data]
        form.save()
        if cambios:
            registrar(proveedor, request.user, 'Editó: ' + ', '.join(cambios))
        messages.success(request, 'Proveedor actualizado.')
        return ir_a(proveedor)
    return render(request, 'proveedores/form.html', {
        'form': form, 'proveedor': proveedor, 'titulo': f'Editar {proveedor.nombre_visible}',
        'admin_section': 'proveedores'})


@login_required
@permission_required('proveedores.view_proveedor', raise_exception=True)
def detalle(request, pk):
    proveedor = get_object_or_404(Proveedor.objects.prefetch_related('categorias', 'comunidades'), pk=pk)
    pestana = request.GET.get('tab', 'general')
    if pestana not in dict(PESTANAS):
        pestana = 'general'

    tareas = tareas_de(request.user).filter(proveedor=proveedor).select_related('comunidad', 'incidencia')
    mantenciones = mantenciones_de(request.user).filter(proveedor_registrado=proveedor).select_related('plan__comunidad')
    abiertas = tareas.filter(estado__in=Tarea.ESTADOS_ABIERTOS).count() + \
        mantenciones.filter(estado__in=Mantencion.ESTADOS_PENDIENTES).count()
    documentos = list(proveedor.documentos.select_related('subido_por'))
    contexto = {
        'p': proveedor, 'pestana': pestana, 'pestanas': PESTANAS,
        'promedios': proveedor.promedios(), 'nota': proveedor.nota,
        'trabajos_abiertos': abiertas,
        'docs_alerta': sum(1 for d in documentos if d.estado_vencimiento in ('vencido', 'por_vencer')),
        'admin_section': 'proveedores',
    }
    if pestana == 'general':
        contexto['historial'] = proveedor.historial.select_related('usuario')[:15]
        contexto['desactivar_form'] = DesactivarForm()
        contexto['acceso_form'] = AccesoPortalForm()
    elif pestana == 'trabajos':
        contexto['tareas'] = tareas.order_by('-creada')[:50]
        contexto['mantenciones'] = mantenciones.order_by('-fecha_programada')[:50]
    elif pestana == 'documentos':
        contexto['documentos'] = documentos
        contexto['documento_form'] = DocumentoForm()
    elif pestana == 'evaluacion':
        contexto['evaluaciones'] = proveedor.evaluaciones.select_related('evaluador')
        contexto['evaluacion_form'] = EvaluacionForm()
    return render(request, 'proveedores/detalle.html', contexto)


@login_required
@permission_required('proveedores.change_proveedor', raise_exception=True)
@require_POST
def cambiar_estado(request, pk):
    """Desactivar conserva todo el historial; también bloquea el acceso al portal."""
    proveedor = get_object_or_404(Proveedor, pk=pk)
    if proveedor.activo:
        form = DesactivarForm(request.POST)
        if not form.is_valid():
            messages.error(request, 'Indica el motivo de la desactivación.')
            return ir_a(proveedor)
        proveedor.estado, proveedor.motivo_inactivo = Proveedor.Estado.INACTIVO, form.cleaned_data['motivo']
        registrar(proveedor, request.user, f'Desactivó el proveedor (motivo: {proveedor.motivo_inactivo})')
        messages.success(request, 'Proveedor desactivado. Su historial se conserva.')
    else:
        proveedor.estado, proveedor.motivo_inactivo = Proveedor.Estado.ACTIVO, ''
        registrar(proveedor, request.user, 'Reactivó el proveedor')
        messages.success(request, 'Proveedor reactivado.')
    proveedor.save()
    if proveedor.usuario_id:
        proveedor.usuario.is_active = proveedor.activo
        proveedor.usuario.save(update_fields=['is_active'])
    return ir_a(proveedor)


@login_required
@permission_required('proveedores.change_proveedor', raise_exception=True)
@require_POST
def subir_documento(request, pk):
    proveedor = get_object_or_404(Proveedor, pk=pk)
    form = DocumentoForm(request.POST, request.FILES)
    if form.is_valid():
        doc = form.save(commit=False)
        doc.proveedor, doc.subido_por = proveedor, request.user
        doc.save()
        registrar(proveedor, request.user, f'Subió documento: {doc}')
        messages.success(request, 'Documento guardado.')
    else:
        for errores in form.errors.values():
            for error in errores:
                messages.error(request, error)
    return ir_a(proveedor, 'documentos')


@login_required
@permission_required('proveedores.view_documentoproveedor', raise_exception=True)
def documento(request, pk, doc_id):
    doc = get_object_or_404(DocumentoProveedor, pk=doc_id, proveedor_id=pk)
    try:
        archivo = doc.archivo.open('rb')
    except FileNotFoundError:
        raise Http404('El documento ya no está disponible.')
    tipo, _ = mimetypes.guess_type(doc.archivo.name)
    respuesta = FileResponse(archivo, content_type=tipo or 'application/octet-stream')
    respuesta['Content-Disposition'] = 'inline'
    respuesta['Cache-Control'] = 'private, max-age=600'
    respuesta['X-Content-Type-Options'] = 'nosniff'
    return respuesta


@login_required
@permission_required('proveedores.add_evaluacionproveedor', raise_exception=True)
@require_POST
def evaluar(request, pk):
    proveedor = get_object_or_404(Proveedor, pk=pk)
    form = EvaluacionForm(request.POST)
    if form.is_valid():
        ev = form.save(commit=False)
        ev.proveedor, ev.evaluador = proveedor, request.user
        ev.save()
        registrar(proveedor, request.user, f'Evaluó: cumplimiento {ev.cumplimiento}/5, calidad {ev.calidad}/5')
        messages.success(request, 'Evaluación registrada.')
    else:
        messages.error(request, 'Completa la nota de cumplimiento y de calidad.')
    return ir_a(proveedor, 'evaluacion')


@login_required
@permission_required('proveedores.change_proveedor', raise_exception=True)
@require_POST
def crear_acceso(request, pk):
    proveedor = get_object_or_404(Proveedor, pk=pk)
    if proveedor.usuario_id:
        messages.error(request, 'Este proveedor ya tiene acceso al portal.')
        return ir_a(proveedor)
    if not proveedor.activo:
        messages.error(request, 'Reactiva el proveedor antes de darle acceso.')
        return ir_a(proveedor)
    form = AccesoPortalForm(request.POST)
    if not form.is_valid():
        for errores in form.errors.values():
            for error in errores:
                messages.error(request, error)
        return ir_a(proveedor)
    with transaction.atomic():
        # Cuenta sin permisos de gestión: solo podrá entrar al portal del proveedor.
        usuario = get_user_model().objects.create_user(
            username=form.cleaned_data['usuario'], password=form.cleaned_data['clave'],
            email=proveedor.correo, first_name=proveedor.nombre_visible[:150], is_staff=False)
        proveedor.usuario = usuario
        proveedor.save(update_fields=['usuario', 'actualizado'])
        registrar(proveedor, request.user, f'Creó el acceso al portal (usuario {usuario.username})')
    messages.success(request, f'Acceso creado. Entrega al proveedor su usuario "{usuario.username}" y la contraseña por un canal seguro.')
    return ir_a(proveedor)


@login_required
@permission_required('proveedores.change_proveedor', raise_exception=True)
@require_POST
def quitar_acceso(request, pk):
    proveedor = get_object_or_404(Proveedor, pk=pk)
    if proveedor.usuario_id:
        usuario = proveedor.usuario
        usuario.is_active = False  # se desactiva (no se borra) para conservar la trazabilidad
        usuario.save(update_fields=['is_active'])
        proveedor.usuario = None
        proveedor.save(update_fields=['usuario', 'actualizado'])
        registrar(proveedor, request.user, f'Quitó el acceso al portal (usuario {usuario.username})')
        messages.success(request, 'Acceso al portal desactivado.')
    return ir_a(proveedor)
