from django.urls import path

from . import views

app_name = 'finanzas'

urlpatterns = [
    path('', views.resumen, name='resumen'),
    path('movimientos/', views.movimientos, name='movimientos'),
    path('movimientos/nuevo/', views.crear, name='crear'),
    path('movimientos/exportar/', views.exportar, name='exportar'),
    path('movimientos/<int:pk>/', views.detalle, name='detalle'),
    path('movimientos/<int:pk>/editar/', views.editar, name='editar'),
    path('movimientos/<int:pk>/pagar/', views.pagar, name='pagar'),
    path('movimientos/<int:pk>/revertir-pago/', views.revertir_pago, name='revertir_pago'),
    path('movimientos/<int:pk>/anular/', views.anular, name='anular'),
    path('pendientes/', views.pendientes, name='pendientes'),
    path('gastos-comunes/', views.gastos, name='gastos'),
    path('presupuesto/', views.presupuesto, name='presupuesto'),
    path('importar/', views.importar, name='importar'),
    path('importar/plantilla.csv', views.plantilla, name='plantilla'),
    path('bitacora/', views.bitacora, name='bitacora'),
]
