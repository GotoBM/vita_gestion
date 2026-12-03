from django.urls import path

from . import views_mfa

app_name = 'cuenta'

urlpatterns = [
    path('', views_mfa.seguridad, name='seguridad'),
    path('verificar/', views_mfa.verificar, name='verificar'),
    path('configurar/', views_mfa.configurar, name='configurar'),
    path('codigos/', views_mfa.codigos, name='codigos'),
    path('codigos/regenerar/', views_mfa.regenerar, name='regenerar'),
    path('desactivar/', views_mfa.desactivar, name='desactivar'),
]
