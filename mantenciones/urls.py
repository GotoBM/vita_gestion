from django.urls import path

from . import views

app_name = 'mantenciones'

urlpatterns = [
    path('', views.lista, name='lista'),
    path('generar/', views.generar, name='generar'),
    path('planes/nuevo/', views.plan_crear, name='plan_crear'),
    path('planes/<int:pk>/', views.plan_detalle, name='plan'),
    path('planes/<int:pk>/editar/', views.plan_editar, name='plan_editar'),
    path('planes/<int:pk>/generar/', views.plan_generar, name='plan_generar'),
    path('<int:pk>/', views.detalle, name='detalle'),
    path('<int:pk>/confirmar/', views.confirmar, name='confirmar'),
    path('<int:pk>/ajustar/', views.ajustar, name='ajustar'),
    path('<int:pk>/iniciar/', views.iniciar, name='iniciar'),
    path('<int:pk>/ejecucion/', views.registrar_ejecucion, name='registrar_ejecucion'),
    path('<int:pk>/validar/', views.validar, name='validar'),
    path('<int:pk>/cancelar/', views.cancelar, name='cancelar'),
    path('<int:pk>/archivos/', views.subir_archivos, name='subir_archivos'),
    path('<int:pk>/archivos/<int:archivo_id>/', views.archivo, name='archivo'),
]
