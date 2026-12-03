from django.urls import path

from . import gestion

app_name = 'portales'

urlpatterns = [
    path('comite/', gestion.comite, name='comite'),
    path('residentes/<int:pk>/crear-acceso/', gestion.crear_acceso_residente, name='crear_acceso_residente'),
    path('residentes/<int:pk>/quitar-acceso/', gestion.quitar_acceso_residente, name='quitar_acceso_residente'),
]
