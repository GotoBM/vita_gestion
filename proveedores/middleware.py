from django.conf import settings
from django.shortcuts import redirect

# Rutas a las que puede entrar un usuario de proveedor. Todo lo demás (panel, admin,
# residentes, finanzas, otras comunidades) queda bloqueado.
RUTAS_PERMITIDAS_PROVEEDOR = ('/portal/', '/login/', '/salir/', settings.STATIC_URL if settings.STATIC_URL.startswith('/') else '/' + settings.STATIC_URL)


def es_usuario_proveedor(usuario):
    if not usuario.is_authenticated or usuario.is_staff or usuario.is_superuser:
        return False
    return hasattr(usuario, 'proveedor')


class PortalProveedorMiddleware:
    """Encierra a los usuarios de proveedores en su portal y saca del portal a quien no lo es."""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        ruta = request.path
        if es_usuario_proveedor(request.user):
            if not ruta.startswith(RUTAS_PERMITIDAS_PROVEEDOR):
                return redirect('portal:inicio')
        elif ruta.startswith('/portal/') and request.user.is_authenticated:
            return redirect('servicios:dashboard_vita')
        return self.get_response(request)
