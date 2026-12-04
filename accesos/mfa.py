"""Verificación en dos pasos (MFA) con códigos TOTP (RFC 6238) y códigos de respaldo.

Sin dependencias externas: funciona con Google Authenticator, Microsoft Authenticator,
Authy, 1Password, etc. El secreto se guarda cifrado con una clave derivada de
SECRET_KEY (HMAC-SHA256 en modo contador + etiqueta de integridad); al rotar la clave
se aceptan las de SECRET_KEY_FALLBACKS. Los códigos de respaldo se guardan como HMAC,
nunca en claro.
"""
import base64
import hashlib
import hmac
import os
import secrets
import struct
import time
from urllib.parse import quote

from django.conf import settings

from . import roles

DIGITOS = 6
PERIODO = 30
VENTANA = 1                 # acepta el código anterior y el siguiente (desfase de reloj)
MAX_INTENTOS = 5
MINUTOS_BLOQUEO = 15
N_CODIGOS_RESPALDO = 10
ALFABETO_RESPALDO = 'ABCDEFGHJKLMNPQRSTUVWXYZ23456789'   # sin 0/O ni 1/I
EMISOR = 'Vita Gestión'

SESION_OK = 'vita_mfa_ok'
SESION_PENDIENTE = 'vita_mfa_pendiente'


# --- TOTP ----------------------------------------------------------------------------------

def nuevo_secreto():
    return base64.b32encode(os.urandom(20)).decode().rstrip('=')


def _bytes_secreto(secreto):
    return base64.b32decode(secreto + '=' * (-len(secreto) % 8), casefold=True)


def codigo_en(secreto, paso):
    digest = hmac.new(_bytes_secreto(secreto), struct.pack('>Q', paso), hashlib.sha1).digest()
    desplazamiento = digest[-1] & 0x0F
    numero = struct.unpack('>I', digest[desplazamiento:desplazamiento + 4])[0] & 0x7FFFFFFF
    return str(numero % 10 ** DIGITOS).zfill(DIGITOS)


def paso_actual(ahora=None):
    return int((time.time() if ahora is None else ahora) // PERIODO)


def verificar_totp(secreto, codigo, ultimo_paso=0, ahora=None):
    """Devuelve el paso de tiempo aceptado o None. No acepta pasos ya usados (repetición)."""
    codigo = limpiar(codigo)
    if len(codigo) != DIGITOS or not codigo.isdigit():
        return None
    actual = paso_actual(ahora)
    for paso in range(actual - VENTANA, actual + VENTANA + 1):
        if paso > ultimo_paso and hmac.compare_digest(codigo_en(secreto, paso), codigo):
            return paso
    return None


def uri_otpauth(secreto, cuenta):
    etiqueta = quote(f'{EMISOR}:{cuenta}')
    return (f'otpauth://totp/{etiqueta}?secret={secreto}&issuer={quote(EMISOR)}'
            f'&algorithm=SHA1&digits={DIGITOS}&period={PERIODO}')


def qr_svg(uri):
    """Código QR del enlace otpauth como SVG en línea (se genera en el servidor; el secreto no sale a terceros)."""
    import segno
    return segno.make(uri, error='m').svg_inline(scale=5, border=2, omitsize=True, dark='#2f4436', light='#ffffff',
                                                 title='Código QR para la aplicación de autenticación')


def secreto_legible(secreto):
    return ' '.join(secreto[i:i + 4] for i in range(0, len(secreto), 4))


def limpiar(codigo):
    return ''.join(c for c in (codigo or '') if c.isalnum()).upper()


# --- Cifrado del secreto -------------------------------------------------------------------

def _claves(clave_django):
    base = hashlib.sha256(b'vita-gestion|mfa|' + clave_django.encode()).digest()
    return hmac.new(base, b'cifrado', hashlib.sha256).digest(), hmac.new(base, b'integridad', hashlib.sha256).digest()


def _flujo(clave, nonce, largo):
    salida, contador = b'', 0
    while len(salida) < largo:
        salida += hmac.new(clave, nonce + struct.pack('>I', contador), hashlib.sha256).digest()
        contador += 1
    return salida[:largo]


def cifrar(texto):
    k_cif, k_int = _claves(settings.SECRET_KEY)
    datos = texto.encode()
    nonce = os.urandom(16)
    cifrado = bytes(a ^ b for a, b in zip(datos, _flujo(k_cif, nonce, len(datos))))
    etiqueta = hmac.new(k_int, nonce + cifrado, hashlib.sha256).digest()[:16]
    return 'v1:' + base64.urlsafe_b64encode(nonce + cifrado + etiqueta).decode()


def descifrar(valor):
    if not valor.startswith('v1:'):
        raise ValueError('Formato de secreto desconocido.')
    crudo = base64.urlsafe_b64decode(valor[3:])
    nonce, cifrado, etiqueta = crudo[:16], crudo[16:-16], crudo[-16:]
    for clave in [settings.SECRET_KEY, *getattr(settings, 'SECRET_KEY_FALLBACKS', [])]:
        k_cif, k_int = _claves(clave)
        if hmac.compare_digest(hmac.new(k_int, nonce + cifrado, hashlib.sha256).digest()[:16], etiqueta):
            return bytes(a ^ b for a, b in zip(cifrado, _flujo(k_cif, nonce, len(cifrado)))).decode()
    raise ValueError('No se pudo descifrar el secreto (¿cambió SECRET_KEY?).')


# --- Códigos de respaldo -------------------------------------------------------------------

def nuevos_codigos_respaldo():
    return [''.join(secrets.choice(ALFABETO_RESPALDO) for _ in range(8)) for _ in range(N_CODIGOS_RESPALDO)]


def formato_respaldo(codigo):
    return f'{codigo[:4]}-{codigo[4:]}'


def huella_respaldo(codigo):
    return hmac.new(settings.SECRET_KEY.encode(), b'vita-respaldo|' + limpiar(codigo).encode(),
                    hashlib.sha256).hexdigest()


def parece_respaldo(codigo):
    codigo = limpiar(codigo)
    return len(codigo) == 8 and not codigo.isdigit()


# --- Quién debe usarlo ---------------------------------------------------------------------

ROLES_PRIVILEGIADOS = (roles.ADMIN_GENERAL, roles.ADMIN_COMUNIDAD)


def es_privilegiada(usuario):
    """Cuentas que administran usuarios, comunidades completas o el sitio de Django."""
    if usuario.is_superuser or usuario.is_staff:
        return True
    perfil = getattr(usuario, 'perfil', None)
    if perfil is not None and perfil.rol in ROLES_PRIVILEGIADOS:
        return True
    return usuario.has_perm('accesos.gestionar_usuarios')


def obligatorio():
    return getattr(settings, 'VITA_MFA_OBLIGATORIO', False)


def debe_configurar(usuario):
    return obligatorio() and es_privilegiada(usuario)


def factor_de(usuario):
    from .models import FactorTOTP
    return FactorTOTP.objects.filter(usuario=usuario).first()


def sesion_verificada(request):
    return request.session.get(SESION_OK) == request.user.pk


def marcar_verificada(request):
    request.session.cycle_key()            # nuevo identificador de sesión al elevar el nivel de acceso
    request.session[SESION_OK] = request.user.pk
    request.session.pop(SESION_PENDIENTE, None)
