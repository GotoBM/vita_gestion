from datetime import timedelta

from django.contrib.auth import get_user_model
from django.contrib.auth.models import Permission
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from comunidades.models import Comunidad
from .models import ComentarioTarea, HistorialTarea, Tarea

Usuario = get_user_model()
CLAVE = 'test-pass-12345'


class BaseOperaciones(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.admin = Usuario.objects.create_superuser('admin_op', 'a@example.com', CLAVE)
        cls.operario = Usuario.objects.create_user('operario', password=CLAVE)
        cls.comunidad = Comunidad.objects.create(nombre='Condominio Los Robles', direccion='Calle 1', comuna='Ñuñoa')

    def crear_tarea(self, **datos):
        valores = {'titulo': 'Cambiar ampolletas', 'comunidad': self.comunidad}
        valores.update(datos)
        return Tarea.objects.create(**valores)

    def datos_formulario(self, **cambios):
        datos = {
            'titulo': 'Revisar bomba de agua', 'comunidad': self.comunidad.pk,
            'categoria': 'mantencion', 'prioridad': 'alta', 'tipo_responsable': 'interno',
            'responsable': self.operario.pk, 'proveedor_externo': '',
            'fecha_inicio': '', 'fecha_limite': '', 'descripcion': '',
        }
        datos.update(cambios)
        return datos


class AccesoTests(BaseOperaciones):
    def test_lista_requiere_login(self):
        r = self.client.get(reverse('operaciones:lista'))
        self.assertRedirects(r, '/login/?next=/gestion/operaciones/', fetch_redirect_response=False)

    def test_crear_sin_permiso_da_403(self):
        self.client.login(username='operario', password=CLAVE)
        self.assertEqual(self.client.get(reverse('operaciones:crear')).status_code, 403)

    def test_menu_apunta_al_modulo_real(self):
        self.client.login(username='admin_op', password=CLAVE)
        r = self.client.get(reverse('servicios:dashboard_vita'))
        self.assertContains(r, 'href="/gestion/operaciones/"')
        self.assertContains(r, 'Tareas abiertas')


class CrudTests(BaseOperaciones):
    def setUp(self):
        self.client.login(username='admin_op', password=CLAVE)

    def test_crear_tarea_interna_registra_historial(self):
        r = self.client.post(reverse('operaciones:crear'), self.datos_formulario())
        tarea = Tarea.objects.get()
        self.assertRedirects(r, reverse('operaciones:detalle', args=[tarea.pk]))
        self.assertEqual(tarea.responsable, self.operario)
        self.assertEqual(tarea.creada_por, self.admin)
        self.assertTrue(HistorialTarea.objects.filter(tarea=tarea, accion='Creó la tarea').exists())

    def test_externo_exige_proveedor_y_limpia_responsable(self):
        r = self.client.post(reverse('operaciones:crear'), self.datos_formulario(tipo_responsable='externo'))
        self.assertEqual(r.status_code, 200)
        self.assertContains(r, 'Elige un proveedor registrado')
        self.client.post(reverse('operaciones:crear'), self.datos_formulario(
            tipo_responsable='externo', proveedor_externo='Bombas SpA'))
        tarea = Tarea.objects.get()
        self.assertIsNone(tarea.responsable)
        self.assertEqual(tarea.responsable_nombre, 'Bombas SpA')

    def test_fecha_limite_no_puede_ser_anterior(self):
        r = self.client.post(reverse('operaciones:crear'), self.datos_formulario(
            fecha_inicio='2026-12-10', fecha_limite='2026-12-01'))
        self.assertContains(r, 'no puede ser anterior')
        self.assertFalse(Tarea.objects.exists())

    def test_editar_registra_campos_cambiados(self):
        tarea = self.crear_tarea()
        self.client.post(reverse('operaciones:editar', args=[tarea.pk]), self.datos_formulario(titulo='Nuevo título'))
        tarea.refresh_from_db()
        self.assertEqual(tarea.titulo, 'Nuevo título')
        self.assertTrue(HistorialTarea.objects.filter(tarea=tarea, accion__contains='Título').exists())

    def test_lista_y_kanban_se_muestran(self):
        self.crear_tarea(titulo='Pintar reja', estado='en_proceso')
        self.crear_tarea(titulo='Tarea cancelada', estado='cancelada')
        r = self.client.get(reverse('operaciones:lista'))
        self.assertContains(r, 'Pintar reja')
        self.assertContains(r, 'Tarea cancelada')
        r = self.client.get(reverse('operaciones:lista'), {'vista': 'kanban'})
        self.assertContains(r, 'Pintar reja')
        self.assertNotContains(r, 'Tarea cancelada')

    def test_filtro_atrasadas_e_indicadores(self):
        ayer = timezone.localdate() - timedelta(days=1)
        self.crear_tarea(titulo='Vencida', fecha_limite=ayer)
        self.crear_tarea(titulo='Vencida pero completada', fecha_limite=ayer, estado='completada')
        r = self.client.get(reverse('operaciones:lista'), {'estado': 'atrasadas'})
        self.assertContains(r, 'Vencida')
        self.assertNotContains(r, 'Vencida pero completada')
        self.assertEqual(r.context['indicadores']['atrasadas'], 1)
        self.assertEqual(r.context['indicadores']['completadas'], 1)


class EstadoTests(BaseOperaciones):
    def test_cancelar_exige_motivo(self):
        self.client.login(username='admin_op', password=CLAVE)
        tarea = self.crear_tarea()
        url = reverse('operaciones:cambiar_estado', args=[tarea.pk])
        self.client.post(url, {'estado': 'cancelada', 'motivo': ''})
        tarea.refresh_from_db()
        self.assertEqual(tarea.estado, 'pendiente')
        self.client.post(url, {'estado': 'cancelada', 'motivo': 'Duplicada'})
        tarea.refresh_from_db()
        self.assertEqual(tarea.estado, 'cancelada')
        self.assertEqual(tarea.motivo_cancelacion, 'Duplicada')

    def test_responsable_sin_permiso_valida_pasa_a_revision(self):
        tarea = self.crear_tarea(responsable=self.operario, requiere_revision=True)
        self.client.login(username='operario', password=CLAVE)
        self.client.post(reverse('operaciones:cambiar_estado', args=[tarea.pk]), {'estado': 'completada'})
        tarea.refresh_from_db()
        self.assertEqual(tarea.estado, 'en_revision')
        self.assertIsNone(tarea.completada_en)

    def test_administrador_valida_el_cierre(self):
        tarea = self.crear_tarea(estado='en_revision', requiere_revision=True)
        self.client.login(username='admin_op', password=CLAVE)
        self.client.post(reverse('operaciones:cambiar_estado', args=[tarea.pk]), {'estado': 'completada'})
        tarea.refresh_from_db()
        self.assertEqual(tarea.estado, 'completada')
        self.assertIsNotNone(tarea.completada_en)

    def test_usuario_ajeno_no_puede_cambiar_estado(self):
        tarea = self.crear_tarea()
        self.client.login(username='operario', password=CLAVE)
        r = self.client.post(reverse('operaciones:cambiar_estado', args=[tarea.pk]), {'estado': 'en_proceso'})
        self.assertEqual(r.status_code, 404)

    def test_permiso_validar_existe(self):
        self.assertTrue(Permission.objects.filter(codename='validar_tarea').exists())


class ComentarioTests(BaseOperaciones):
    def test_comentar(self):
        tarea = self.crear_tarea(responsable=self.operario)
        self.client.login(username='operario', password=CLAVE)
        r = self.client.post(reverse('operaciones:comentar', args=[tarea.pk]), {'texto': 'Ya compré los repuestos'})
        self.assertRedirects(r, reverse('operaciones:detalle', args=[tarea.pk]) + '#comentarios',
                             fetch_redirect_response=False)
        self.assertEqual(ComentarioTarea.objects.get().autor, self.operario)
        r = self.client.get(reverse('operaciones:detalle', args=[tarea.pk]))
        self.assertContains(r, 'Ya compré los repuestos')
        self.assertContains(r, 'Agregó un comentario')


class UsuarioEliminadoTests(BaseOperaciones):
    def test_ficha_funciona_si_se_borra_el_autor(self):
        tarea = self.crear_tarea()
        temporal = Usuario.objects.create_user('temporal', password=CLAVE)
        ComentarioTarea.objects.create(tarea=tarea, autor=temporal, texto='Hola')
        HistorialTarea.objects.create(tarea=tarea, usuario=temporal, accion='Algo')
        temporal.delete()
        self.client.login(username='admin_op', password=CLAVE)
        r = self.client.get(reverse('operaciones:detalle', args=[tarea.pk]))
        self.assertContains(r, 'Usuario eliminado')
        self.assertContains(r, 'Sistema')
