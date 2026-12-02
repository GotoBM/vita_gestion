from django.urls import path

from . import views

app_name = 'comunicaciones'

urlpatterns = [
    path('', views.lista, name='lista'),
    path('nuevo/', views.crear, name='crear'),
    path('<int:pk>/', views.detalle, name='detalle'),
    path('<int:pk>/editar/', views.editar, name='editar'),
    path('<int:pk>/enviar/', views.enviar, name='enviar'),
    path('<int:pk>/aprobar/', views.aprobar, name='aprobar'),
    path('<int:pk>/rechazar/', views.rechazar, name='rechazar'),
    path('<int:pk>/cancelar/', views.cancelar, name='cancelar'),
    path('<int:pk>/archivar/', views.archivar, name='archivar'),
    path('<int:pk>/reintentar/', views.reintentar, name='reintentar'),
    path('<int:pk>/adjunto/<int:adjunto_id>/', views.adjunto, name='adjunto'),
    path('<int:pk>/adjunto/<int:adjunto_id>/quitar/', views.quitar_adjunto, name='quitar_adjunto'),
]
