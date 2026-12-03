"""Destinatarios, publicación y envío por correo de los comunicados.

- Cada residente recibe un correo individual: nunca se comparte la lista de
  destinatarios (protección de datos personales en envíos masivos).
- Publicar es idempotente: el cambio de estado se hace con una actualización
  condicional, de modo que un comunicado programado no se envía dos veces aunque
  coincidan el comando programado y una visita al panel.
- El correo solo informa "enviado" o "error" (lo que sabe el servidor de correo);
  la entrega y la lectura no se registran porque el canal no lo informa.
"""
import logging
from collections import OrderedDict

from django.conf import settings
from django.core.mail import EmailMessage, get_connection
from django.db import transaction
from django.db.models import Q
from django.utils import timezone

from residentes.models import RelacionUnidad
from .models import Comunicado, EnvioComunicado, HistorialComunicado

logger = logging.getLogger(__name__)
E = Comunicado.Estado
P = Comunicado.Publico
T = RelacionUnidad.Tipo


def registrar(comunicado, usuario, accion):
    HistorialComunicado.objects.create(comunicado=comunicado, usuario=usuario, accion=accion[:250])


def relaciones_destino(comunicado):
    """Relaciones vigentes de residentes activos que corresponden al público elegido."""
    hoy = timezone.localdate()
    relaciones = RelacionUnidad.objects.filter(
        unidad__comunidad__in=comunicado.comunidades.all(), unidad__activa=True,
        residente__estado='activo', fecha_inicio__lte=hoy,
    ).filter(Q(fecha_termino__isnull=True) | Q(fecha_termino__gte=hoy))
    if comunicado.publico == P.PROPIETARIOS:
        relaciones = relaciones.filter(tipo=T.PROPIETARIO)
    elif comunicado.publico == P.ARRENDATARIOS:
        relaciones = relaciones.filter(tipo__in=[T.ARRENDATARIO, T.AUTORIZADO])
    elif comunicado.publico == P.UNIDADES:
        relaciones = relaciones.filter(unidad__in=comunicado.unidades.all())
    return relaciones.select_related('residente', 'unidad__comunidad').order_by(
        'residente__apellidos', 'residente__nombres', 'unidad__torre', 'unidad__identificador')


def destinatarios(comunicado):
    """Un elemento por residente: {'residente', 'comunidad', 'unidades': [...]}."""
    por_residente = OrderedDict()
    for rel in relaciones_destino(comunicado):
        item = por_residente.setdefault(rel.residente_id, {
            'residente': rel.residente, 'comunidad': rel.unidad.comunidad, 'unidades': []})
        etiqueta = rel.unidad.identificador + (f' (torre {rel.unidad.torre})' if rel.unidad.torre else '')
        if etiqueta not in item['unidades']:
            item['unidades'].append(etiqueta)
    return list(por_residente.values())


def resumen_destinatarios(comunicado):
    lista = destinatarios(comunicado)
    con_correo = sum(1 for d in lista if d['residente'].correo)
    return {'total': len(lista), 'con_correo': con_correo, 'sin_correo': len(lista) - con_correo}


def crear_envios(comunicado):
    """Registra un envío por residente (uno por dirección de correo, sin duplicados)."""
    correos_vistos = set()
    envios = []
    urgente = comunicado.prioridad == Comunicado.Prioridad.URGENTE or comunicado.tipo == Comunicado.Tipo.URGENTE
    for d in destinatarios(comunicado):
        r = d['residente']
        correo = (r.correo or '').strip()
        if correo and correo.lower() in correos_vistos:
            continue
        if correo:
            correos_vistos.add(correo.lower())
        envios.append(EnvioComunicado(
            comunicado=comunicado, residente=r, comunidad=d['comunidad'], nombre=r.nombre_completo[:210],
            correo=correo, unidades=', '.join(d['unidades'])[:250],
            estado=(EnvioComunicado.Estado.SIN_CORREO if not correo
                    # Quien pidió no recibir correos (desde su portal) solo lo ve en el portal, salvo urgencias.
                    else EnvioComunicado.Estado.OMITIDO if not r.recibe_correos and not urgente
                    else EnvioComunicado.Estado.PENDIENTE),
        ))
    EnvioComunicado.objects.bulk_create(envios)
    return len(envios)


def armar_correo(comunicado, envio, adjuntos):
    comunidades = ', '.join(c.nombre for c in comunicado.comunidades.all())
    asunto = f'[{comunidades}] {comunicado.titulo}' if not comunicado.es_masivo else f'[Vita Gestión] {comunicado.titulo}'
    if comunicado.prioridad == Comunicado.Prioridad.URGENTE or comunicado.tipo == Comunicado.Tipo.URGENTE:
        asunto = f'URGENTE: {asunto}'
    cuerpo = (
        f'Hola {envio.nombre}:\n\n'
        f'{comunicado.contenido}\n\n'
        f'—\n{comunicado.get_tipo_display()} · {comunidades}\n'
        'Este mensaje lo envía la administración de tu comunidad a través de Vita Gestión.\n'
    )
    correo = EmailMessage(asunto[:200], cuerpo, settings.DEFAULT_FROM_EMAIL, [envio.correo])
    for adjunto in adjuntos:
        correo.attach(adjunto['nombre'], adjunto['contenido'])
    return correo


def leer_adjuntos(comunicado):
    adjuntos = []
    for a in comunicado.adjuntos.all():
        try:
            with a.archivo.open('rb') as f:
                adjuntos.append({'nombre': a.nombre_original, 'contenido': f.read()})
        except FileNotFoundError:
            logger.warning('Adjunto %s de %s no encontrado', a.pk, comunicado.codigo)
    return adjuntos


def enviar_pendientes(comunicado, solo_errores=False):
    """Envía los correos pendientes (o reintenta los con error). Devuelve (enviados, errores)."""
    estados = [EnvioComunicado.Estado.ERROR] if solo_errores else [EnvioComunicado.Estado.PENDIENTE]
    envios = list(comunicado.envios.filter(estado__in=estados))
    if not envios:
        return 0, 0
    adjuntos = leer_adjuntos(comunicado)
    enviados = errores = 0
    try:
        conexion = get_connection()
        conexion.open()
    except Exception as error:  # servidor de correo no disponible: todos quedan con error
        conexion = None
        motivo = f'No se pudo conectar con el servidor de correo: {error}'[:300]
    for envio in envios:
        envio.intentos += 1
        if conexion is None:
            envio.estado, envio.error = EnvioComunicado.Estado.ERROR, motivo
        else:
            try:
                conexion.send_messages([armar_correo(comunicado, envio, adjuntos)])
                envio.estado, envio.error, envio.enviado_en = EnvioComunicado.Estado.ENVIADO, '', timezone.now()
            except Exception as error:
                envio.estado, envio.error = EnvioComunicado.Estado.ERROR, str(error)[:300] or 'Error desconocido'
        if envio.estado == EnvioComunicado.Estado.ENVIADO:
            enviados += 1
        else:
            errores += 1
        envio.save(update_fields=['estado', 'error', 'enviado_en', 'intentos'])
    if conexion is not None:
        conexion.close()
    return enviados, errores


def publicar(comunicado, usuario=None, desde=(E.BORRADOR, E.PENDIENTE, E.PROGRAMADO)):
    """Publica ahora. Devuelve False si otro proceso ya lo publicó o cambió de estado."""
    ahora = timezone.now()
    with transaction.atomic():
        cambiados = Comunicado.objects.filter(pk=comunicado.pk, estado__in=desde).update(
            estado=E.PUBLICADO, publicado_en=ahora, actualizado=ahora)
        if not cambiados:
            return False
        comunicado.estado, comunicado.publicado_en = E.PUBLICADO, ahora
        total = crear_envios(comunicado) if comunicado.canal_correo else 0
        registrar(comunicado, usuario, 'Publicó el comunicado' if usuario else 'Publicación programada')
    if comunicado.canal_correo:
        enviados, errores = enviar_pendientes(comunicado)
        omitidos = comunicado.envios.filter(estado=EnvioComunicado.Estado.OMITIDO).count()
        sin_correo = total - enviados - errores - omitidos
        detalle = f'Correo: {enviados} enviado{"s" if enviados != 1 else ""}'
        if errores:
            detalle += f', {errores} con error'
        if sin_correo:
            detalle += f', {sin_correo} sin correo registrado'
        if omitidos:
            detalle += f', {omitidos} prefiere{"n" if omitidos != 1 else ""} no recibir correos'
        registrar(comunicado, usuario, detalle)
    return True


def programar_o_publicar(comunicado, usuario):
    """Tras enviar (sin requerir aprobación) o aprobar: programa si la fecha es futura, si no publica."""
    if comunicado.publicar_en and comunicado.publicar_en > timezone.now():
        comunicado.estado = E.PROGRAMADO
        comunicado.save()
        registrar(comunicado, usuario,
                  f'Programó la publicación para el {timezone.localtime(comunicado.publicar_en):%d-%m-%Y %H:%M}')
        return E.PROGRAMADO
    comunicado.save()
    publicar(comunicado, usuario)
    return E.PUBLICADO


def publicar_programados():
    """Publica los programados cuya fecha ya llegó. Devuelve cuántos publicó."""
    publicados = 0
    vencidos = Comunicado.objects.filter(estado=E.PROGRAMADO, publicar_en__lte=timezone.now())
    for comunicado in vencidos.prefetch_related('comunidades'):
        if publicar(comunicado, None, desde=(E.PROGRAMADO,)):
            publicados += 1
    return publicados
