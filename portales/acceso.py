"""Quién entra a qué portal y qué ve en él.

- Residente: usuario vinculado a una ficha de residente (`Residente.usuario`). Ve sus comunidades
  según sus relaciones vigentes con unidades activas, y solo sus propias incidencias.
- Comité: usuario con rol `comite` y comunidades asignadas en su perfil. Ve lo que `PermisoComite`
  habilita en cada comunidad, sin datos personales de residentes.
"""
import copy

from django.core.exceptions import PermissionDenied
from django.db.models import Q
from django.utils import timezone

from accesos import roles
from accesos.alcance import perfil_de
from comunicaciones.models import Comunicado
from comunidades.models import Comunidad
from documentos.models import Documento
from residentes.models import RelacionUnidad
from .models import PermisoComite

T = RelacionUnidad.Tipo
P = Comunicado.Publico


def residente_de(usuario):
    if not usuario.is_authenticated or usuario.is_staff or usuario.is_superuser:
        return None
    return getattr(usuario, 'residente', None)


def es_comite(usuario):
    if not usuario.is_authenticated or usuario.is_staff or usuario.is_superuser:
        return False
    perfil = perfil_de(usuario)
    return bool(perfil and perfil.rol == roles.COMITE)


def tipo_portal(usuario):
    if residente_de(usuario) is not None:
        return 'residente'
    if es_comite(usuario):
        return 'comite'
    return None


# ---------------------------------------------------------------------------
# Residentes
# ---------------------------------------------------------------------------
def residente_actual(request):
    residente = residente_de(request.user)
    if residente is None or residente.estado != residente.Estado.ACTIVO:
        raise PermissionDenied('Tu cuenta de residente no está activa. Contacta a la administración.')
    return residente


def relaciones_vigentes(residente):
    hoy = timezone.localdate()
    return RelacionUnidad.objects.filter(
        residente=residente, fecha_inicio__lte=hoy, unidad__activa=True,
    ).filter(Q(fecha_termino__isnull=True) | Q(fecha_termino__gte=hoy)).select_related('unidad__comunidad')


def comunidades_residente(relaciones):
    return Comunidad.objects.filter(pk__in={r.unidad.comunidad_id for r in relaciones}).order_by('nombre')


def llega_a(comunicado, relaciones):
    """Mismo criterio que el envío por correo (comunicaciones.envio.relaciones_destino)."""
    ids = {c.pk for c in comunicado.comunidades.all()}
    propias = [r for r in relaciones if r.unidad.comunidad_id in ids]
    if comunicado.publico == P.PROPIETARIOS:
        return any(r.tipo == T.PROPIETARIO for r in propias)
    if comunicado.publico == P.ARRENDATARIOS:
        return any(r.tipo in (T.ARRENDATARIO, T.AUTORIZADO) for r in propias)
    if comunicado.publico == P.UNIDADES:
        unidades = {u.pk for u in comunicado.unidades.all()}
        return any(r.unidad_id in unidades for r in propias)
    return bool(propias)


def comunicados_publicados():
    hoy = timezone.localdate()
    return Comunicado.objects.filter(estado=Comunicado.Estado.PUBLICADO).filter(
        Q(expira__isnull=True) | Q(expira__gte=hoy)).prefetch_related('comunidades', 'unidades', 'adjuntos')


def comunicados_residente(relaciones):
    comunidades = {r.unidad.comunidad_id for r in relaciones}
    candidatos = comunicados_publicados().filter(canal_portal=True, comunidades__in=comunidades).distinct().order_by(
        '-publicado_en')[:200]
    return [c for c in candidatos if llega_a(c, relaciones)]


def documentos_residente(relaciones):
    comunidades = {r.unidad.comunidad_id for r in relaciones}
    return Documento.objects.filter(
        estado=Documento.Estado.VIGENTE, visibilidad=Documento.Visibilidad.RESIDENTES,
    ).filter(Q(comunidad__in=comunidades) | Q(comunidad__isnull=True)).select_related('comunidad')


# ---------------------------------------------------------------------------
# Comité
# ---------------------------------------------------------------------------
def permisos_de(comunidad):
    try:
        return comunidad.permiso_comite
    except PermisoComite.DoesNotExist:
        return PermisoComite(comunidad=comunidad)  # valores por defecto, sin guardar


def comunidades_comite(request):
    if not es_comite(request.user):
        raise PermissionDenied
    return list(request.user.perfil.comunidades.order_by('nombre'))


def comunidad_comite(request, seccion=None):
    """Comunidad elegida (?comunidad=) entre las del comité, y sus permisos. 404 si no es suya."""
    comunidades = comunidades_comite(request)
    if not comunidades:
        raise PermissionDenied('No tienes comunidades asignadas.')
    elegida = request.GET.get('comunidad') or request.POST.get('comunidad')
    comunidad = next((c for c in comunidades if str(c.pk) == elegida), comunidades[0])
    permisos = permisos_de(comunidad)
    if seccion and not getattr(permisos, seccion):
        raise PermissionDenied('La administración no habilitó esta sección para tu comunidad.')
    return comunidades, comunidad, permisos


PERMISOS_POR_SECCION = {
    'incidencias': 'incidencias.view_incidencia',
    'mantenciones': 'mantenciones.view_mantencion',
    'comunicados': 'comunicaciones.view_comunicado',
    'documentos': 'documentos.view_documento',
    'finanzas': 'finanzas.view_movimiento',
}


def vista_comite(usuario, comunidad, permisos):
    """Copia del usuario para reutilizar los informes: limitada a una comunidad y a las secciones habilitadas.

    No se guarda ni se usa fuera de la consulta; el usuario real no recibe permisos de gestión.
    """
    vista = copy.copy(usuario)
    permitidos = {PERMISOS_POR_SECCION[s] for s in permisos.habilitadas() if s in PERMISOS_POR_SECCION}
    vista.has_perm = lambda permiso, obj=None: permiso in permitidos
    vista._vita_ids_comunidades = {comunidad.pk}
    vista.es_comite = True
    return vista


def limpiar_para_comite(resultado, con_costos=False):
    """Quita columnas con personas (responsables) y, sin finanzas habilitadas, los costos."""
    quitar = {'Responsable'} | (set() if con_costos else {'Costo'})
    indices = [i for i, (titulo, _) in enumerate(resultado.columnas) if titulo not in quitar]
    resultado.columnas = [resultado.columnas[i] for i in indices]
    resultado.filas = [[fila[i] for i in indices] for fila in resultado.filas]
    if not con_costos:
        resultado.indicadores = [k for k in resultado.indicadores if k['tipo'] != 'clp']
    resultado.enlaces = ['' for _ in resultado.filas]
    return resultado
