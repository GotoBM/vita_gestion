import mimetypes
from datetime import timedelta
from pathlib import Path
from urllib.parse import urlencode

from django.contrib import messages
from django.contrib.auth.decorators import login_required, permission_required
from django.core.exceptions import PermissionDenied
from django.core.files.base import ContentFile
from django.core.paginator import Paginator
from django.db import transaction
from django.db.models import Count, Max, Q
from django.http import FileResponse, Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.clickjacking import xframe_options_sameorigin
from django.views.decorators.http import require_POST

from accesos.alcance import comunidades_de, documentos_de, es_global, exigir_comunidad, limitar_comunidades
from .forms import DatosDocumentoForm, NuevaVersionForm, RechazoForm, SubirDocumentosForm
from .models import Documento, HistorialDocumento, VersionDocumento

E = Documento.Estado
POR_PAGINA = 20


def registrar(documento, usuario, accion):
    HistorialDocumento.objects.create(documento=documento, usuario=usuario, accion=accion[:250])


def puede_modificar(usuario, documento):
    """La biblioteca general solo la modifica la administración general."""
    if not usuario.has_perm('documentos.change_documento'):
        return False
    return documento.comunidad_id is not None or es_global(usuario)


def puede_aprobar(usuario, documento):
    return usuario.has_perm('documentos.aprobar_documento') and puede_modificar(usuario, documento)


def estado_tras_cambio(documento, usuario):
    """Estado que corresponde después de cargar o cambiar contenido."""
    documento.motivo_rechazo = ''
    if documento.requiere_aprobacion and not puede_aprobar(usuario, documento):
        documento.aprobado_por, documento.aprobado_en = None, None
        return E.PENDIENTE
    if documento.requiere_aprobacion:
        documento.aprobado_por, documento.aprobado_en = usuario, timezone.now()
    return E.VIGENTE


def agregar_version(documento, archivo, nombre_original, usuario, nota=''):
    numero = (documento.versiones.aggregate(m=Max('numero'))['m'] or 0) + 1
    version = VersionDocumento(
        documento=documento, numero=numero, nombre_original=nombre_original[:200],
        tamano=archivo.size or 0, nota=nota, subida_por=usuario)
    version.archivo.save(nombre_original, archivo, save=False)
    version.save()
    return version


def alertas(documentos):
    """Ids de documentos por vencer y vencidos (cada uno con su propia anticipación)."""
    hoy = timezone.localdate()
    por_vencer, vencidos = [], []
    for pk, vence, aviso in documentos.exclude(estado=E.ARCHIVADO).filter(vence__isnull=False).values_list(
            'pk', 'vence', 'aviso_dias'):
        if vence < hoy:
            vencidos.append(pk)
        elif vence <= hoy + timedelta(days=aviso):
            por_vencer.append(pk)
    return por_vencer, vencidos


def entero_o_none(valor):
    try:
        numero = int(valor)
    except (TypeError, ValueError):
        return None
    return numero if numero > 0 else None


@login_required
@permission_required('documentos.view_documento', raise_exception=True)
def lista(request):
    q = request.GET.get('q', '').strip()
    carpeta = request.GET.get('comunidad', '')
    categoria = request.GET.get('categoria', '')
    estado = request.GET.get('estado', '')
    alerta = request.GET.get('alerta', '')

    visibles = documentos_de(request.user)
    base = visibles
    comunidad_id = entero_o_none(carpeta)
    if carpeta == 'general':
        base = base.filter(comunidad__isnull=True)
    elif comunidad_id:
        base = base.filter(comunidad_id=comunidad_id)
    if q:
        base = base.filter(
            Q(nombre__icontains=q) | Q(descripcion__icontains=q) | Q(etiquetas__icontains=q)
            | Q(versiones__nombre_original__icontains=q) | Q(comunidad__nombre__icontains=q)
        ).distinct()

    por_vencer, vencidos = alertas(base)
    activos = base.exclude(estado=E.ARCHIVADO)
    indicadores = {
        'vigentes': activos.filter(estado=E.VIGENTE).count(),
        'pendientes': activos.filter(estado=E.PENDIENTE).count(),
        'por_vencer': len(por_vencer),
        'vencidos': len(vencidos),
    }
    conteo_categorias = dict(activos.values_list('categoria').annotate(n=Count('pk', distinct=True)))
    categorias = [(valor, nombre, conteo_categorias.get(valor, 0)) for valor, nombre in Documento.Categoria.choices]

    documentos = base
    if categoria in Documento.Categoria.values:
        documentos = documentos.filter(categoria=categoria)
    if estado in E.values:
        documentos = documentos.filter(estado=estado)
    else:
        estado = ''
        documentos = documentos.exclude(estado=E.ARCHIVADO)
    if alerta == 'por_vencer':
        documentos = documentos.filter(pk__in=por_vencer)
    elif alerta == 'vencido':
        documentos = documentos.filter(pk__in=vencidos)
    else:
        alerta = ''
    documentos = documentos.select_related('comunidad', 'responsable').prefetch_related('versiones')

    # Carpetas: biblioteca general + una por comunidad visible, con su cantidad de documentos activos.
    por_comunidad = dict(visibles.exclude(estado=E.ARCHIVADO).values_list('comunidad').annotate(n=Count('pk')))
    carpetas = [{'valor': 'general', 'nombre': 'Biblioteca general', 'total': por_comunidad.get(None, 0),
                 'icono': 'bi-collection'}]
    carpetas += [{'valor': str(c.pk), 'nombre': c.nombre, 'total': por_comunidad.get(c.pk, 0), 'icono': 'bi-folder2'}
                 for c in comunidades_de(request.user).order_by('nombre')]

    page_obj = Paginator(documentos, POR_PAGINA).get_page(request.GET.get('page'))
    filtros = {k: v for k, v in {'q': q, 'comunidad': carpeta, 'categoria': categoria, 'estado': estado,
                                 'alerta': alerta}.items() if v}
    return render(request, 'documentos/lista.html', {
        'admin_section': 'documentos',
        'documentos': page_obj.object_list, 'page_obj': page_obj, 'total': page_obj.paginator.count,
        'indicadores': indicadores, 'categorias': categorias, 'carpetas': carpetas,
        'estados': E.choices, 'q': q, 'carpeta': carpeta, 'categoria': categoria, 'estado': estado,
        'alerta': alerta, 'filtros_qs': urlencode(filtros),
        'filtros_carpeta_qs': urlencode({k: v for k, v in filtros.items() if k != 'comunidad'}),
        'hay_filtros': bool(filtros),
    })


@login_required
@permission_required('documentos.add_documento', raise_exception=True)
def subir(request):
    usuario = request.user
    opciones = {'comunidad_obligatoria': not es_global(usuario)}
    if request.method == 'POST':
        form = limitar_comunidades(SubirDocumentosForm(request.POST, request.FILES, **opciones), usuario)
        if form.is_valid():
            datos = form.cleaned_data
            if datos['comunidad']:
                exigir_comunidad(usuario, datos['comunidad'])
            archivos = datos['archivos']
            creados = []
            with transaction.atomic():
                for archivo in archivos:
                    doc = Documento(**{campo: datos[campo] for campo in DatosDocumentoForm.Meta.fields})
                    doc.nombre = datos['nombre'] if len(archivos) == 1 else Path(archivo.name).stem[:200]
                    doc.creado_por = usuario
                    doc.responsable = doc.responsable or usuario
                    doc.estado = estado_tras_cambio(doc, usuario)
                    doc.save()
                    agregar_version(doc, archivo, archivo.name, usuario, 'Carga inicial')
                    registrar(doc, usuario, 'Subió el documento (v1)'
                              + (' · queda pendiente de aprobación' if doc.estado == E.PENDIENTE else ''))
                    creados.append(doc)
            pendientes = sum(1 for d in creados if d.estado == E.PENDIENTE)
            aviso = f'{len(creados)} documento{"s" if len(creados) != 1 else ""} guardado{"s" if len(creados) != 1 else ""}.'
            if pendientes:
                aviso += ' Por su categoría, debe aprobarlo un administrador antes de quedar vigente.'
            messages.success(request, aviso)
            if len(creados) == 1:
                return redirect('documentos:detalle', creados[0].pk)
            destino = creados[0].comunidad_id or 'general'
            return redirect(f"{reverse('documentos:lista')}?comunidad={destino}")
    else:
        inicial = {}
        carpeta = request.GET.get('comunidad', '')
        if entero_o_none(carpeta):
            inicial['comunidad'] = int(carpeta)
        if request.GET.get('categoria') in Documento.Categoria.values:
            inicial['categoria'] = request.GET['categoria']
        form = limitar_comunidades(SubirDocumentosForm(initial=inicial, **opciones), usuario)
    return render(request, 'documentos/form.html', {
        'form': form, 'titulo': 'Subir documentos', 'admin_section': 'documentos',
        'categorias_aprobacion': [c.value for c in Documento.CATEGORIAS_CON_APROBACION],
        'puede_aprobar_global': usuario.has_perm('documentos.aprobar_documento'),
    })


@login_required
def detalle(request, pk):
    doc = get_object_or_404(
        documentos_de(request.user).select_related('comunidad', 'responsable', 'creado_por', 'aprobado_por'), pk=pk)
    versiones = list(doc.versiones.select_related('subida_por'))
    actual = versiones[0] if versiones else None
    return render(request, 'documentos/detalle.html', {
        'doc': doc, 'actual': actual, 'versiones': versiones,
        'historial': doc.historial.select_related('usuario')[:30],
        'puede_modificar': puede_modificar(request.user, doc),
        'puede_aprobar': puede_aprobar(request.user, doc),
        'version_form': NuevaVersionForm(), 'rechazo_form': RechazoForm(),
        'admin_section': 'documentos',
    })


def documento_modificable(request, pk):
    doc = get_object_or_404(documentos_de(request.user), pk=pk)
    if not puede_modificar(request.user, doc):
        raise PermissionDenied('No puedes modificar este documento.')
    return doc


@login_required
def editar(request, pk):
    doc = documento_modificable(request, pk)
    usuario = request.user
    opciones = {'comunidad_obligatoria': not es_global(usuario)}
    if request.method == 'POST':
        form = limitar_comunidades(DatosDocumentoForm(request.POST, instance=doc, **opciones), usuario)
        if form.is_valid():
            if form.cleaned_data['comunidad']:
                exigir_comunidad(usuario, form.cleaned_data['comunidad'])
            cambios = [form.fields[c].label for c in form.changed_data]
            with transaction.atomic():
                doc = form.save(commit=False)
                if 'categoria' in form.changed_data and doc.estado != E.ARCHIVADO:
                    doc.estado = estado_tras_cambio(doc, usuario)
                doc.save()
                if cambios:
                    registrar(doc, usuario, 'Editó: ' + ', '.join(cambios).lower()
                              + (' · queda pendiente de aprobación' if doc.estado == E.PENDIENTE
                                 and 'categoria' in form.changed_data else ''))
            messages.success(request, 'Datos del documento actualizados.')
            return redirect('documentos:detalle', doc.pk)
    else:
        form = limitar_comunidades(DatosDocumentoForm(instance=doc, **opciones), usuario)
    return render(request, 'documentos/form.html', {
        'form': form, 'doc': doc, 'titulo': 'Editar documento', 'admin_section': 'documentos',
        'categorias_aprobacion': [c.value for c in Documento.CATEGORIAS_CON_APROBACION],
        'puede_aprobar_global': usuario.has_perm('documentos.aprobar_documento'),
    })


def mostrar_errores(request, form):
    for errores in form.errors.values():
        for error in errores:
            messages.error(request, error)


@login_required
@require_POST
def nueva_version(request, pk):
    doc = documento_modificable(request, pk)
    if doc.estado == E.ARCHIVADO:
        messages.error(request, 'Reactiva el documento antes de subir una nueva versión.')
        return redirect('documentos:detalle', doc.pk)
    form = NuevaVersionForm(request.POST, request.FILES)
    if form.is_valid():
        archivo = form.cleaned_data['archivo']
        with transaction.atomic():
            version = agregar_version(doc, archivo, archivo.name, request.user, form.cleaned_data['nota'])
            doc.estado = estado_tras_cambio(doc, request.user)
            doc.save()
            registrar(doc, request.user, f'Subió la versión {version.numero}'
                      + (f': {version.nota}' if version.nota else '')
                      + (' · queda pendiente de aprobación' if doc.estado == E.PENDIENTE else ''))
        messages.success(request, f'Versión {version.numero} guardada.')
    else:
        mostrar_errores(request, form)
    return redirect('documentos:detalle', doc.pk)


@login_required
@require_POST
def restaurar(request, pk, version_id):
    """Recupera una versión anterior creando una nueva (el historial no se reescribe)."""
    doc = documento_modificable(request, pk)
    anterior = get_object_or_404(doc.versiones, pk=version_id)
    if doc.estado == E.ARCHIVADO:
        messages.error(request, 'Reactiva el documento antes de restaurar una versión.')
        return redirect('documentos:detalle', doc.pk)
    try:
        with anterior.archivo.open('rb') as f:
            contenido = ContentFile(f.read())
    except FileNotFoundError:
        raise Http404('El archivo de esa versión ya no está disponible.')
    with transaction.atomic():
        version = agregar_version(doc, contenido, anterior.nombre_original, request.user,
                                  f'Restaurada desde la versión {anterior.numero}')
        doc.estado = estado_tras_cambio(doc, request.user)
        doc.save()
        registrar(doc, request.user, f'Restauró la versión {anterior.numero} como versión {version.numero}'
                  + (' · queda pendiente de aprobación' if doc.estado == E.PENDIENTE else ''))
    messages.success(request, f'Se restauró la versión {anterior.numero} como versión {version.numero}.')
    return redirect('documentos:detalle', doc.pk)


@login_required
@require_POST
def aprobar(request, pk):
    doc = get_object_or_404(documentos_de(request.user), pk=pk)
    if not puede_aprobar(request.user, doc):
        raise PermissionDenied('No puedes aprobar documentos.')
    if doc.estado != E.PENDIENTE:
        messages.error(request, 'Este documento no está pendiente de aprobación.')
        return redirect('documentos:detalle', doc.pk)
    doc.estado, doc.aprobado_por, doc.aprobado_en, doc.motivo_rechazo = E.VIGENTE, request.user, timezone.now(), ''
    doc.save()
    registrar(doc, request.user, 'Aprobó el documento')
    messages.success(request, 'Documento aprobado: ya está vigente.')
    return redirect('documentos:detalle', doc.pk)


@login_required
@require_POST
def rechazar(request, pk):
    doc = get_object_or_404(documentos_de(request.user), pk=pk)
    if not puede_aprobar(request.user, doc):
        raise PermissionDenied('No puedes rechazar documentos.')
    form = RechazoForm(request.POST)
    if doc.estado != E.PENDIENTE:
        messages.error(request, 'Este documento no está pendiente de aprobación.')
    elif form.is_valid():
        doc.estado, doc.motivo_rechazo = E.RECHAZADO, form.cleaned_data['motivo']
        doc.aprobado_por = doc.aprobado_en = None
        doc.save()
        registrar(doc, request.user, f'Rechazó el documento: {doc.motivo_rechazo}')
        messages.success(request, 'Documento rechazado. Quien lo subió puede cargar una versión corregida.')
    else:
        messages.error(request, 'Indica el motivo del rechazo.')
    return redirect('documentos:detalle', doc.pk)


@login_required
@require_POST
def archivar(request, pk):
    """Archivar en vez de borrar: se conserva el archivo y su historial."""
    doc = documento_modificable(request, pk)
    if doc.estado == E.ARCHIVADO:
        doc.estado = E.VIGENTE if (not doc.requiere_aprobacion or doc.aprobado_por_id) else E.PENDIENTE
        accion = 'Reactivó el documento'
    else:
        doc.estado = E.ARCHIVADO
        accion = 'Archivó el documento'
    doc.save()
    registrar(doc, request.user, accion)
    messages.success(request, 'Documento archivado.' if doc.estado == E.ARCHIVADO else 'Documento reactivado.')
    return redirect('documentos:detalle', doc.pk)


@login_required
@xframe_options_sameorigin  # permite la previsualización del PDF dentro de la ficha
def archivo(request, pk, version_id):
    doc = get_object_or_404(documentos_de(request.user), pk=pk)
    version = get_object_or_404(doc.versiones, pk=version_id)
    try:
        contenido = version.archivo.open('rb')
    except FileNotFoundError:
        raise Http404('El archivo ya no está disponible.')
    descargar = request.GET.get('descargar') == '1' or not version.previsualizable
    tipo, _ = mimetypes.guess_type(version.nombre_original)
    respuesta = FileResponse(contenido, as_attachment=descargar, filename=version.nombre_original,
                             content_type=tipo or 'application/octet-stream')
    respuesta['Cache-Control'] = 'private, no-store'
    respuesta['X-Content-Type-Options'] = 'nosniff'
    return respuesta
