import io
import shutil
import tempfile
from datetime import date, timedelta

from django.contrib.auth import get_user_model
from django.core import mail
from django.core.files.storage import FileSystemStorage
from django.core.files.uploadedfile import SimpleUploadedFile
from django.core.mail.backends.base import BaseEmailBackend
from django.core.management import call_command
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from accesos.models import PerfilUsuario
from comunidades.models import Comunidad, Unidad
from residentes.models import RelacionUnidad, Residente
from .models import AdjuntoComunicado, Comunicado, EnvioComunicado

Usuario = get_user_model()
CLAVE = 'test-pass-12345'
E = Comunicado.Estado


def usuario_con_rol(username, rol, *comunidades):
    u = Usuario.objects.create_user(username, password=CLAVE)
    perfil = PerfilUsuario.objects.create(usuario=u, rol=rol)
    perfil.comunidades.set(comunidades)
    return u


class BackendQueFalla(BaseEmailBackend):
    def send_messages(self, mensajes):
        raise ConnectionRefusedError('servidor SMTP caído')


def vecino(nombre, correo, unidad, tipo='propietario', **kw):
    r = Residente.objects.create(nombres=nombre, apellidos='Prueba', correo=correo, estado=kw.pop('estado', 'activo'))
    RelacionUnidad.objects.create(residente=r, unidad=unidad, tipo=tipo,
                                  fecha_inicio=kw.pop('inicio', date(2024, 1, 1)), fecha_termino=kw.pop('termino', None))
    return r


class Base(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.A = Comunidad.objects.create(nombre='Comunidad Alfa', direccion='A 1', comuna='Santiago')
        cls.B = Comunidad.objects.create(nombre='Comunidad Beta', direccion='B 2', comuna='Ñuñoa')
        cls.a101 = Unidad.objects.create(comunidad=cls.A, identificador='101')
        cls.a102 = Unidad.objects.create(comunidad=cls.A, identificador='102')
        cls.b201 = Unidad.objects.create(comunidad=cls.B, identificador='201')
        cls.ana = vecino('Ana', 'ana@example.com', cls.a101)
        cls.beto = vecino('Beto', 'beto@example.com', cls.a102, tipo='arrendatario')
        cls.sin_correo = vecino('Carla', '', cls.a102)
        vecino('Inactivo', 'inactivo@example.com', cls.a101, estado='inactivo')
        vecino('Antiguo', 'antiguo@example.com', cls.a101, termino=date(2025, 1, 1))
        cls.berta = vecino('Berta', 'berta@example.com', cls.b201)
        cls.general = usuario_con_rol('general', 'admin_general')
        cls.admin_a = usuario_con_rol('admin_a', 'admin_comunidad', cls.A)
        cls.adminvo_a = usuario_con_rol('adminvo_a', 'administrativo', cls.A)
        cls.oper_a = usuario_con_rol('oper_a', 'operativo', cls.A)

    def setUp(self):
        self.carpeta = tempfile.mkdtemp()
        self.campo = AdjuntoComunicado._meta.get_field('archivo')
        self.original = self.campo.storage
        self.campo.storage = FileSystemStorage(location=self.carpeta)

    def tearDown(self):
        self.campo.storage = self.original
        shutil.rmtree(self.carpeta, ignore_errors=True)

    def datos(self, **extra):
        datos = {'titulo': 'Corte de agua', 'tipo': 'mantencion', 'prioridad': 'normal', 'comunidades': [self.A.pk],
                 'publico': 'todos', 'contenido': 'El martes se corta el agua de 10 a 12.', 'publicar_en': '',
                 'expira': '', 'canal_portal': 'on', 'canal_correo': 'on'}
        datos.update(extra)
        return {k: v for k, v in datos.items() if v is not None}

    def crear(self, usuario, **extra):
        self.client.force_login(usuario)
        respuesta = self.client.post(reverse('comunicaciones:crear'), self.datos(**extra))
        self.assertEqual(respuesta.status_code, 302, getattr(respuesta, 'context', {}) and respuesta.context['form'].errors)
        return Comunicado.objects.latest('pk')

    def enviar(self, usuario, com):
        self.client.force_login(usuario)
        return self.client.post(reverse('comunicaciones:enviar', args=[com.pk]))


class FlujoTests(Base):
    def test_crea_borrador_y_muestra_destinatarios_sin_enviar(self):
        com = self.crear(self.adminvo_a)
        self.assertEqual(com.estado, E.BORRADOR)
        self.assertEqual(com.creado_por, self.adminvo_a)
        respuesta = self.client.get(reverse('comunicaciones:detalle', args=[com.pk]))
        self.assertContains(respuesta, '3 residentes')  # Ana, Beto y Carla; no inactivos ni relaciones terminadas
        self.assertContains(respuesta, '1 sin correo registrado')
        self.assertEqual(len(mail.outbox), 0)

    def test_publicar_envia_un_correo_individual_por_residente(self):
        com = self.crear(self.adminvo_a)
        self.enviar(self.adminvo_a, com)
        com.refresh_from_db()
        self.assertEqual(com.estado, E.PUBLICADO)
        self.assertIsNotNone(com.publicado_en)
        self.assertEqual(sorted(m.to[0] for m in mail.outbox), ['ana@example.com', 'beto@example.com'])
        self.assertTrue(all(len(m.to) == 1 and not m.cc and not m.bcc for m in mail.outbox))
        self.assertIn('[Comunidad Alfa] Corte de agua', mail.outbox[0].subject)
        estados = dict(com.envios.values_list('nombre', 'estado'))
        self.assertEqual(estados['Carla Prueba'], EnvioComunicado.Estado.SIN_CORREO)
        self.assertEqual(estados['Ana Prueba'], EnvioComunicado.Estado.ENVIADO)
        self.assertNotIn('Berta Prueba', estados)

    def test_solo_portal_no_envia_correos(self):
        com = self.crear(self.adminvo_a, canal_correo=None)
        self.enviar(self.adminvo_a, com)
        com.refresh_from_db()
        self.assertEqual(com.estado, E.PUBLICADO)
        self.assertEqual(len(mail.outbox), 0)
        self.assertFalse(com.envios.exists())

    def test_publico_propietarios_y_unidades(self):
        com = self.crear(self.admin_a, publico='propietarios')
        self.enviar(self.admin_a, com)
        self.assertEqual([m.to[0] for m in mail.outbox], ['ana@example.com'])
        mail.outbox.clear()
        com2 = self.crear(self.admin_a, publico='unidades', unidades=[self.a102.pk])
        self.enviar(self.admin_a, com2)
        self.assertEqual([m.to[0] for m in mail.outbox], ['beto@example.com'])

    def test_correo_repetido_se_envia_una_vez(self):
        vecino('Ana bis', 'ANA@example.com', self.a102)
        com = self.crear(self.admin_a)
        self.enviar(self.admin_a, com)
        self.assertEqual(sorted(m.to[0].lower() for m in mail.outbox), ['ana@example.com', 'beto@example.com'])

    def test_editar_publicado_no_se_permite(self):
        com = self.crear(self.admin_a)
        self.enviar(self.admin_a, com)
        respuesta = self.client.get(reverse('comunicaciones:editar', args=[com.pk]))
        self.assertRedirects(respuesta, reverse('comunicaciones:detalle', args=[com.pk]))

    def test_archivar_y_reactivar_no_reenvia(self):
        com = self.crear(self.admin_a)
        self.enviar(self.admin_a, com)
        enviados = len(mail.outbox)
        self.client.post(reverse('comunicaciones:archivar', args=[com.pk]))
        com.refresh_from_db()
        self.assertEqual(com.estado, E.ARCHIVADO)
        self.client.post(reverse('comunicaciones:archivar', args=[com.pk]))
        com.refresh_from_db()
        self.assertEqual(com.estado, E.PUBLICADO)
        self.assertEqual(len(mail.outbox), enviados)

    def test_cancelar_borrador(self):
        com = self.crear(self.adminvo_a)
        self.client.post(reverse('comunicaciones:cancelar', args=[com.pk]))
        com.refresh_from_db()
        self.assertEqual(com.estado, E.CANCELADO)
        self.enviar(self.adminvo_a, com)
        com.refresh_from_db()
        self.assertEqual(com.estado, E.CANCELADO)


class AprobacionTests(Base):
    def test_importante_de_administrativo_queda_pendiente_y_se_aprueba(self):
        com = self.crear(self.adminvo_a, prioridad='importante')
        self.enviar(self.adminvo_a, com)
        com.refresh_from_db()
        self.assertEqual(com.estado, E.PENDIENTE)
        self.assertEqual(len(mail.outbox), 0)
        # el administrativo no puede aprobar
        self.client.force_login(self.adminvo_a)
        self.assertEqual(self.client.post(reverse('comunicaciones:aprobar', args=[com.pk])).status_code, 403)
        self.client.force_login(self.admin_a)
        self.client.post(reverse('comunicaciones:aprobar', args=[com.pk]))
        com.refresh_from_db()
        self.assertEqual(com.estado, E.PUBLICADO)
        self.assertEqual(com.aprobado_por, self.admin_a)
        self.assertEqual(len(mail.outbox), 2)

    def test_tipo_urgente_requiere_aprobacion(self):
        com = self.crear(self.adminvo_a, tipo='urgente')
        self.enviar(self.adminvo_a, com)
        com.refresh_from_db()
        self.assertEqual(com.estado, E.PENDIENTE)

    def test_rechazo_vuelve_a_borrador_con_motivo(self):
        com = self.crear(self.adminvo_a, prioridad='urgente')
        self.enviar(self.adminvo_a, com)
        self.client.force_login(self.admin_a)
        self.client.post(reverse('comunicaciones:rechazar', args=[com.pk]), {'motivo': 'Falta la hora exacta'})
        com.refresh_from_db()
        self.assertEqual(com.estado, E.BORRADOR)
        self.assertEqual(com.motivo_rechazo, 'Falta la hora exacta')
        self.client.force_login(self.adminvo_a)
        self.assertContains(self.client.get(reverse('comunicaciones:detalle', args=[com.pk])), 'Falta la hora exacta')

    def test_masivo_lo_aprueba_quien_publica_si_tiene_permiso(self):
        com = self.crear(self.general, comunidades=[self.A.pk, self.B.pk])
        self.assertTrue(com.requiere_aprobacion)
        self.enviar(self.general, com)
        com.refresh_from_db()
        self.assertEqual(com.estado, E.PUBLICADO)
        self.assertEqual(com.aprobado_por, self.general)
        self.assertIn('berta@example.com', [m.to[0] for m in mail.outbox])
        self.assertTrue(mail.outbox[0].subject.startswith('[Vita Gestión]'))

    def test_editar_pendiente_vuelve_a_borrador(self):
        com = self.crear(self.adminvo_a, prioridad='importante')
        self.enviar(self.adminvo_a, com)
        self.client.post(reverse('comunicaciones:editar', args=[com.pk]), self.datos(prioridad='importante', titulo='Nuevo'))
        com.refresh_from_db()
        self.assertEqual((com.estado, com.titulo), (E.BORRADOR, 'Nuevo'))


class ProgramacionTests(Base):
    def test_programado_se_publica_una_sola_vez(self):
        futuro = timezone.localtime() + timedelta(days=2)
        com = self.crear(self.admin_a, publicar_en=futuro.strftime('%Y-%m-%dT%H:%M'))
        self.enviar(self.admin_a, com)
        com.refresh_from_db()
        self.assertEqual(com.estado, E.PROGRAMADO)
        self.assertEqual(len(mail.outbox), 0)
        # El panel lo muestra en la agenda
        self.assertContains(self.client.get(reverse('servicios:dashboard_vita')), com.codigo)
        Comunicado.objects.filter(pk=com.pk).update(publicar_en=timezone.now() - timedelta(minutes=1))
        call_command('publicar_comunicados', stdout=io.StringIO())
        self.client.get(reverse('comunicaciones:lista'))  # segunda oportunidad: no debe duplicar
        com.refresh_from_db()
        self.assertEqual(com.estado, E.PUBLICADO)
        self.assertEqual(len(mail.outbox), 2)
        self.assertEqual(com.envios.count(), 3)

    def test_fecha_pasada_no_se_acepta(self):
        self.client.force_login(self.admin_a)
        pasado = (timezone.localtime() - timedelta(days=1)).strftime('%Y-%m-%dT%H:%M')
        respuesta = self.client.post(reverse('comunicaciones:crear'), self.datos(publicar_en=pasado))
        self.assertContains(respuesta, 'Esa fecha ya pasó')

    def test_validaciones_de_canal_y_unidades(self):
        self.client.force_login(self.admin_a)
        respuesta = self.client.post(reverse('comunicaciones:crear'),
                                     self.datos(canal_portal=None, canal_correo=None))
        self.assertContains(respuesta, 'Elige al menos un canal')
        respuesta = self.client.post(reverse('comunicaciones:crear'), self.datos(publico='unidades'))
        self.assertContains(respuesta, 'Elige al menos una unidad')
        self.client.force_login(self.general)
        respuesta = self.client.post(reverse('comunicaciones:crear'),
                                     self.datos(publico='unidades', unidades=[self.b201.pk]))
        self.assertContains(respuesta, 'comunidades que no marcaste')
        self.assertFalse(Comunicado.objects.exists())


class CorreoTests(Base):
    def test_error_de_correo_se_registra_y_se_reintenta(self):
        com = self.crear(self.admin_a)
        with override_settings(EMAIL_BACKEND='comunicaciones.tests.BackendQueFalla'):
            self.enviar(self.admin_a, com)
        com.refresh_from_db()
        self.assertEqual(com.estado, E.PUBLICADO)
        errores = com.envios.filter(estado=EnvioComunicado.Estado.ERROR)
        self.assertEqual(errores.count(), 2)
        self.assertIn('servidor SMTP caído', errores.first().error)
        self.client.post(reverse('comunicaciones:reintentar', args=[com.pk]))
        self.assertEqual(com.envios.filter(estado=EnvioComunicado.Estado.ENVIADO).count(), 2)
        self.assertEqual(com.envios.get(correo='ana@example.com').intentos, 2)

    def test_adjunto_valido_viaja_en_el_correo(self):
        pdf = SimpleUploadedFile('citacion.pdf', b'%PDF-1.4 citacion', content_type='application/pdf')
        com = self.crear(self.admin_a, adjuntos=[pdf])
        self.assertEqual(com.adjuntos.count(), 1)
        self.enviar(self.admin_a, com)
        self.assertEqual(mail.outbox[0].attachments[0][0], 'citacion.pdf')
        respuesta = self.client.get(reverse('comunicaciones:adjunto', args=[com.pk, com.adjuntos.first().pk]))
        self.assertEqual(respuesta.status_code, 200)
        self.assertEqual(respuesta['X-Content-Type-Options'], 'nosniff')

    def test_adjunto_falso_se_rechaza(self):
        self.client.force_login(self.admin_a)
        falso = SimpleUploadedFile('virus.pdf', b'MZ ejecutable')
        respuesta = self.client.post(reverse('comunicaciones:crear'), self.datos(adjuntos=[falso]))
        self.assertContains(respuesta, 'no corresponde a un archivo PDF')
        self.assertFalse(Comunicado.objects.exists())

    def test_quitar_adjunto_solo_antes_de_publicar(self):
        pdf = SimpleUploadedFile('a.pdf', b'%PDF-1.4 a')
        com = self.crear(self.admin_a, adjuntos=[pdf])
        adjunto = com.adjuntos.first()
        self.client.post(reverse('comunicaciones:quitar_adjunto', args=[com.pk, adjunto.pk]))
        self.assertFalse(com.adjuntos.exists())


class AlcanceTests(Base):
    def test_otra_comunidad_da_404(self):
        com = self.crear(self.general, comunidades=[self.B.pk])
        self.client.force_login(self.admin_a)
        self.assertEqual(self.client.get(reverse('comunicaciones:detalle', args=[com.pk])).status_code, 404)
        self.assertNotContains(self.client.get(reverse('comunicaciones:lista')), com.titulo)

    def test_masivo_visible_pero_solo_lo_modifica_quien_tiene_todas(self):
        com = self.crear(self.general, comunidades=[self.A.pk, self.B.pk], titulo='Aviso para todos')
        self.enviar(self.general, com)
        self.client.force_login(self.admin_a)
        respuesta = self.client.get(reverse('comunicaciones:detalle', args=[com.pk]))
        self.assertContains(respuesta, 'Aviso para todos')
        self.assertContains(respuesta, 'ana@example.com')
        self.assertNotContains(respuesta, 'berta@example.com')  # destinatarios de otra comunidad
        self.assertEqual(self.client.post(reverse('comunicaciones:archivar', args=[com.pk])).status_code, 403)

    def test_no_puede_crear_para_comunidad_ajena(self):
        self.client.force_login(self.admin_a)
        respuesta = self.client.post(reverse('comunicaciones:crear'), self.datos(comunidades=[self.B.pk]))
        self.assertEqual(respuesta.status_code, 200)
        self.assertFalse(Comunicado.objects.exists())

    def test_operativo_no_accede(self):
        self.client.force_login(self.oper_a)
        self.assertEqual(self.client.get(reverse('comunicaciones:lista')).status_code, 403)
        self.assertEqual(self.client.get(reverse('comunicaciones:crear')).status_code, 403)

    def test_lista_tarjetas_cronologica_y_filtros(self):
        self.crear(self.admin_a, titulo='Reunión de comité', tipo='reunion')
        self.crear(self.admin_a, titulo='Ruidos molestos', tipo='convivencia')
        respuesta = self.client.get(reverse('comunicaciones:lista'))
        self.assertContains(respuesta, 'Reunión de comité')
        respuesta = self.client.get(reverse('comunicaciones:lista'), {'vista': 'lista', 'tipo': 'convivencia'})
        self.assertContains(respuesta, 'Ruidos molestos')
        self.assertNotContains(respuesta, 'Reunión de comité')
