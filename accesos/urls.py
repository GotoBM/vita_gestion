from django.urls import path

from . import views

app_name = 'accesos'

urlpatterns = [
    path('', views.usuarios, name='usuarios'),
    path('nuevo/', views.crear, name='crear'),
    path('roles/', views.roles_info, name='roles'),
    path('auditoria/', views.auditoria, name='auditoria'),
    path('<int:pk>/', views.editar, name='editar'),
    path('<int:pk>/activo/', views.cambiar_activo, name='cambiar_activo'),
    path('<int:pk>/clave/', views.restablecer_clave, name='restablecer_clave'),
    path('<int:pk>/mfa/', views.restablecer_mfa, name='restablecer_mfa'),
]
