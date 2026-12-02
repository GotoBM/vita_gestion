import unicodedata
from datetime import timedelta

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.contrib.auth.mixins import PermissionRequiredMixin
from django.db.models import Count, ProtectedError
from django.shortcuts import redirect, render
from django.urls import reverse, reverse_lazy
from django.utils import timezone
from django.views.generic import (
    CreateView, DeleteView, ListView, TemplateView, UpdateView,
)

from .forms import CategoriaForm, ServicioForm
from .models import Categoria, Servicio
from comunidades.models import Comunidad
from incidencias.models import HistorialIncidencia, Incidencia
from mantenciones.models import HistorialMantencion, Mantencion
from operaciones.models import HistorialTarea, Tarea


# ---------------------------------------------------------------------------
# Apoyo: búsqueda sin distinguir mayúsculas ni tildes
# ---------------------------------------------------------------------------
def normalizar(texto):
    """Minúsculas y sin tildes: 'Gestión' -> 'gestion'."""
    descompuesto = unicodedata.normalize('NFD', texto or '')
    sin_tildes = ''.join(c for c in descompuesto if unicodedata.category(c) != 'Mn')
    return sin_tildes.casefold()


def buscar(queryset, texto, campos):
    """Filtra el queryset buscando `texto` en los `campos` indicados.

    SQLite no compara sin tildes, así que la comparación se hace en Python,
    pero solo se leen el id y los campos de texto (una consulta liviana,
    sin construir objetos completos ni consultas adicionales).
    """
    consulta = normalizar(texto.strip())
    if not consulta:
        return queryset
    ids = [
        pk
        for pk, *textos in queryset.values_list('pk', *campos)
        if any(consulta in normalizar(t) for t in textos)
    ]
    return queryset.filter(pk__in=ids)


CAMPOS_SERVICIO = ('nombre', 'descripcion', 'categoria__nombre')
CAMPOS_CATEGORIA = ('nombre', 'descripcion')


def entero_o_none(valor):
    """Convierte un parámetro GET a entero positivo, o None si no es válido."""
    try:
        numero = int(valor)
    except (TypeError, ValueError):
        return None
    return numero if 0 < numero < 10**9 else None


# ---------------------------------------------------------------------------
# Vistas públicas (sin login)
# ---------------------------------------------------------------------------
class InicioView(TemplateView):
    template_name = 'servicios/inicio.html'

    def get_context_data(self, **kwargs):
        contexto = super().get_context_data(**kwargs)
        contexto['destacados'] = Servicio.objects.filter(
            activo=True, destacado=True, categoria__activa=True
        ).select_related('categoria')
        return contexto


class CatalogoView(TemplateView):
    template_name = 'servicios/catalogo.html'

    def get_context_data(self, **kwargs):
        contexto = super().get_context_data(**kwargs)
        q = self.request.GET.get('q', '').strip()
        categoria_sel = entero_o_none(self.request.GET.get('categoria'))

        servicios = Servicio.objects.filter(
            activo=True, categoria__activa=True
        ).select_related('categoria')
        if categoria_sel:
            servicios = servicios.filter(categoria_id=categoria_sel)
        servicios = list(buscar(servicios, q, CAMPOS_SERVICIO))

        categorias = list(Categoria.objects.filter(activa=True))
        grupos = []
        for categoria in categorias:
            items = [s for s in servicios if s.categoria_id == categoria.pk]
            if items:
                grupos.append({'categoria': categoria, 'servicios': items})

        contexto.update({
            'grupos': grupos,
            'categorias': categorias,
            'q': q,
            'categoria_sel': categoria_sel,
            'total': len(servicios),
        })
        return contexto


# ---------------------------------------------------------------------------
# Mixins del panel de gestión
# ---------------------------------------------------------------------------
class PanelMixin(PermissionRequiredMixin):
    """Sin sesión -> redirige a LOGIN_URL (?next=). Con sesión sin permiso -> 403."""

    seccion = ''

    def get_context_data(self, **kwargs):
        contexto = super().get_context_data(**kwargs)
        contexto['seccion'] = self.seccion
        return contexto


class FormularioMensajesMixin:
    """Mensajes de éxito (al guardar) y de error (formulario inválido)."""

    mensaje_exito = ''

    def form_valid(self, form):
        respuesta = super().form_valid(form)
        messages.success(self.request, self.mensaje_exito.format(nombre=self.object.nombre))
        return respuesta

    def form_invalid(self, form):
        messages.error(self.request, 'No se pudo guardar: revise los campos marcados.')
        return super().form_invalid(form)


class EliminarMixin:
    """Elimina por POST y convierte ProtectedError en un mensaje claro."""

    mensaje_exito = ''

    def mensaje_protegido(self):
        return 'No se puede eliminar: tiene registros asociados.'

    def form_valid(self, form):
        nombre = self.object.nombre
        try:
            respuesta = super().form_valid(form)
        except ProtectedError:
            messages.error(self.request, self.mensaje_protegido())
            return redirect(self.get_success_url())
        messages.success(self.request, self.mensaje_exito.format(nombre=nombre))
        return respuesta


# ---------------------------------------------------------------------------
# CRUD de Servicios
# ---------------------------------------------------------------------------
class ServicioListaView(PanelMixin, ListView):
    permission_required = 'servicios.view_servicio'
    template_name = 'servicios/panel_servicios.html'
    context_object_name = 'servicios'
    seccion = 'servicios'

    def get_queryset(self):
        queryset = Servicio.objects.select_related('categoria')
        return buscar(queryset, self.request.GET.get('q', ''), CAMPOS_SERVICIO)

    def get_context_data(self, **kwargs):
        contexto = super().get_context_data(**kwargs)
        contexto['q'] = self.request.GET.get('q', '').strip()
        return contexto


class ServicioCrearView(PanelMixin, FormularioMensajesMixin, CreateView):
    permission_required = 'servicios.add_servicio'
    model = Servicio
    form_class = ServicioForm
    template_name = 'servicios/servicio_form.html'
    success_url = reverse_lazy('servicios:panel_servicios')
    mensaje_exito = 'Servicio «{nombre}» creado correctamente.'
    seccion = 'servicios'


class ServicioEditarView(PanelMixin, FormularioMensajesMixin, UpdateView):
    permission_required = 'servicios.change_servicio'
    model = Servicio
    form_class = ServicioForm
    template_name = 'servicios/servicio_form.html'
    success_url = reverse_lazy('servicios:panel_servicios')
    mensaje_exito = 'Servicio «{nombre}» actualizado correctamente.'
    seccion = 'servicios'


class ServicioEliminarView(PanelMixin, EliminarMixin, DeleteView):
    permission_required = 'servicios.delete_servicio'
    model = Servicio
    template_name = 'servicios/confirmar_eliminar.html'
    success_url = reverse_lazy('servicios:panel_servicios')
    mensaje_exito = 'Servicio «{nombre}» eliminado correctamente.'
    seccion = 'servicios'


# ---------------------------------------------------------------------------
# CRUD de Categorías
# ---------------------------------------------------------------------------
class CategoriaListaView(PanelMixin, ListView):
    permission_required = 'servicios.view_categoria'
    template_name = 'servicios/panel_categorias.html'
    context_object_name = 'categorias'
    seccion = 'categorias'

    def get_queryset(self):
        queryset = Categoria.objects.annotate(num_servicios=Count('servicios'))
        return buscar(queryset, self.request.GET.get('q', ''), CAMPOS_CATEGORIA)

    def get_context_data(self, **kwargs):
        contexto = super().get_context_data(**kwargs)
        contexto['q'] = self.request.GET.get('q', '').strip()
        return contexto


class CategoriaCrearView(PanelMixin, FormularioMensajesMixin, CreateView):
    permission_required = 'servicios.add_categoria'
    model = Categoria
    form_class = CategoriaForm
    template_name = 'servicios/categoria_form.html'
    success_url = reverse_lazy('servicios:panel_categorias')
    mensaje_exito = 'Categoría «{nombre}» creada correctamente.'
    seccion = 'categorias'


class CategoriaEditarView(PanelMixin, FormularioMensajesMixin, UpdateView):
    permission_required = 'servicios.change_categoria'
    model = Categoria
    form_class = CategoriaForm
    template_name = 'servicios/categoria_form.html'
    success_url = reverse_lazy('servicios:panel_categorias')
    mensaje_exito = 'Categoría «{nombre}» actualizada correctamente.'
    seccion = 'categorias'


class CategoriaEliminarView(PanelMixin, EliminarMixin, DeleteView):
    permission_required = 'servicios.delete_categoria'
    model = Categoria
    template_name = 'servicios/confirmar_eliminar.html'
    success_url = reverse_lazy('servicios:panel_categorias')
    mensaje_exito = 'Categoría «{nombre}» eliminada correctamente.'
    seccion = 'categorias'

    def mensaje_protegido(self):
        cantidad = self.object.servicios.count()
        return (
            f'No se puede eliminar la categoría «{self.object.nombre}»: tiene '
            f'{cantidad} servicio(s) asociado(s). Elimine o reasigne esos servicios primero.'
        )

# ---------------------------------------------------------------------------
# Nuevo entorno administrativo Vita Gestión (primera iteración)
# ---------------------------------------------------------------------------
ADMIN_MODULES = {
    'comunidades': ('Comunidades', 'Administra las comunidades, sus unidades y datos generales.'),
    'residentes': ('Residentes', 'Gestiona residentes, ocupación de unidades y contactos autorizados.'),
    'operaciones': ('Operaciones', 'Organiza tareas, responsables, prioridades y seguimiento.'),
    'incidencias': ('Incidencias', 'Registra reportes, evidencias, responsables y estados.'),
    'mantenciones': ('Mantenciones', 'Planifica mantenciones preventivas y correctivas.'),
    'proveedores': ('Proveedores', 'Administra proveedores y trabajos asignados.'),
    'finanzas': ('Finanzas', 'Centraliza la consulta y gestión financiera autorizada.'),
    'documentos': ('Documentos', 'Organiza archivos, versiones y vencimientos.'),
    'comunicaciones': ('Comunicaciones', 'Prepara y distribuye avisos a comunidades.'),
    'informes': ('Informes', 'Consulta y genera reportes de gestión.'),
    'configuracion': ('Configuración', 'Administra usuarios, permisos y parámetros del sistema.'),
}


@login_required
def dashboard_vita(request):
    """Panel principal con indicadores conectados a la base de datos."""

    from accesos.alcance import (
        comunicados_de, comunidades_de, documentos_de, incidencias_de, mantenciones_de, residentes_de, tareas_de,
        unidades_de,
    )
    from comunicaciones.envio import publicar_programados
    from comunicaciones.models import Comunicado, HistorialComunicado
    from documentos.models import Documento
    u = request.user
    publicar_programados()

    comunidades_activas = comunidades_de(u).filter(
        estado='activa'
    ).count()

    unidades_activas = unidades_de(u).filter(
        activa=True,
        comunidad__estado='activa'
    ).count()

    residentes_activos = residentes_de(u).filter(
        estado='activo'
    ).count()

    hoy = timezone.localdate()
    tareas_abiertas = tareas_de(u).filter(estado__in=Tarea.ESTADOS_ABIERTOS).select_related('comunidad')
    atrasadas = tareas_abiertas.filter(fecha_limite__lt=hoy).count()

    incidencias_abiertas = incidencias_de(u).filter(estado__in=Incidencia.ESTADOS_ABIERTOS)
    urgentes = incidencias_abiertas.filter(prioridad='urgente').count()

    proximas_mant = mantenciones_de(u).filter(
        estado__in=[Mantencion.Estado.POR_CONFIRMAR, Mantencion.Estado.PROGRAMADA],
        fecha_programada__gte=hoy, fecha_programada__lte=hoy + timedelta(days=30),
    ).select_related('plan__comunidad')
    por_confirmar = sum(1 for m in proximas_mant if m.estado == Mantencion.Estado.POR_CONFIRMAR)

    # Actividad reciente: últimos movimientos de tareas, incidencias y mantenciones, mezclados por fecha.
    actividad = [
        {
            'title': f'{h.tarea.codigo} · {h.accion}', 'creado': h.creado,
            'community': h.tarea.comunidad.nombre, 'icon': 'bi-list-check', 'tone': 'sage',
            'url': reverse('operaciones:detalle', args=[h.tarea_id]),
        }
        for h in HistorialTarea.objects.filter(tarea__in=tareas_de(u)).select_related('tarea__comunidad')[:6]
    ] + [
        {
            'title': f'{h.incidencia.codigo} · {h.accion}', 'creado': h.creado,
            'community': h.incidencia.comunidad.nombre, 'icon': 'bi-exclamation-diamond', 'tone': 'terracotta',
            'url': reverse('incidencias:detalle', args=[h.incidencia_id]),
        }
        for h in HistorialIncidencia.objects.filter(incidencia__in=incidencias_de(u)).select_related('incidencia__comunidad')[:6]
    ] + [
        {
            'title': f'{h.mantencion.codigo} · {h.accion}', 'creado': h.creado,
            'community': h.mantencion.plan.comunidad.nombre, 'icon': 'bi-calendar2-check', 'tone': 'olive',
            'url': reverse('mantenciones:detalle', args=[h.mantencion_id]),
        }
        for h in HistorialMantencion.objects.filter(mantencion__in=mantenciones_de(u)).select_related('mantencion__plan__comunidad')[:6]
    ]
    if u.has_perm('comunicaciones.view_comunicado'):
        actividad += [
            {
                'title': f'{h.comunicado.codigo} · {h.accion}', 'creado': h.creado,
                'community': ', '.join(c.nombre for c in h.comunicado.comunidades.all()),
                'icon': 'bi-megaphone', 'tone': 'neutral',
                'url': reverse('comunicaciones:detalle', args=[h.comunicado_id]),
            }
            for h in HistorialComunicado.objects.filter(comunicado__in=comunicados_de(u)).select_related(
                'comunicado').prefetch_related('comunicado__comunidades')[:6]
        ]
    actividad.sort(key=lambda a: a['creado'], reverse=True)
    for a in actividad:
        a['community'] = f"{a['community']} · {timezone.localtime(a['creado']):%d-%m-%Y %H:%M}"

    # Agenda: tareas por vencer y mantenciones de los próximos días, por fecha.
    agenda = [
        {
            'fecha': t.fecha_limite, 'title': f'{t.codigo} · {t.titulo}',
            'community': f'{t.comunidad.nombre} · vence {t.fecha_limite:%d-%m-%Y}',
            'url': reverse('operaciones:detalle', args=[t.pk]),
        }
        for t in tareas_abiertas.filter(fecha_limite__gte=hoy).order_by('fecha_limite')[:6]
    ] + [
        {
            'fecha': m.fecha_programada, 'title': f'{m.codigo} · {m.plan.nombre}',
            'community': f'{m.plan.comunidad.nombre} · {m.fecha_programada:%d-%m-%Y}'
                         + (' · por confirmar' if m.estado == Mantencion.Estado.POR_CONFIRMAR else ''),
            'url': reverse('mantenciones:detalle', args=[m.pk]),
        }
        for m in proximas_mant.order_by('fecha_programada')[:6]
    ]
    # Documentos vencidos o dentro de su plazo de aviso (alertas de vigencia).
    if u.has_perm('documentos.view_documento'):
        docs = documentos_de(u).exclude(estado=Documento.Estado.ARCHIVADO).filter(
            vence__isnull=False, vence__lte=hoy + timedelta(days=365)).select_related('comunidad').order_by('vence')
        agenda += [
            {
                'fecha': d.vence, 'title': f'{d.codigo} · {d.nombre}',
                'community': f"{d.comunidad.nombre if d.comunidad else 'Biblioteca general'} · "
                             + ('venció' if d.estado_vencimiento == 'vencido' else 'vence') + f' {d.vence:%d-%m-%Y}',
                'url': reverse('documentos:detalle', args=[d.pk]),
            }
            for d in docs if d.estado_vencimiento
        ][:6]
    # Comunicados programados o esperando aprobación con fecha.
    if u.has_perm('comunicaciones.view_comunicado'):
        programados = comunicados_de(u).filter(
            estado__in=[Comunicado.Estado.PROGRAMADO, Comunicado.Estado.PENDIENTE], publicar_en__isnull=False,
        ).prefetch_related('comunidades').order_by('publicar_en')[:6]
        agenda += [
            {
                'fecha': timezone.localtime(c.publicar_en).date(), 'title': f'{c.codigo} · {c.titulo}',
                'community': ', '.join(x.nombre for x in c.comunidades.all())
                             + f' · se publica {timezone.localtime(c.publicar_en):%d-%m-%Y %H:%M}'
                             + (' · por aprobar' if c.estado == Comunicado.Estado.PENDIENTE else ''),
                'url': reverse('comunicaciones:detalle', args=[c.pk]),
            }
            for c in programados
        ]
    agenda.sort(key=lambda a: a['fecha'])

    # Finanzas: solo un indicador de cantidad, sin montos ni detalle (decisión del proyecto).
    finanzas_vencidos = 0
    if u.has_perm('finanzas.view_movimiento'):
        from accesos.alcance import movimientos_de
        finanzas_vencidos = movimientos_de(u).filter(estado='pendiente', vence__lt=hoy).count()

    context = {
        'admin_section': 'inicio',

        'stats': [
            {
                'label': 'Comunidades',
                'value': comunidades_activas,
                'icon': 'bi-buildings',
                'tone': 'sage',
                'detail': 'Comunidades activas registradas',
            },
            {
                'label': 'Unidades',
                'value': unidades_activas,
                'icon': 'bi-houses',
                'tone': 'olive',
                'detail': 'Unidades activas en las comunidades',
            },
            {
                'label': 'Residentes',
                'value': residentes_activos,
                'icon': 'bi-people',
                'tone': 'terracotta',
                'detail': 'Residentes registrados como activos',
            },
            {
                'label': 'Tareas abiertas',
                'value': tareas_abiertas.count(),
                'icon': 'bi-list-check',
                'tone': 'neutral',
                'detail': f'{atrasadas} atrasada{"s" if atrasadas != 1 else ""}',
            },
            {
                'label': 'Incidencias abiertas',
                'value': incidencias_abiertas.count(),
                'icon': 'bi-exclamation-diamond',
                'tone': 'terracotta',
                'detail': f'{urgentes} urgente{"s" if urgentes != 1 else ""}',
            },
            {
                'label': 'Mantenciones próximas',
                'value': len(proximas_mant),
                'icon': 'bi-calendar2-check',
                'tone': 'olive',
                'detail': f'Próximos 30 días · {por_confirmar} por confirmar',
            },
        ],

        'finanzas_vencidos': finanzas_vencidos,
        'activities': actividad[:6],
        'upcoming': agenda[:6],
    }

    return render(
        request,
        'admin_vita/dashboard.html',
        context
    )


@login_required
def admin_module_placeholder(request, slug):
    """Pantalla temporal de cada módulo, conectada a la navegación del panel."""
    module = ADMIN_MODULES.get(slug)
    if module is None:
        return render(request, 'admin_vita/module_placeholder.html', {'module_name': 'Módulo no encontrado'}, status=404)
    name, description = module
    return render(request, 'admin_vita/module_placeholder.html', {
        'admin_section': slug, 'module_name': name, 'module_description': description,
        'module_slug': slug, 'is_placeholder': True,
    })
