from django.contrib import admin
from django.contrib.auth.views import LogoutView, LoginView
from django.urls import include, path

urlpatterns = [
    path('login/', LoginView.as_view(template_name='admin_vita/login.html'), name='login'),
    path('admin/', admin.site.urls),
    path('gestion/comunidades/', include('comunidades.urls')),
    path('gestion/residentes/', include('residentes.urls')),
    path('gestion/operaciones/', include('operaciones.urls')),
    path('gestion/incidencias/', include('incidencias.urls')),
    path('gestion/mantenciones/', include('mantenciones.urls')),
    path('gestion/proveedores/', include('proveedores.urls')),
    path('gestion/documentos/', include('documentos.urls')),
    path('gestion/comunicaciones/', include('comunicaciones.urls')),
    path('gestion/finanzas/', include('finanzas.urls')),
    path('gestion/informes/', include('informes.urls')),
    path('portal/', include('proveedores.urls_portal')),
    path('mi-comunidad/', include('portales.urls_residente')),
    path('comite/', include('portales.urls_comite')),
    path('gestion/portales/', include('portales.urls')),
    path('gestion/configuracion/usuarios/', include('accesos.urls')),
    path('cuenta/seguridad/', include('accesos.urls_cuenta')),
    path('salir/', LogoutView.as_view(), name='salir'),   # cierre de sesión (POST)
    path('', include('servicios.urls')),
]