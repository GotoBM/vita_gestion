from django.urls import path

from . import views

app_name = 'documentos'

urlpatterns = [
    path('', views.lista, name='lista'),
    path('subir/', views.subir, name='subir'),
    path('<int:pk>/', views.detalle, name='detalle'),
    path('<int:pk>/editar/', views.editar, name='editar'),
    path('<int:pk>/version/', views.nueva_version, name='nueva_version'),
    path('<int:pk>/version/<int:version_id>/restaurar/', views.restaurar, name='restaurar'),
    path('<int:pk>/version/<int:version_id>/archivo/', views.archivo, name='archivo'),
    path('<int:pk>/aprobar/', views.aprobar, name='aprobar'),
    path('<int:pk>/rechazar/', views.rechazar, name='rechazar'),
    path('<int:pk>/archivar/', views.archivar, name='archivar'),
]
