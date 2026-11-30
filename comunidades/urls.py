
from django.urls import path

from . import views


app_name = 'comunidades'

urlpatterns = [
    path('', views.lista, name='lista'),
    path('nueva/', views.crear, name='crear'),

    path('<int:pk>/', views.detalle, name='detalle'),
    path('<int:pk>/editar/', views.editar, name='editar'),

    path(
        '<int:pk>/unidades/nueva/',
        views.crear_unidad,
        name='crear_unidad'
    ),

    path(
        '<int:pk>/unidades/<int:unidad_pk>/editar/',
        views.editar_unidad,
        name='editar_unidad'
    ),

    path(
        '<int:pk>/unidades/<int:unidad_pk>/estado/',
        views.cambiar_estado_unidad,
        name='cambiar_estado_unidad'
    ),
]
