from urllib.parse import quote

from django.shortcuts import redirect
from django.urls import reverse

from . import mfa

PREFIJO = '/cuenta/seguridad/'
LIBRES = ('/salir/', '/login/', '/static/')


class MFAMiddleware:
    """Exige el segundo paso antes de usar la sesión.

    - Si la cuenta tiene la verificación activa y esta sesión aún no la pasó, todo lleva a verificar.
    - Si la cuenta es privilegiada, el MFA es obligatorio y aún no lo activó, todo lleva a activarlo.
    Va antes de los middlewares de portales para que también cubra /admin/ y cualquier otra ruta.
    """

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        usuario = getattr(request, 'user', None)
        if usuario is not None and usuario.is_authenticated and not request.path.startswith(LIBRES):
            destino = self.destino(request)
            if destino and request.path != destino:
                siguiente = request.get_full_path() if request.method == 'GET' else ''
                if siguiente.startswith(PREFIJO):
                    siguiente = ''
                return redirect(f'{destino}?next={quote(siguiente)}' if siguiente else destino)
        return self.get_response(request)

    @staticmethod
    def destino(request):
        usuario = request.user
        if mfa.factor_de(usuario):
            return None if mfa.sesion_verificada(request) else reverse('cuenta:verificar')
        if mfa.debe_configurar(usuario):
            return reverse('cuenta:configurar')
        return None
