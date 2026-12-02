"""Aislamiento entre comunidades (RNF-15).

Toda vista que lista o abre registros pasa su consulta por `visibles()`, de modo que
nunca se confía en un id de la URL sin validar que pertenezca a una comunidad del
usuario. Reglas:

- Superusuario y Administrador general: todo.
- Administrador de comunidad y Personal administrativo: registros de sus comunidades
  asignadas (si tienen el permiso de ver ese módulo), más lo que tengan asignado.
- Personal operativo: solo lo que tiene asignado como responsable.
- Sin perfil: solo lo asignado como responsable (por seguridad, nada más).
"""
from django.core.exceptions import PermissionDenied
from django.db.models import Q

from comunidades.models import Comunidad
from . import roles


def perfil_de(usuario):
    if not usuario.is_authenticated:
        return None
    try:
        return usuario.perfil
    except Exception:  # RelatedObjectDoesNotExist
        return None


def rol_de(usuario):
    perfil = perfil_de(usuario)
    return perfil.rol if perfil else None


def es_global(usuario):
    if not usuario.is_authenticated or not usuario.is_active:
        return False
    if usuario.is_superuser:
        return True
    perfil = perfil_de(usuario)
    return bool(perfil and perfil.es_global)


def ids_comunidades(usuario):
    perfil = perfil_de(usuario)
    if perfil is None:
        return set()
    if not hasattr(usuario, '_vita_ids_comunidades'):
        usuario._vita_ids_comunidades = set(perfil.comunidades.values_list('pk', flat=True))
    return usuario._vita_ids_comunidades


def comunidades_visibles(usuario):
    if es_global(usuario):
        return Comunidad.objects.all()
    return Comunidad.objects.filter(pk__in=ids_comunidades(usuario))


def visibles(usuario, consulta, ruta_comunidad, campo_responsable=None, permiso_ver=None, extra=None):
    """Filtra `consulta` a lo que `usuario` puede ver.

    ruta_comunidad: cómo llegar a la comunidad desde el modelo ('comunidad', 'plan__comunidad', 'pk'...).
    campo_responsable: campo(s) con el usuario asignado o creador; eso siempre es visible.
    permiso_ver: sin este permiso solo se ve lo asignado.
    extra: condición Q adicional que también se acepta (p. ej. residentes aún sin unidad).
    """
    if es_global(usuario):
        return consulta
    if isinstance(campo_responsable, str):
        campo_responsable = (campo_responsable,)
    condicion = Q(pk__in=[])
    for campo in campo_responsable or ():
        condicion |= Q(**{campo: usuario})
    puede_ver_comunidad = rol_de(usuario) != roles.OPERATIVO and (
        permiso_ver is None or usuario.has_perm(permiso_ver))
    if puede_ver_comunidad:
        condicion |= Q(**{f'{ruta_comunidad}__in': ids_comunidades(usuario)})
        if extra is not None:
            condicion |= extra
    return consulta.filter(condicion)


def exigir_comunidad(usuario, comunidad):
    """Para acciones que crean registros: la comunidad elegida debe ser del usuario."""
    comunidad_id = getattr(comunidad, 'pk', comunidad)
    if not es_global(usuario) and comunidad_id not in ids_comunidades(usuario):
        raise PermissionDenied('No tienes acceso a esta comunidad.')


def limitar_comunidades(form, usuario, campo='comunidad'):
    """Restringe el selector de comunidad de un formulario a las del usuario."""
    if campo in form.fields and not es_global(usuario):
        form.fields[campo].queryset = form.fields[campo].queryset.filter(pk__in=ids_comunidades(usuario))
    return form


# ---------------------------------------------------------------------------
# Consultas ya filtradas por módulo (usar SIEMPRE en vistas, también para abrir por id)
# ---------------------------------------------------------------------------
def comunidades_de(usuario):
    if es_global(usuario) or usuario.has_perm('comunidades.view_comunidad'):
        return comunidades_visibles(usuario)
    return Comunidad.objects.none()


def unidades_de(usuario):
    from comunidades.models import Unidad
    return Unidad.objects.filter(comunidad__in=comunidades_de(usuario))


def residentes_de(usuario):
    from residentes.models import Residente
    # Una persona recién registrada aún no tiene unidad: la ve el personal con permiso
    # para poder asociarla; desde que tiene unidad, solo la ve el equipo de esa comunidad.
    return visibles(usuario, Residente.objects.all(), 'relaciones__unidad__comunidad', None,
                    'residentes.view_residente', extra=Q(relaciones__isnull=True)).distinct()


def tareas_de(usuario):
    from operaciones.models import Tarea
    return visibles(usuario, Tarea.objects.all(), 'comunidad', ('responsable', 'creada_por'),
                    'operaciones.view_tarea')


def incidencias_de(usuario):
    from incidencias.models import Incidencia
    return visibles(usuario, Incidencia.objects.all(), 'comunidad', ('responsable', 'registrada_por'),
                    'incidencias.view_incidencia')


def planes_de(usuario):
    from mantenciones.models import PlanMantencion
    return visibles(usuario, PlanMantencion.objects.all(), 'comunidad', ('responsable',),
                    'mantenciones.view_planmantencion')


def mantenciones_de(usuario):
    from mantenciones.models import Mantencion
    return visibles(usuario, Mantencion.objects.all(), 'plan__comunidad', ('responsable',),
                    'mantenciones.view_mantencion')


def documentos_de(usuario):
    from documentos.models import Documento
    # La biblioteca general (sin comunidad) la ve todo el personal con permiso de documentos.
    return visibles(usuario, Documento.objects.all(), 'comunidad', ('responsable', 'creado_por'),
                    'documentos.view_documento', extra=Q(comunidad__isnull=True))


def comunicados_de(usuario):
    from comunicaciones.models import Comunicado
    # Un comunicado puede ir a varias comunidades: se ve si alguna es del usuario
    # (modificarlo exige tenerlas todas, ver comunicaciones.views.puede_modificar).
    return visibles(usuario, Comunicado.objects.all(), 'comunidades', ('creado_por',),
                    'comunicaciones.view_comunicado').distinct()


def movimientos_de(usuario):
    from finanzas.models import Movimiento
    # Finanzas es solo administrativo: nada "asignado" se ve fuera de las comunidades propias,
    # y las remuneraciones exigen un permiso aparte.
    consulta = visibles(usuario, Movimiento.objects.all(), 'comunidad', None, 'finanzas.view_movimiento')
    if not usuario.has_perm('finanzas.ver_remuneraciones'):
        consulta = consulta.exclude(categoria__restringida=True)
    return consulta


def limitar_unidades(form, usuario, campo='unidad'):
    if campo in form.fields and not es_global(usuario):
        form.fields[campo].queryset = form.fields[campo].queryset.filter(comunidad__pk__in=ids_comunidades(usuario))
    return form
