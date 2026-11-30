from django.urls import path

from . import views

app_name = 'incidencias'

urlpatterns = [
    path('', views.lista, name='lista'),
    path('nueva/', views.crear, name='crear'),
    path('<int:pk>/', views.detalle, name='detalle'),
    path('<int:pk>/editar/', views.editar, name='editar'),
    path('<int:pk>/estado/', views.cambiar_estado, name='cambiar_estado'),
    path('<int:pk>/comentar/', views.comentar, name='comentar'),
    path('<int:pk>/fotos/', views.subir_fotos, name='subir_fotos'),
    path('<int:pk>/fotos/<int:foto_id>/', views.foto, name='foto'),
    path('<int:pk>/fotos/<int:foto_id>/eliminar/', views.eliminar_foto, name='eliminar_foto'),
]
