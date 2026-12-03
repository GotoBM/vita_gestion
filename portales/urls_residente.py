from django.contrib.auth import views as auth_views
from django.urls import path, reverse_lazy

from . import residente as views

app_name = 'portal_residente'

urlpatterns = [
    path('', views.inicio, name='inicio'),
    path('comunicados/', views.comunicados, name='comunicados'),
    path('comunicados/<int:pk>/', views.comunicado, name='comunicado'),
    path('comunicados/<int:pk>/adjuntos/<int:adjunto_id>/', views.adjunto, name='adjunto'),
    path('documentos/', views.documentos, name='documentos'),
    path('documentos/<int:pk>/', views.documento, name='documento'),
    path('incidencias/', views.incidencias, name='incidencias'),
    path('incidencias/reportar/', views.reportar, name='reportar'),
    path('incidencias/<int:pk>/', views.incidencia, name='incidencia'),
    path('incidencias/<int:pk>/fotos/<int:foto_id>/', views.foto, name='foto'),
    path('perfil/', views.perfil, name='perfil'),
    path('perfil/clave/', auth_views.PasswordChangeView.as_view(
        template_name='portales/clave.html', success_url=reverse_lazy('portal_residente:clave_lista'),
        extra_context={'portal': 'residente', 'seccion': 'perfil'}), name='clave'),
    path('perfil/clave/lista/', auth_views.PasswordChangeDoneView.as_view(
        template_name='portales/clave_lista.html', extra_context={'portal': 'residente', 'seccion': 'perfil'}),
        name='clave_lista'),
]
