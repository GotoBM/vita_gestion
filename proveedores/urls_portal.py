from django.urls import path

from . import portal

app_name = 'portal'

urlpatterns = [
    path('', portal.inicio, name='inicio'),
    path('tareas/<int:pk>/', portal.tarea, name='tarea'),
    path('tareas/<int:pk>/estado/', portal.tarea_estado, name='tarea_estado'),
    path('tareas/<int:pk>/comentar/', portal.tarea_comentar, name='tarea_comentar'),
    path('mantenciones/<int:pk>/', portal.mantencion, name='mantencion'),
    path('mantenciones/<int:pk>/iniciar/', portal.mantencion_iniciar, name='mantencion_iniciar'),
    path('mantenciones/<int:pk>/ejecucion/', portal.mantencion_ejecucion, name='mantencion_ejecucion'),
    path('mantenciones/<int:pk>/archivos/', portal.mantencion_archivos, name='mantencion_archivos'),
    path('mantenciones/<int:pk>/archivos/<int:archivo_id>/', portal.mantencion_archivo, name='mantencion_archivo'),
]
