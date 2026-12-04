"""Pantallas de la verificación en dos pasos: activar, verificar al entrar, códigos de respaldo y desactivar."""
from datetime import timedelta
from urllib.parse import quote

from django.conf import settings
from django.contrib import messages
from django.contrib.auth import logout
from django.contrib.auth.decorators import login_required
from django.db import transaction
from django.shortcuts import redirect, render, resolve_url
from django.utils import timezone
from django.utils.safestring import mark_safe
from django.utils.http import url_has_allowed_host_and_scheme
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_POST

from . import mfa
from .models import CodigoRespaldo, FactorTOTP
from .views import auditar

SESION_CODIGOS = 'vita_mfa_codigos'


def destino_seguro(request, por_defecto=None):
    siguiente = request.POST.get('next') or request.GET.get('next') or ''
    if siguiente and url_has_allowed_host_and_scheme(siguiente, {request.get_host()}, request.is_secure()):
        return siguiente
    return por_defecto or resolve_url(settings.LOGIN_REDIRECT_URL)


def crear_codigos(usuario):
    """Reemplaza los códigos de respaldo y devuelve los nuevos en claro (se muestran una sola vez)."""
    codigos = mfa.nuevos_codigos_respaldo()
    CodigoRespaldo.objects.filter(usuario=usuario).delete()
    CodigoRespaldo.objects.bulk_create([CodigoRespaldo(usuario=usuario, huella=mfa.huella_respaldo(c)) for c in codigos])
    return [mfa.formato_respaldo(c) for c in codigos]


def comprobar(request, factor, codigo):
    """Valida un código TOTP o de respaldo, con bloqueo tras varios intentos fallidos.

    Devuelve (ok, mensaje_error).
    """
    ahora = timezone.now()
    if factor.bloqueado_hasta and factor.bloqueado_hasta > ahora:
        hora = timezone.localtime(factor.bloqueado_hasta).strftime('%H:%M')
        return False, f'Demasiados intentos fallidos. Podrás intentarlo de nuevo a las {hora}.'
    usuario = factor.usuario
    if mfa.parece_respaldo(codigo):
        with transaction.atomic():
            usado = CodigoRespaldo.objects.select_for_update().filter(
                usuario=usuario, huella=mfa.huella_respaldo(codigo), usado_en__isnull=True).first()
            if usado:
                usado.usado_en = ahora
                usado.save(update_fields=['usado_en'])
                restantes = CodigoRespaldo.objects.filter(usuario=usuario, usado_en__isnull=True).count()
                FactorTOTP.objects.filter(pk=factor.pk).update(intentos_fallidos=0, bloqueado_hasta=None, ultimo_uso=ahora)
                auditar(request, usuario, f'Entró con un código de respaldo (quedan {restantes})')
                if restantes <= 2:
                    messages.warning(request, f'Te quedan {restantes} códigos de respaldo. Genera nuevos en '
                                              'Seguridad de la cuenta.')
                return True, ''
    else:
        paso = mfa.verificar_totp(factor.secreto, codigo, factor.ultimo_paso)
        if paso is not None:
            # El filtro por ultimo_paso evita que dos solicitudes simultáneas usen el mismo código.
            if FactorTOTP.objects.filter(pk=factor.pk, ultimo_paso__lt=paso).update(
                    ultimo_paso=paso, ultimo_uso=ahora, intentos_fallidos=0, bloqueado_hasta=None):
                return True, ''
    factor.intentos_fallidos += 1
    if factor.intentos_fallidos >= mfa.MAX_INTENTOS:
        factor.intentos_fallidos = 0
        factor.bloqueado_hasta = ahora + timedelta(minutes=mfa.MINUTOS_BLOQUEO)
        factor.save(update_fields=['intentos_fallidos', 'bloqueado_hasta'])
        auditar(request, usuario, f'Verificación en dos pasos bloqueada {mfa.MINUTOS_BLOQUEO} minutos por intentos fallidos')
        return False, f'Demasiados intentos fallidos. Espera {mfa.MINUTOS_BLOQUEO} minutos antes de intentarlo de nuevo.'
    factor.save(update_fields=['intentos_fallidos'])
    return False, 'El código no es válido o ya se usó. Revisa la hora de tu teléfono e inténtalo de nuevo.'


@never_cache
@login_required
def verificar(request):
    factor = mfa.factor_de(request.user)
    if factor is None:
        return redirect(destino_seguro(request))
    if mfa.sesion_verificada(request):
        return redirect(destino_seguro(request))
    error = ''
    if request.method == 'POST':
        ok, error = comprobar(request, factor, request.POST.get('codigo', ''))
        if ok:
            mfa.marcar_verificada(request)
            return redirect(destino_seguro(request))
        factor.refresh_from_db()
        if factor.bloqueado_hasta and factor.bloqueado_hasta > timezone.now():
            logout(request)
            messages.error(request, error)
            return redirect('login')
    return render(request, 'accesos/mfa/verificar.html', {
        'error': error, 'next': destino_seguro(request, ''), 'usuario': request.user})


@never_cache
@login_required
def configurar(request):
    usuario = request.user
    if mfa.factor_de(usuario):
        messages.info(request, 'La verificación en dos pasos ya está activa.')
        return redirect('cuenta:seguridad')
    cifrado = request.session.get(mfa.SESION_PENDIENTE)
    try:
        secreto = mfa.descifrar(cifrado) if cifrado else None
    except ValueError:
        secreto = None
    if secreto is None:
        secreto = mfa.nuevo_secreto()
        request.session[mfa.SESION_PENDIENTE] = mfa.cifrar(secreto)
    error = ''
    if request.method == 'POST':
        paso = mfa.verificar_totp(secreto, request.POST.get('codigo', ''))
        if paso is None:
            error = 'El código no coincide. Revisa que la hora de tu teléfono esté bien y escribe el código actual.'
        else:
            with transaction.atomic():
                FactorTOTP.objects.create(usuario=usuario, secreto_cifrado=mfa.cifrar(secreto), ultimo_paso=paso,
                                          ultimo_uso=timezone.now())
                codigos = crear_codigos(usuario)
            auditar(request, usuario, 'Activó la verificación en dos pasos')
            mfa.marcar_verificada(request)
            request.session[SESION_CODIGOS] = codigos
            return redirect(f"{resolve_url('cuenta:codigos')}?next={quote(destino_seguro(request))}")
    return render(request, 'accesos/mfa/configurar.html', {
        'secreto': mfa.secreto_legible(secreto), 'uri': mfa.uri_otpauth(secreto, usuario.username),
        'qr': mark_safe(mfa.qr_svg(mfa.uri_otpauth(secreto, usuario.username))),
        'error': error, 'obligatorio': mfa.debe_configurar(usuario), 'next': destino_seguro(request, '')})


@never_cache
@login_required
def codigos(request):
    """Muestra una sola vez los códigos recién generados."""
    lista = request.session.pop(SESION_CODIGOS, None)
    if not lista:
        return redirect('cuenta:seguridad')
    return render(request, 'accesos/mfa/codigos.html', {'codigos': lista, 'next': destino_seguro(request)})


@never_cache
@login_required
def seguridad(request):
    usuario = request.user
    factor = mfa.factor_de(usuario)
    return render(request, 'accesos/mfa/seguridad.html', {
        'factor': factor, 'obligatorio': mfa.debe_configurar(usuario), 'privilegiada': mfa.es_privilegiada(usuario),
        'restantes': CodigoRespaldo.objects.filter(usuario=usuario, usado_en__isnull=True).count() if factor else 0,
        'admin_section': 'cuenta'})


def exigir_codigo(request):
    """Las acciones sensibles piden un código actual aunque la sesión ya esté verificada."""
    factor = mfa.factor_de(request.user)
    if factor is None:
        return None, redirect('cuenta:seguridad')
    ok, error = comprobar(request, factor, request.POST.get('codigo', ''))
    if not ok:
        messages.error(request, error)
        return None, redirect('cuenta:seguridad')
    return factor, None


@login_required
@require_POST
def regenerar(request):
    factor, respuesta = exigir_codigo(request)
    if respuesta:
        return respuesta
    request.session[SESION_CODIGOS] = crear_codigos(request.user)
    auditar(request, request.user, 'Generó nuevos códigos de respaldo')
    return redirect('cuenta:codigos')


@login_required
@require_POST
def desactivar(request):
    if mfa.debe_configurar(request.user):
        messages.error(request, 'Tu rol exige la verificación en dos pasos; no se puede desactivar.')
        return redirect('cuenta:seguridad')
    factor, respuesta = exigir_codigo(request)
    if respuesta:
        return respuesta
    with transaction.atomic():
        factor.delete()
        CodigoRespaldo.objects.filter(usuario=request.user).delete()
    request.session.pop(mfa.SESION_OK, None)
    auditar(request, request.user, 'Desactivó la verificación en dos pasos')
    messages.success(request, 'Verificación en dos pasos desactivada.')
    return redirect('cuenta:seguridad')
