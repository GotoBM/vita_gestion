from django.conf import settings
from django.shortcuts import redirect

from .acceso import tipo_portal

ESTATICOS = settings.STATIC_URL if settings.STATIC_URL.startswith('/') else '/' + settings.STATIC_URL
COMUNES = ('/login/', '/salir/', ESTATICOS)
INICIO = {'residente': ('/mi-comunidad/', 'portal_residente:inicio'),
          'comite': ('/comite/', 'portal_comite:inicio')}


class PortalesMiddleware:
    """Encierra a residentes y comité en su portal, y saca de esos portales a quien no corresponde.

    Complementa a `proveedores.middleware.PortalProveedorMiddleware`.
    """

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        ruta = request.path
        tipo = tipo_portal(request.user)
        if tipo:
            prefijo, inicio = INICIO[tipo]
            if not ruta.startswith((prefijo,) + COMUNES):
                return redirect(inicio)
        elif request.user.is_authenticated and ruta.startswith(('/mi-comunidad/', '/comite/')):
            return redirect('servicios:dashboard_vita')
        return self.get_response(request)
