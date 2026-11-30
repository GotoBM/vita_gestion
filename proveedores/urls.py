from django.urls import path

from . import views

app_name = 'proveedores'

urlpatterns = [
    path('', views.lista, name='lista'),
    path('nuevo/', views.crear, name='crear'),
    path('<int:pk>/', views.detalle, name='detalle'),
    path('<int:pk>/editar/', views.editar, name='editar'),
    path('<int:pk>/estado/', views.cambiar_estado, name='cambiar_estado'),
    path('<int:pk>/documentos/', views.subir_documento, name='subir_documento'),
    path('<int:pk>/documentos/<int:doc_id>/', views.documento, name='documento'),
    path('<int:pk>/evaluar/', views.evaluar, name='evaluar'),
    path('<int:pk>/acceso/', views.crear_acceso, name='crear_acceso'),
    path('<int:pk>/acceso/quitar/', views.quitar_acceso, name='quitar_acceso'),
]
