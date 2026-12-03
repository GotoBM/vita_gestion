import mimetypes
from urllib.parse import urlencode

from django.contrib import messages
from django.contrib.auth.decorators import login_required, permission_required
from django.core.exceptions import PermissionDenied
from django.core.paginator import Paginator
from django.db import transaction
from django.db.models import Count, Q
from django.db.models.functions import Coalesce
from django.http import FileResponse, Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.clickjacking import xframe_options_sameorigin
from django.views.decorators.http import require_POST

from accesos.alcance import comunicados_de, comunidades_de, es_global, ids_comunidades
from .envio import enviar_pendientes, programar_o_publicar, publicar_programados, registrar, resumen_destinatarios
from .forms import ComunicadoForm, RechazoForm
from .models import AdjuntoComunicado, Comunicado, EnvioComunicado

E = Comunicado.Estado
POR_PAGINA = 18


def entero_o_none(valor):
    try:
        numero = int(valor)
    except (TypeError, ValueError):
        return None
    return numero if numero > 0 else None


def puede_modificar(usuario, comunicado):
    """Exige el permiso y que TODAS las comunidades del comunicado sean del usuario."""
    if not usuario.has_perm('comunicaciones.change_comunicado'):
        return False
    if es_global(usuario):
        return True
    propias = ids_comunidades(usuario)
    return all(c.pk in propias for c in comunicado.lista_comunidades())


def puede_aprobar(usuario, comunicado):
    return usuario.has_perm('comunicaciones.aprobar_comunicado') and puede_modificar(usuario, comunicado)


def guardar_adjuntos(comunicado, archivos, usuario):
    for archivo in archivos:
        adjunto = AdjuntoComunicado(comunicado=comunicado, nombre_original=archivo.name[:200],
                                    tamano=archivo.size or 0, subido_por=usuario)
        adjunto.archivo.save(archivo.name, archivo, save=False)
        adjunto.save()


@login_required
@permission_required('comunicaciones.view_comunicado', raise_exception=True)
def lista(request):
    publicar_programados()  # además del comando programado, por si no está configurado
    vista = 'lista' if request.GET.get('vista') == 'lista' else 'tarjetas'
    q = request.GET.get('q', '').strip()
    comunidad_id = entero_o_none(request.GET.get('comunidad'))
    tipo = request.GET.get('tipo', '')
    estado = request.GET.get('estado', '')

    base = comunicados_de(request.user)
    if comunidad_id:
        base = base.filter(comunidades__id=comunidad_id).distinct()
    if q:
        base = base.filter(Q(titulo__icontains=q) | Q(contenido__icontains=q)).distinct()

    conteo = dict(base.values_list('estado').annotate(n=Count('pk', distinct=True)))
    indicadores = {
        'borradores': conteo.get(E.BORRADOR, 0), 'pendientes': conteo.get(E.PENDIENTE, 0),
        'programados': conteo.get(E.PROGRAMADO, 0), 'publicados': conteo.get(E.PUBLICADO, 0),
    }

    comunicados = base
    if tipo in Comunicado.Tipo.values:
        comunicados = comunicados.filter(tipo=tipo)
    else:
        tipo = ''
    if estado in E.values:
        comunicados = comunicados.filter(estado=estado)
    else:
        estado = ''
        comunicados = comunicados.exclude(estado__in=[E.ARCHIVADO, E.CANCELADO])
    comunicados = comunicados.annotate(
        orden=Coalesce('publicado_en', 'publicar_en', 'actualizado'),
        num_adjuntos=Count('adjuntos', distinct=True),
    ).order_by('-orden', '-id').select_related('creado_por').prefetch_related('comunidades')

    page_obj = Paginator(comunicados, POR_PAGINA).get_page(request.GET.get('page'))
    filtros = {k: v for k, v in {'q': q, 'comunidad': comunidad_id or '', 'tipo': tipo, 'estado': estado}.items() if v}
    return render(request, 'comunicaciones/lista.html', {
        'admin_section': 'comunicaciones', 'vista': vista,
        'comunicados': page_obj.object_list, 'page_obj': page_obj, 'total': page_obj.paginator.count,
        'indicadores': indicadores, 'comunidades': comunidades_de(request.user).order_by('nombre'),
        'tipos': Comunicado.Tipo.choices, 'estados': E.choices,
        'q': q, 'comunidad_id': comunidad_id, 'tipo': tipo, 'estado': estado,
        'filtros_qs': urlencode({**filtros, 'vista': vista}), 'filtros_sin_vista': urlencode(filtros),
        'hay_filtros': bool(filtros),
    })


def formulario(request, comunicado=None):
    usuario = request.user
    if request.method == 'POST':
        form = ComunicadoForm(request.POST, request.FILES, instance=comunicado, usuario=usuario)
        if form.is_valid():
            nuevo = comunicado is None
            estado_anterior = comunicado.estado if comunicado else None
            cambios = [form.fields[c].label for c in form.changed_data if c != 'adjuntos']
            with transaction.atomic():
                obj = form.save(commit=False)
                if nuevo:
                    obj.creado_por = usuario
                # Cualquier cambio de contenido vuelve a borrador: hay que revisarlo y enviarlo de nuevo.
                obj.estado, obj.aprobado_por, obj.aprobado_en = E.BORRADOR, None, None
                obj.save()
                form.save_m2m()
                guardar_adjuntos(obj, form.cleaned_data['adjuntos'], usuario)
                if nuevo:
                    registrar(obj, usuario, 'Creó el borrador')
                else:
                    accion = 'Editó: ' + ', '.join(cambios).lower() if cambios else 'Editó el comunicado'
                    if form.cleaned_data['adjuntos']:
                        accion += f' · agregó {len(form.cleaned_data["adjuntos"])} adjunto(s)'
                    if estado_anterior != E.BORRADOR:
                        accion += ' · vuelve a borrador'
                    registrar(obj, usuario, accion)
            if nuevo:
                messages.success(request, 'Borrador guardado. Revisa los destinatarios y envíalo cuando esté listo.')
            elif estado_anterior != E.BORRADOR:
                messages.success(request, 'Cambios guardados. El comunicado volvió a borrador: envíalo de nuevo.')
            else:
                messages.success(request, 'Cambios guardados.')
            return redirect('comunicaciones:detalle', obj.pk)
    else:
        inicial = {}
        if comunicado is None:
            comunidad = entero_o_none(request.GET.get('comunidad'))
            if comunidad:
                inicial['comunidades'] = [comunidad]
            if request.GET.get('tipo') in Comunicado.Tipo.values:
                inicial['tipo'] = request.GET['tipo']
        form = ComunicadoForm(instance=comunicado, initial=inicial, usuario=usuario)
    return render(request, 'comunicaciones/form.html', {
        'form': form, 'com': comunicado, 'admin_section': 'comunicaciones',
        'titulo': 'Editar comunicado' if comunicado else 'Nuevo comunicado',
        'puede_aprobar_global': usuario.has_perm('comunicaciones.aprobar_comunicado'),
    })


@login_required
@permission_required('comunicaciones.add_comunicado', raise_exception=True)
def crear(request):
    return formulario(request)


def comunicado_modificable(request, pk):
    com = get_object_or_404(comunicados_de(request.user).prefetch_related('comunidades'), pk=pk)
    if not puede_modificar(request.user, com):
        raise PermissionDenied('No puedes modificar este comunicado.')
    return com


@login_required
def editar(request, pk):
    com = comunicado_modificable(request, pk)
    if not com.editable:
        messages.error(request, 'Un comunicado publicado, archivado o cancelado ya no se puede editar.')
        return redirect('comunicaciones:detalle', com.pk)
    return formulario(request, com)


@login_required
def detalle(request, pk):
    publicar_programados()
    com = get_object_or_404(
        comunicados_de(request.user).select_related('creado_por', 'aprobado_por').prefetch_related(
            'comunidades', 'unidades__comunidad', 'adjuntos'), pk=pk)
    envios = com.envios.select_related('comunidad')
    if not es_global(request.user):
        # Solo los destinatarios de las comunidades propias (datos personales).
        envios = envios.filter(comunidad_id__in=ids_comunidades(request.user))
    conteo_envios = dict(com.envios.values_list('estado').annotate(n=Count('pk')))
    return render(request, 'comunicaciones/detalle.html', {
        'com': com, 'admin_section': 'comunicaciones',
        'destinatarios': resumen_destinatarios(com) if com.editable else None,
        'envios': envios, 'conteo_envios': {
            'enviados': conteo_envios.get(EnvioComunicado.Estado.ENVIADO, 0),
            'errores': conteo_envios.get(EnvioComunicado.Estado.ERROR, 0),
            'sin_correo': conteo_envios.get(EnvioComunicado.Estado.SIN_CORREO, 0),
            'omitidos': conteo_envios.get(EnvioComunicado.Estado.OMITIDO, 0),
            'pendientes': conteo_envios.get(EnvioComunicado.Estado.PENDIENTE, 0),
        },
        'historial': com.historial.select_related('usuario')[:40],
        'puede_modificar': puede_modificar(request.user, com),
        'puede_aprobar': puede_aprobar(request.user, com),
        'rechazo_form': RechazoForm(),
    })


@login_required
@require_POST
def enviar(request, pk):
    """Desde borrador: a aprobación, o directamente a programado/publicado."""
    com = comunicado_modificable(request, pk)
    if com.estado != E.BORRADOR:
        messages.error(request, 'Solo se envía un comunicado en borrador.')
        return redirect('comunicaciones:detalle', com.pk)
    if com.publicar_en and com.publicar_en < timezone.now():
        com.publicar_en = None  # la fecha elegida ya pasó mientras era borrador: se publica ahora
    if com.requiere_aprobacion and not puede_aprobar(request.user, com):
        com.estado, com.motivo_rechazo = E.PENDIENTE, ''
        com.save()
        registrar(com, request.user, 'Envió a aprobación (' + ', '.join(com.motivos_aprobacion) + ')')
        messages.success(request, 'Enviado a aprobación. Se publicará cuando un administrador lo apruebe.')
        return redirect('comunicaciones:detalle', com.pk)
    com.motivo_rechazo = ''
    if com.requiere_aprobacion:
        com.aprobado_por, com.aprobado_en = request.user, timezone.now()
    resultado = programar_o_publicar(com, request.user)
    if resultado == E.PROGRAMADO:
        messages.success(request, f'Programado para el {timezone.localtime(com.publicar_en):%d-%m-%Y a las %H:%M}.')
    else:
        avisar_publicacion(request, com)
    return redirect('comunicaciones:detalle', com.pk)


def avisar_publicacion(request, com):
    texto = 'Comunicado publicado.'
    if com.canal_correo:
        enviados = com.envios.filter(estado=EnvioComunicado.Estado.ENVIADO).count()
        errores = com.envios.filter(estado=EnvioComunicado.Estado.ERROR).count()
        texto += f' Correos enviados: {enviados}.'
        if errores:
            messages.error(request, f'{errores} correo(s) no se pudieron enviar. Revisa el detalle y reintenta.')
    messages.success(request, texto)


@login_required
@require_POST
def aprobar(request, pk):
    com = get_object_or_404(comunicados_de(request.user).prefetch_related('comunidades'), pk=pk)
    if not puede_aprobar(request.user, com):
        raise PermissionDenied('No puedes aprobar comunicados.')
    if com.estado != E.PENDIENTE:
        messages.error(request, 'Este comunicado no está pendiente de aprobación.')
        return redirect('comunicaciones:detalle', com.pk)
    com.aprobado_por, com.aprobado_en, com.motivo_rechazo = request.user, timezone.now(), ''
    if com.publicar_en and com.publicar_en < timezone.now():
        com.publicar_en = None
    registrar(com, request.user, 'Aprobó el comunicado')
    if programar_o_publicar(com, request.user) == E.PROGRAMADO:
        messages.success(request, f'Aprobado y programado para el {timezone.localtime(com.publicar_en):%d-%m-%Y a las %H:%M}.')
    else:
        avisar_publicacion(request, com)
    return redirect('comunicaciones:detalle', com.pk)


@login_required
@require_POST
def rechazar(request, pk):
    com = get_object_or_404(comunicados_de(request.user).prefetch_related('comunidades'), pk=pk)
    if not puede_aprobar(request.user, com):
        raise PermissionDenied('No puedes rechazar comunicados.')
    form = RechazoForm(request.POST)
    if com.estado != E.PENDIENTE:
        messages.error(request, 'Este comunicado no está pendiente de aprobación.')
    elif form.is_valid():
        com.estado, com.motivo_rechazo = E.BORRADOR, form.cleaned_data['motivo']
        com.save()
        registrar(com, request.user, f'Rechazó el comunicado: {com.motivo_rechazo}')
        messages.success(request, 'Comunicado devuelto a borrador con el motivo del rechazo.')
    else:
        messages.error(request, 'Indica el motivo del rechazo.')
    return redirect('comunicaciones:detalle', com.pk)


@login_required
@require_POST
def cancelar(request, pk):
    com = comunicado_modificable(request, pk)
    if not com.editable:
        messages.error(request, 'Solo se cancela un comunicado que aún no se publica.')
        return redirect('comunicaciones:detalle', com.pk)
    com.estado = E.CANCELADO
    com.save()
    registrar(com, request.user, 'Canceló el comunicado')
    messages.success(request, 'Comunicado cancelado. No se publicará.')
    return redirect('comunicaciones:detalle', com.pk)


@login_required
@require_POST
def archivar(request, pk):
    """Archivar en vez de borrar; reactivar no vuelve a enviar correos."""
    com = comunicado_modificable(request, pk)
    if com.estado == E.PUBLICADO:
        com.estado, accion, aviso = E.ARCHIVADO, 'Archivó el comunicado', 'Comunicado archivado.'
    elif com.estado == E.ARCHIVADO:
        com.estado, accion, aviso = E.PUBLICADO, 'Lo volvió a mostrar como publicado', 'Comunicado reactivado (sin reenviar correos).'
    else:
        messages.error(request, 'Solo se archiva un comunicado publicado.')
        return redirect('comunicaciones:detalle', com.pk)
    com.save()
    registrar(com, request.user, accion)
    messages.success(request, aviso)
    return redirect('comunicaciones:detalle', com.pk)


@login_required
@require_POST
def reintentar(request, pk):
    com = comunicado_modificable(request, pk)
    if com.estado != E.PUBLICADO:
        messages.error(request, 'Solo se reintentan envíos de un comunicado publicado.')
        return redirect('comunicaciones:detalle', com.pk)
    enviados, errores = enviar_pendientes(com, solo_errores=True)
    registrar(com, request.user, f'Reintentó correos con error: {enviados} enviado(s), {errores} con error')
    if errores:
        messages.error(request, f'{errores} correo(s) siguen con error.')
    if enviados:
        messages.success(request, f'{enviados} correo(s) enviados.')
    if not enviados and not errores:
        messages.success(request, 'No había correos con error.')
    return redirect('comunicaciones:detalle', com.pk)


@login_required
@require_POST
def quitar_adjunto(request, pk, adjunto_id):
    com = comunicado_modificable(request, pk)
    adjunto = get_object_or_404(com.adjuntos, pk=adjunto_id)
    if not com.editable:
        messages.error(request, 'El comunicado ya se publicó: sus adjuntos no se pueden quitar.')
        return redirect('comunicaciones:detalle', com.pk)
    nombre = adjunto.nombre_original
    adjunto.archivo.delete(save=False)
    adjunto.delete()
    registrar(com, request.user, f'Quitó el adjunto {nombre}')
    messages.success(request, f'Se quitó «{nombre}».')
    return redirect('comunicaciones:detalle', com.pk)


@login_required
@xframe_options_sameorigin
def adjunto(request, pk, adjunto_id):
    com = get_object_or_404(comunicados_de(request.user), pk=pk)
    adj = get_object_or_404(com.adjuntos, pk=adjunto_id)
    try:
        contenido = adj.archivo.open('rb')
    except FileNotFoundError:
        raise Http404('El archivo ya no está disponible.')
    descargar = request.GET.get('descargar') == '1' or not adj.previsualizable
    tipo, _ = mimetypes.guess_type(adj.nombre_original)
    respuesta = FileResponse(contenido, as_attachment=descargar, filename=adj.nombre_original,
                             content_type=tipo or 'application/octet-stream')
    respuesta['Cache-Control'] = 'private, no-store'
    respuesta['X-Content-Type-Options'] = 'nosniff'
    return respuesta
