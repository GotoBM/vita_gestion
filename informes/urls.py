from django.urls import path

from . import views

app_name = 'informes'

urlpatterns = [
    path('', views.indice, name='indice'),
    path('mensual/', views.mensual, name='mensual'),
    path('programados/', views.programados, name='programados'),
    path('programados/nuevo/', views.programar, name='programar'),
    path('programados/<int:pk>/editar/', views.editar_programado, name='editar_programado'),
    path('programados/<int:pk>/enviar/', views.enviar_ahora, name='enviar_ahora'),
    path('historial/', views.historial, name='historial'),
    path('<slug:slug>/', views.reporte, name='reporte'),
    path('<slug:slug>/exportar.<str:formato>', views.exportar, name='exportar'),
]
