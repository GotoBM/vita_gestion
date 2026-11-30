
from django.urls import path
from . import views

app_name = 'residentes'

urlpatterns = [
    path('', views.lista, name='lista'),
    path('nuevo/', views.crear, name='crear'),
    path('<int:pk>/', views.detalle, name='detalle'),
    path('<int:pk>/editar/', views.editar, name='editar'),

    path(
        '<int:pk>/relaciones/nueva/',
        views.agregar_relacion,
        name='agregar_relacion'
    ),
    path(
        '<int:pk>/relaciones/<int:relacion_id>/editar/',
        views.editar_relacion,
        name='editar_relacion'
    ),
    path(
        '<int:pk>/relaciones/<int:relacion_id>/finalizar/',
        views.finalizar_relacion,
        name='finalizar_relacion'
    ),
    path(
        '<int:pk>/relaciones/<int:relacion_id>/eliminar/',
        views.eliminar_relacion,
        name='eliminar_relacion'
    ),
]
