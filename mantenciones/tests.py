import shutil
import tempfile
from datetime import date, timedelta
from io import StringIO

from django.contrib.auth import get_user_model
from django.contrib.auth.models import Permission
from django.core.files.storage import FileSystemStorage
from django.core.files.uploadedfile import SimpleUploadedFile
from django.core.management import call_command
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from accesos.models import PerfilUsuario
from comunidades.models import Comunidad
from incidencias.models import Incidencia
from operaciones.models import Tarea
from .models import ArchivoMantencion, Mantencion, PlanMantencion, sumar_meses
from .templatetags.humanize_vita import pesos

Usuario = get_user_model()
CLAVE = 'test-pass-12345'
E = Mantencion.Estado


class SumarMesesTests(TestCase):
    def test_fin_de_mes(self):
        self.assertEqual(sumar_meses(date(2026, 1, 31), 1), date(2026, 2, 28))
        self.assertEqual(sumar_meses(date(2028, 1, 31), 1), date(2028, 2, 29))
        self.assertEqual(sumar_meses(date(2026, 11, 15), 3), date(2027, 2, 15))
        self.assertEqual(sumar_meses(date(2026, 12, 1), 12), date(2027, 12, 1))

    def test_formato_pesos(self):
        self.assertEqual(pesos(1234567), '$1.234.567')
        self.assertEqual(pesos(None), '')


class Base(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.admin = Usuario.objects.create_superuser('admin_mt', 'a@example.com', CLAVE)
        cls.tecnico = Usuario.objects.create_user('tecnico', password=CLAVE)
        cls.editor = Usuario.objects.create_user('editor', password=CLAVE)
        cls.comunidad = Comunidad.objects.create(nombre='Torres del Parque', direccion='Calle 4', comuna='Ñuñoa')
        perfil = PerfilUsuario.objects.create(usuario=cls.editor, rol='administrativo')
        perfil.comunidades.add(cls.comunidad)
        cls.hoy = timezone.localdate()

    def plan(self, **datos):
        valores = {'nombre': 'Mantención ascensores', 'comunidad': self.comunidad, 'instalacion': 'Ascensor A',
                   'categoria': 'ascensores', 'frecuencia': 'mensual', 'fecha_inicio': self.hoy}
        valores.update(datos)
        return PlanMantencion.objects.create(**valores)

    def datos_plan(self, **cambios):
        d = {'nombre': 'Revisión de bombas', 'comunidad': self.comunidad.pk, 'instalacion': 'Sala de bombas',
             'categoria': 'agua_clima', 'tipo': 'preventiva', 'descripcion': '', 'frecuencia': 'mensual',
             'intervalo_meses': '', 'fecha_inicio': self.hoy.isoformat(), 'dias_aviso': 7,
             'responsable': '', 'proveedor': 'Bombas SpA', 'presupuesto': '150000'}
        d.update(cambios)
        return d


class GeneracionTests(Base):
    def test_propone_fechas_hasta_el_horizonte_por_confirmar(self):
        plan = self.plan()
        creadas = plan.generar_proximas()
        # Mensual con horizonte de 90 días: hoy, +1 mes, +2 meses (y +3 si cae dentro).
        self.assertGreaterEqual(len(creadas), 3)
        self.assertTrue(all(m.estado == E.POR_CONFIRMAR for m in creadas))
        self.assertEqual(plan.generar_proximas(), [])  # no duplica

    def test_unica_no_repite_y_plan_inactivo_no_propone(self):
        unica = self.plan(frecuencia='unica')
        unica.generar_proximas()
        self.assertEqual(unica.mantenciones.count(), 0)  # la única fecha se crea al programarla
        inactivo = self.plan(activo=False)
        self.assertEqual(inactivo.generar_proximas(), [])

    def test_personalizada(self):
        plan = self.plan(frecuencia='personalizada', intervalo_meses=2)
        fechas = [m.fecha_programada for m in plan.generar_proximas()]
        self.assertEqual(fechas[1], sumar_meses(fechas[0], 2))

    def test_comando_generar(self):
        self.plan()
        salida = StringIO()
        call_command('generar_mantenciones', stdout=salida)
        self.assertIn('Fechas propuestas:', salida.getvalue())
        self.assertTrue(Mantencion.objects.filter(estado=E.POR_CONFIRMAR).exists())

    def test_estados_visibles(self):
        plan = self.plan(dias_aviso=7)
        vencida = Mantencion.objects.create(plan=plan, fecha_programada=self.hoy - timedelta(days=1))
        proxima = Mantencion.objects.create(plan=plan, fecha_programada=self.hoy + timedelta(days=3))
        lejana = Mantencion.objects.create(plan=plan, fecha_programada=self.hoy + timedelta(days=30))
        self.assertEqual(vencida.estado_visible[0], 'vencida')
        self.assertEqual(proxima.estado_visible[0], 'proxima')
        self.assertEqual(lejana.estado_visible[0], 'programada')


class PlanVistasTests(Base):
    def test_crear_plan_programa_primera_y_propone_siguientes(self):
        self.client.login(username='admin_mt', password=CLAVE)
        r = self.client.post(reverse('mantenciones:plan_crear'), self.datos_plan())
        plan = PlanMantencion.objects.get()
        self.assertRedirects(r, reverse('mantenciones:plan', args=[plan.pk]))
        primera = plan.mantenciones.order_by('fecha_programada').first()
        self.assertEqual(primera.estado, E.PROGRAMADA)
        self.assertEqual(primera.proveedor, 'Bombas SpA')
        self.assertTrue(plan.mantenciones.filter(estado=E.POR_CONFIRMAR).exists())

    def test_requiere_autorizacion_sin_permiso_queda_por_confirmar(self):
        self.client.login(username='editor', password=CLAVE)
        self.client.post(reverse('mantenciones:plan_crear'), self.datos_plan(requiere_autorizacion='on', frecuencia='unica'))
        self.assertEqual(Mantencion.objects.get().estado, E.POR_CONFIRMAR)

    def test_validaciones_del_plan(self):
        self.client.login(username='admin_mt', password=CLAVE)
        r = self.client.post(reverse('mantenciones:plan_crear'), self.datos_plan(frecuencia='personalizada'))
        self.assertContains(r, 'Indica cada cuántos meses')
        r = self.client.post(reverse('mantenciones:plan_crear'),
                             self.datos_plan(fecha_inicio=(self.hoy - timedelta(days=3)).isoformat()))
        self.assertContains(r, 'no puede estar en el pasado')
        self.assertFalse(PlanMantencion.objects.exists())

    def test_programar_desde_incidencia(self):
        inc = Incidencia.objects.create(titulo='Ascensor detenido', comunidad=self.comunidad, ubicacion='Torre A',
                                        categoria='infraestructura', descripcion='No funciona')
        self.client.login(username='admin_mt', password=CLAVE)
        r = self.client.get(reverse('mantenciones:plan_crear'), {'incidencia': inc.pk})
        self.assertContains(r, 'value="Ascensor detenido"')
        self.client.post(reverse('mantenciones:plan_crear'),
                         self.datos_plan(incidencia=inc.pk, frecuencia='unica', nombre='Reparar ascensor'))
        m = Mantencion.objects.get()
        self.assertEqual(m.incidencia, inc)
        self.assertTrue(inc.historial.filter(accion__contains=m.codigo).exists())
        self.assertContains(self.client.get(reverse('incidencias:detalle', args=[inc.pk])), m.codigo)

    def test_lista_calendario_y_generar(self):
        plan = self.plan()
        Mantencion.objects.create(plan=plan, fecha_programada=self.hoy)
        self.client.login(username='admin_mt', password=CLAVE)
        r = self.client.get(reverse('mantenciones:lista'))
        self.assertContains(r, 'Mantención ascensores')
        r = self.client.get(reverse('mantenciones:lista'), {'vista': 'calendario', 'mes': f'{self.hoy:%Y-%m}'})
        self.assertContains(r, 'mt-event')
        r = self.client.get(reverse('mantenciones:lista'), {'vista': 'calendario', 'mes': 'basura'})
        self.assertEqual(r.status_code, 200)
        self.client.post(reverse('mantenciones:generar'))
        self.assertTrue(plan.mantenciones.filter(estado=E.POR_CONFIRMAR).exists())

    def test_generar_requiere_permiso(self):
        self.client.login(username='editor', password=CLAVE)
        self.assertEqual(self.client.post(reverse('mantenciones:generar')).status_code, 403)


class FlujoTests(Base):
    def setUp(self):
        self.plan_ = self.plan(proveedor='Ascensores Ltda.')
        self.m = Mantencion.objects.create(plan=self.plan_, fecha_programada=self.hoy, estado=E.POR_CONFIRMAR,
                                           responsable=self.tecnico)

    def test_por_confirmar_no_se_puede_iniciar(self):
        self.client.login(username='tecnico', password=CLAVE)
        self.client.post(reverse('mantenciones:iniciar', args=[self.m.pk]))
        self.m.refresh_from_db()
        self.assertEqual(self.m.estado, E.POR_CONFIRMAR)

    def test_confirmar_requiere_permiso(self):
        self.client.login(username='editor', password=CLAVE)
        self.assertEqual(self.client.post(reverse('mantenciones:confirmar', args=[self.m.pk])).status_code, 403)
        self.client.login(username='admin_mt', password=CLAVE)
        self.client.post(reverse('mantenciones:confirmar', args=[self.m.pk]))
        self.m.refresh_from_db()
        self.assertEqual(self.m.estado, E.PROGRAMADA)
        self.assertEqual(self.m.confirmada_por, self.admin)

    def test_volver_no_permite_redireccion_externa(self):
        self.client.login(username='admin_mt', password=CLAVE)
        r = self.client.post(reverse('mantenciones:confirmar', args=[self.m.pk]), {'volver': 'https://malicioso.example'})
        self.assertEqual(r.url, reverse('mantenciones:detalle', args=[self.m.pk]))

    def test_tecnico_ejecuta_y_queda_en_revision_luego_admin_valida(self):
        self.m.estado = E.PROGRAMADA
        self.m.save()
        self.client.login(username='tecnico', password=CLAVE)
        self.client.post(reverse('mantenciones:iniciar', args=[self.m.pk]))
        self.client.post(reverse('mantenciones:registrar_ejecucion', args=[self.m.pk]), {
            'fecha_ejecucion': self.hoy.isoformat(), 'tecnico': 'Juan Pérez', 'costo': '120000',
            'observaciones': 'Se cambió el cable de tracción.'})
        self.m.refresh_from_db()
        self.assertEqual(self.m.estado, E.EN_REVISION)
        self.assertEqual(self.client.post(reverse('mantenciones:validar', args=[self.m.pk])).status_code, 403)

        self.client.login(username='admin_mt', password=CLAVE)
        self.client.post(reverse('mantenciones:validar', args=[self.m.pk]))
        self.m.refresh_from_db()
        self.assertEqual(self.m.estado, E.COMPLETADA)
        # al completar se propone la siguiente fecha del plan
        siguiente = self.plan_.mantenciones.exclude(pk=self.m.pk).order_by('fecha_programada').first()
        self.assertEqual(siguiente.fecha_programada, sumar_meses(self.hoy, 1))
        self.assertEqual(siguiente.estado, E.POR_CONFIRMAR)

    def test_ejecucion_exige_observaciones_y_fecha_no_futura(self):
        self.m.estado = E.EN_EJECUCION
        self.m.save()
        self.client.login(username='admin_mt', password=CLAVE)
        self.client.post(reverse('mantenciones:registrar_ejecucion', args=[self.m.pk]), {
            'fecha_ejecucion': (self.hoy + timedelta(days=2)).isoformat(), 'observaciones': ''})
        self.m.refresh_from_db()
        self.assertEqual(self.m.estado, E.EN_EJECUCION)

    def test_descartar_exige_motivo(self):
        self.client.login(username='admin_mt', password=CLAVE)
        self.client.post(reverse('mantenciones:cancelar', args=[self.m.pk]), {'motivo': ''})
        self.m.refresh_from_db()
        self.assertEqual(self.m.estado, E.POR_CONFIRMAR)
        self.client.post(reverse('mantenciones:cancelar', args=[self.m.pk]), {'motivo': 'Se hizo la semana pasada'})
        self.m.refresh_from_db()
        self.assertEqual(self.m.estado, E.CANCELADA)

    def test_reprogramar(self):
        self.client.login(username='editor', password=CLAVE)
        nueva = self.hoy + timedelta(days=10)
        self.client.post(reverse('mantenciones:ajustar', args=[self.m.pk]), {
            'fecha_programada': nueva.isoformat(), 'responsable': self.tecnico.pk, 'proveedor': 'Otro'})
        self.m.refresh_from_db()
        self.assertEqual(self.m.fecha_programada, nueva)
        self.assertTrue(self.m.historial.filter(accion__startswith='Ajustó').exists())

    def test_generar_tarea_desde_mantencion(self):
        self.client.login(username='admin_mt', password=CLAVE)
        r = self.client.get(reverse('operaciones:crear'), {'mantencion': self.m.pk})
        self.assertContains(r, self.m.codigo)
        self.client.post(reverse('operaciones:crear'), {
            'mantencion': self.m.pk, 'titulo': 'Coordinar visita técnica', 'comunidad': self.comunidad.pk,
            'categoria': 'mantencion', 'prioridad': 'media', 'tipo_responsable': 'interno',
            'responsable': self.tecnico.pk, 'proveedor_externo': '', 'fecha_inicio': '', 'fecha_limite': '',
            'descripcion': ''})
        tarea = Tarea.objects.get()
        self.assertEqual(tarea.mantencion, self.m)
        self.assertTrue(self.m.historial.filter(accion__contains=tarea.codigo).exists())

    def test_ficha_y_dashboard(self):
        self.client.login(username='admin_mt', password=CLAVE)
        r = self.client.get(reverse('mantenciones:detalle', args=[self.m.pk]))
        self.assertContains(r, 'pendiente de confirmación')
        r = self.client.get(reverse('servicios:dashboard_vita'))
        self.assertContains(r, 'Mantenciones próximas')
        self.assertContains(r, 'por confirmar')
        self.assertContains(r, 'href="/gestion/mantenciones/"')


class ArchivosTests(Base):
    def setUp(self):
        self.carpeta = tempfile.mkdtemp()
        self.campo = ArchivoMantencion._meta.get_field('archivo')
        self.original = self.campo.storage
        self.campo.storage = FileSystemStorage(location=self.carpeta)
        self.m = Mantencion.objects.create(plan=self.plan(), fecha_programada=self.hoy, responsable=self.tecnico)

    def tearDown(self):
        self.campo.storage = self.original
        shutil.rmtree(self.carpeta, ignore_errors=True)

    def test_subir_certificado_pdf_y_verlo_con_sesion(self):
        self.client.login(username='tecnico', password=CLAVE)
        pdf = SimpleUploadedFile('certificado.pdf', b'%PDF-1.4 contenido', content_type='application/pdf')
        self.client.post(reverse('mantenciones:subir_archivos', args=[self.m.pk]),
                         {'tipo': 'certificado', 'descripcion': 'Certificado anual', 'archivos': [pdf]})
        a = ArchivoMantencion.objects.get()
        self.assertFalse(a.es_imagen)
        url = reverse('mantenciones:archivo', args=[self.m.pk, a.pk])
        r = self.client.get(url)
        self.assertEqual(r['Content-Type'], 'application/pdf')
        self.client.logout()
        self.assertEqual(self.client.get(url).status_code, 302)

    def test_rechaza_pdf_falso(self):
        self.client.login(username='tecnico', password=CLAVE)
        falso = SimpleUploadedFile('certificado.pdf', b'MZ no es un pdf', content_type='application/pdf')
        self.client.post(reverse('mantenciones:subir_archivos', args=[self.m.pk]), {'tipo': 'certificado', 'archivos': [falso]})
        self.assertFalse(ArchivoMantencion.objects.exists())

    def test_usuario_ajeno_no_sube(self):
        otro = Usuario.objects.create_user('otro', password=CLAVE)
        self.client.login(username='otro', password=CLAVE)
        pdf = SimpleUploadedFile('c.pdf', b'%PDF-1.4', content_type='application/pdf')
        r = self.client.post(reverse('mantenciones:subir_archivos', args=[self.m.pk]), {'tipo': 'certificado', 'archivos': [pdf]})
        self.assertEqual(r.status_code, 404)
        self.assertIsNotNone(otro)
