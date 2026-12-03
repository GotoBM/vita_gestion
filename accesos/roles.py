"""Roles internos de Vita Gestión y los permisos que entrega cada uno.

Cada rol se materializa como un Grupo de Django ("Rol: ...") cuyos permisos se
sincronizan automáticamente después de cada `migrate` (ver `apps.py`) o con
`python manage.py sincronizar_roles`. Editar este archivo es la forma de
cambiar qué puede hacer cada rol.

El *alcance* (qué comunidades ve cada persona) no depende del grupo sino del
perfil: ver `accesos/alcance.py`.
"""

APPS_GESTION = ['comunidades', 'residentes', 'operaciones', 'incidencias', 'mantenciones', 'proveedores', 'documentos', 'comunicaciones', 'finanzas', 'informes']

ADMIN_GENERAL = 'admin_general'
ADMIN_COMUNIDAD = 'admin_comunidad'
ADMINISTRATIVO = 'administrativo'
OPERATIVO = 'operativo'
COMITE = 'comite'

ROLES = {
    ADMIN_GENERAL: {
        'nombre': 'Administrador general',
        'descripcion': 'Configuración y control global: todas las comunidades, usuarios y catálogos.',
        'global': True,
        # Todos los permisos de los módulos de gestión y del catálogo, más gestionar usuarios.
        'apps_completas': APPS_GESTION + ['servicios'],
        'permisos': ['accesos.gestionar_usuarios', 'accesos.view_registroauditoria'],
    },
    ADMIN_COMUNIDAD: {
        'nombre': 'Administrador de comunidad',
        'descripcion': 'Gestiona por completo sus comunidades asignadas: residentes, tareas, incidencias, mantenciones, documentos, comunicados, finanzas (sin remuneraciones) e informes; confirma, valida y aprueba.',
        'global': False,
        'apps_completas': ['residentes', 'operaciones', 'incidencias', 'mantenciones', 'documentos', 'comunicaciones'],
        'permisos': [
            # Finanzas de sus comunidades, salvo remuneraciones (permiso específico).
            'finanzas.view_movimiento', 'finanzas.add_movimiento', 'finanzas.change_movimiento',
            'finanzas.importar_movimiento', 'finanzas.exportar_movimiento',
            'finanzas.view_presupuestolinea', 'finanzas.add_presupuestolinea', 'finanzas.change_presupuestolinea',
            'finanzas.view_categoriafinanciera', 'finanzas.view_importacion', 'finanzas.view_registrofinanzas',
            # Informes de sus comunidades, incluido programar envíos mensuales.
            'informes.generar_informe', 'informes.view_registroinforme', 'informes.view_informeprogramado',
            'informes.add_informeprogramado', 'informes.change_informeprogramado',
            'comunidades.view_comunidad', 'comunidades.change_comunidad',
            'comunidades.view_unidad', 'comunidades.add_unidad', 'comunidades.change_unidad',
            'proveedores.view_proveedor', 'proveedores.view_documentoproveedor',
            'proveedores.view_evaluacionproveedor', 'proveedores.add_evaluacionproveedor',
        ],
    },
    ADMINISTRATIVO: {
        'nombre': 'Personal administrativo',
        'descripcion': 'Registra y actualiza información de sus comunidades y redacta comunicados, registra movimientos financieros y genera informes. No confirma mantenciones, no valida cierres ni aprueba documentos o comunicados importantes.',
        'global': False,
        'apps_completas': [],
        'permisos': [
            'comunidades.view_comunidad', 'comunidades.view_unidad',
            'residentes.view_residente', 'residentes.add_residente', 'residentes.change_residente',
            'residentes.view_relacionunidad', 'residentes.add_relacionunidad', 'residentes.change_relacionunidad',
            'operaciones.view_tarea', 'operaciones.add_tarea', 'operaciones.change_tarea',
            'incidencias.view_incidencia', 'incidencias.add_incidencia', 'incidencias.change_incidencia',
            'mantenciones.view_planmantencion', 'mantenciones.add_planmantencion', 'mantenciones.change_planmantencion',
            'mantenciones.view_mantencion', 'mantenciones.change_mantencion',
            'proveedores.view_proveedor', 'proveedores.view_documentoproveedor', 'proveedores.view_evaluacionproveedor',
            'documentos.view_documento', 'documentos.add_documento', 'documentos.change_documento',
            'comunicaciones.view_comunicado', 'comunicaciones.add_comunicado', 'comunicaciones.change_comunicado',
            'finanzas.view_movimiento', 'finanzas.add_movimiento', 'finanzas.change_movimiento',
            'finanzas.view_presupuestolinea', 'finanzas.view_categoriafinanciera',
            'informes.generar_informe',
        ],
    },
    OPERATIVO: {
        'nombre': 'Personal operativo',
        'descripcion': 'Ve y actualiza solo las tareas, incidencias y mantenciones que tiene asignadas. Puede reportar incidencias.',
        'global': False,
        'apps_completas': [],
        'permisos': ['comunidades.view_comunidad', 'incidencias.add_incidencia'],
    },
    COMITE: {
        'nombre': 'Comité de administración',
        'descripcion': 'Integrante del comité de una comunidad. Entra solo a su portal, donde ve lo que la administración habilitó para esa comunidad: comunicados, documentos aprobados, estado de incidencias y mantenciones e informes.',
        'global': False,
        # Sin permisos de gestión: lo que ve en su portal lo define PermisoComite por comunidad.
        'apps_completas': [],
        'permisos': [],
    },
}

CHOICES = [(clave, datos['nombre']) for clave, datos in ROLES.items()]


def nombre_grupo(rol):
    return f"Rol: {ROLES[rol]['nombre']}"


def sincronizar_grupos(**kwargs):
    """Crea/actualiza un grupo por rol con exactamente los permisos definidos arriba."""
    from django.contrib.auth.models import Group, Permission

    for rol, datos in ROLES.items():
        grupo, _ = Group.objects.get_or_create(name=nombre_grupo(rol))
        permisos = set(Permission.objects.filter(content_type__app_label__in=datos['apps_completas']))
        for codigo in datos['permisos']:
            app, codename = codigo.split('.')
            permisos.update(Permission.objects.filter(content_type__app_label=app, codename=codename))
        grupo.permissions.set(permisos)
