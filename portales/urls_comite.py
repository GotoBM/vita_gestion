from django.contrib.auth import views as auth_views
from django.urls import path, reverse_lazy

from . import comite as views

app_name = 'portal_comite'

urlpatterns = [
    path('', views.inicio, name='inicio'),
    path('comunicados/', views.comunicados, name='comunicados'),
    path('comunicados/<int:pk>/', views.comunicado, name='comunicado'),
    path('comunicados/<int:pk>/adjuntos/<int:adjunto_id>/', views.adjunto, name='adjunto'),
    path('documentos/', views.documentos, name='documentos'),
    path('documentos/<int:pk>/', views.documento, name='documento'),
    path('incidencias/', views.incidencias, name='incidencias'),
    path('mantenciones/', views.mantenciones, name='mantenciones'),
    path('informe/', views.informe, name='informe'),
    path('clave/', auth_views.PasswordChangeView.as_view(
        template_name='portales/clave.html', success_url=reverse_lazy('portal_comite:clave_lista'),
        extra_context={'portal': 'comite', 'seccion': 'clave'}), name='clave'),
    path('clave/lista/', auth_views.PasswordChangeDoneView.as_view(
        template_name='portales/clave_lista.html', extra_context={'portal': 'comite', 'seccion': 'clave'}),
        name='clave_lista'),
]
