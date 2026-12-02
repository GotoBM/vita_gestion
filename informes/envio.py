"""Envío de los informes programados (comando `enviar_informes_programados`, una vez al día).

El informe se arma por destinatario, con sus propios permisos: quien no puede ver finanzas
recibe el informe sin la sección financiera. Antes de enviar se revalida que la persona siga
activa, con permiso y con acceso a la comunidad; si no, se omite y queda anotado.
"""
from django.conf import settings
from django.core.mail import EmailMultiAlternatives, get_connection
from django.template.loader import render_to_string
from django.utils import timezone

from finanzas.servicio import periodo_de
from .forms import tiene_acceso
from .models import InformeProgramado, RegistroInforme
from .reportes import informe_mensual


def periodo_anterior(hoy=None):
    hoy = hoy or timezone.localdate()
    return periodo_de(f'{hoy.year}-{hoy.month:02d}').anterior()


def enviar(programado, periodo, conexion=None):
    enviados, omitidos, errores = 0, [], []
    conexion = conexion or get_connection()
    for usuario in programado.destinatarios.all():
        nombre = usuario.get_full_name() or usuario.username
        if not usuario.email or not tiene_acceso(usuario, programado.comunidad):
            omitidos.append(nombre)
            continue
        datos = informe_mensual(usuario, programado.comunidad, periodo)
        contexto = {**datos, 'destinatario': usuario, 'programado': programado,
                    'url_base': getattr(settings, 'SITIO_URL', '').rstrip('/')}
        asunto = f'[{programado.comunidad.nombre}] Informe mensual · {periodo.etiqueta}'
        correo = EmailMultiAlternatives(
            asunto[:200], render_to_string('informes/correo_mensual.txt', contexto),
            settings.DEFAULT_FROM_EMAIL, [usuario.email], connection=conexion)
        correo.attach_alternative(render_to_string('informes/correo_mensual.html', contexto), 'text/html')
        try:
            correo.send()
        except Exception as error:  # se registra y se sigue con el resto
            errores.append(f'{nombre}: {error}'[:80])
            continue
        enviados += 1
        RegistroInforme.objects.create(
            usuario=usuario, informe='mensual', titulo='Informe mensual de comunidad',
            formato=RegistroInforme.Formato.CORREO, comunidad=programado.comunidad, periodo=periodo.valor,
            programado=programado)
    partes = [f'{enviados} enviado{"s" if enviados != 1 else ""}']
    if omitidos:
        partes.append('omitidos (sin acceso o sin correo): ' + ', '.join(omitidos))
    if errores:
        partes.append('errores: ' + '; '.join(errores))
    programado.ultimo_periodo = periodo.valor
    programado.ultimo_envio = timezone.now()
    programado.ultimo_resultado = ' · '.join(partes)[:250]
    programado.save(update_fields=['ultimo_periodo', 'ultimo_envio', 'ultimo_resultado'])
    return enviados


def enviar_pendientes(hoy=None):
    """Envía el informe del mes anterior a los programados cuyo día ya llegó y aún no lo reciben.

    Usar `dia <= hoy` permite ponerse al día si el comando no corrió justo ese día.
    """
    hoy = hoy or timezone.localdate()
    periodo = periodo_anterior(hoy)
    total = 0
    conexion = get_connection()
    programados = InformeProgramado.objects.filter(activo=True, dia__lte=hoy.day).exclude(
        ultimo_periodo=periodo.valor).select_related('comunidad')
    for programado in programados:
        total += enviar(programado, periodo, conexion)
    return total
