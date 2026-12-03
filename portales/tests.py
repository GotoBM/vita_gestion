import shutil
import tempfile
from datetime import timedelta

from django.contrib.auth import get_user_model
from django.core.files.base import ContentFile
from django.core.files.uploadedfile import SimpleUploadedFile
from django.core.files.storage import FileSystemStorage
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from accesos.models import PerfilUsuario
from comunicaciones.envio import crear_envios
from comunicaciones.models import Comunicado, EnvioComunicado
from comunidades.models import Comunidad, Unidad
from documentos.models import Documento, VersionDocumento
from finanzas.models import CategoriaFinanciera, Movimiento
from incidencias.models import FotoIncidencia, Incidencia
from mantenciones.models import Mantencion, PlanMantencion
from residentes.models import RelacionUnidad, Residente
from .models import PermisoComite

Usuario = get_user_model()
CLAVE = 'test-pass-12345'
PNG = (b'\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR\x00\x00\x00\x01\x00\x00\x00\x01\x08\x06\x00\x00\x00\x1f\x15\xc4\x89'
       b'\x00\x00\x00\rIDATx\x9cc\xf8\x0f\x00\x00\x01\x01\x00\x05\x18\xd8N\x00\x00\x00\x00IEND\xaeB`\x82')


def usuario_con_rol(username, rol, *comunidades):
    u = Usuario.objects.create_user(username, password=CLAVE)
    PerfilUsuario.objects.create(usuario=u, rol=rol).comunidades.set(comunidades)
    return u


def publicar(titulo, comunidades, **kw):
    c = Comunicado.objects.create(titulo=titulo, contenido='Contenido', estado='publicado',
                                  publicado_en=timezone.now(), **kw)
    c.comunidades.set(comunidades)
    return c


class Base(TestCase):
    def setUp(self):
        # Archivos privados en una carpeta temporal durante las pruebas.
        self.carpeta = tempfile.mkdtemp()
        self.campos = [FotoIncidencia._meta.get_field('archivo'), VersionDocumento._meta.get_field('archivo')]
        self.originales = [c.storage for c in self.campos]
        for c in self.campos:
            c.storage = FileSystemStorage(location=self.carpeta)

    def tearDown(self):
        for c, original in zip(self.campos, self.originales):
            c.storage = original
        shutil.rmtree(self.carpeta, ignore_errors=True)

    @classmethod
    def setUpTestData(cls):
        hoy = timezone.localdate()
        cls.hoy = hoy
        cls.A = Comunidad.objects.create(nombre='Comunidad Alfa', direccion='A 1', comuna='Santiago')
        cls.B = Comunidad.objects.create(nombre='Comunidad Beta', direccion='B 2', comuna='Ñuñoa')
        cls.a101 = Unidad.objects.create(comunidad=cls.A, identificador='101')
        cls.a102 = Unidad.objects.create(comunidad=cls.A, identificador='102')
        cls.b1 = Unidad.objects.create(comunidad=cls.B, identificador='1')

        cls.ana = Residente.objects.create(nombres='Ana', apellidos='Pérez', correo='ana@example.com')
        RelacionUnidad.objects.create(residente=cls.ana, unidad=cls.a101, tipo='arrendatario', fecha_inicio=hoy)
        cls.ana.usuario = Usuario.objects.create_user('ana', password=CLAVE)
        cls.ana.save()
        cls.luis = Residente.objects.create(nombres='Luis', apellidos='Soto', correo='luis@example.com')
        RelacionUnidad.objects.create(residente=cls.luis, unidad=cls.a102, tipo='propietario', fecha_inicio=hoy)
        cls.luis.usuario = Usuario.objects.create_user('luis', password=CLAVE)
        cls.luis.save()

        cls.admin_a = usuario_con_rol('admin_a', 'admin_comunidad', cls.A)
        cls.comite_a = usuario_con_rol('comite_a', 'comite', cls.A)

        cls.inc_luis = Incidencia.objects.create(titulo='Filtración baño Luis', comunidad=cls.A, unidad=cls.a102,
                                                 ubicacion='Baño', categoria='agua', descripcion='d',
                                                 residente=cls.luis, origen='residente')
        cls.inc_b = Incidencia.objects.create(titulo='Incidencia Beta', comunidad=cls.B, ubicacion='x',
                                              categoria='agua', descripcion='d')
        plan = PlanMantencion.objects.create(nombre='Ascensores', comunidad=cls.A, instalacion='Ascensor',
                                             categoria='otra', fecha_inicio=hoy)
        Mantencion.objects.create(plan=plan, fecha_programada=hoy + timedelta(days=3), estado='programada',
                                  costo=99000)
        cls.todos = publicar('Corte de agua', [cls.A])
        cls.propietarios = publicar('Asamblea de propietarios', [cls.A], publico='propietarios')
        cls.beta = publicar('Aviso Beta', [cls.B])
        cls.solo_correo = publicar('Solo por correo', [cls.A], canal_portal=False, canal_correo=True)
        cat = CategoriaFinanciera.objects.get(nombre='Seguridad')
        Movimiento.objects.create(comunidad=cls.A, tipo='egreso', categoria=cat, descripcion='Guardias',
                                  monto=777000, fecha=hoy)
        Movimiento.objects.create(comunidad=cls.A, tipo='egreso',
                                  categoria=CategoriaFinanciera.objects.get(nombre='Remuneraciones'),
                                  descripcion='Sueldo conserje', monto=650000, fecha=hoy)

    def doc(self, nombre, visibilidad, comunidad=None, estado='vigente'):
        d = Documento.objects.create(nombre=nombre, categoria='otro', comunidad=comunidad, visibilidad=visibilidad,
                                     estado=estado)
        VersionDocumento.objects.create(documento=d, numero=1, archivo=ContentFile(b'%PDF-1.4 x', name='r.pdf'),
                                        nombre_original='r.pdf', tamano=10)
        return d

    def entrar(self, usuario):
        self.client.force_login(usuario)


class EncierroTests(Base):
    def test_residente_no_sale_de_su_portal(self):
        self.entrar(self.ana.usuario)
        for ruta in ('/gestion/', '/gestion/finanzas/', '/gestion/residentes/', '/comite/', '/portal/'):
            respuesta = self.client.get(ruta)
            self.assertRedirects(respuesta, reverse('portal_residente:inicio'), fetch_redirect_response=False,
                                 msg_prefix=ruta)

    def test_comite_no_entra_a_gestion_ni_finanzas(self):
        self.entrar(self.comite_a)
        self.assertRedirects(self.client.get('/gestion/finanzas/'), reverse('portal_comite:inicio'),
                             fetch_redirect_response=False)
        self.assertRedirects(self.client.get('/mi-comunidad/'), reverse('portal_comite:inicio'),
                             fetch_redirect_response=False)

    def test_equipo_interno_no_entra_a_los_portales(self):
        self.entrar(self.admin_a)
        self.assertRedirects(self.client.get('/mi-comunidad/'), reverse('servicios:dashboard_vita'),
                             fetch_redirect_response=False)
        self.assertRedirects(self.client.get('/comite/'), reverse('servicios:dashboard_vita'),
                             fetch_redirect_response=False)

    def test_residente_inactivo(self):
        Residente.objects.filter(pk=self.ana.pk).update(estado='inactivo')
        self.entrar(self.ana.usuario)
        self.assertEqual(self.client.get(reverse('portal_residente:inicio')).status_code, 403)


class ResidenteTests(Base):
    def test_comunicados_segun_destinatarios(self):
        self.entrar(self.ana.usuario)
        respuesta = self.client.get(reverse('portal_residente:comunicados'))
        self.assertContains(respuesta, 'Corte de agua')
        for ajeno in ('Asamblea de propietarios', 'Aviso Beta', 'Solo por correo'):
            self.assertNotContains(respuesta, ajeno)
        self.assertEqual(self.client.get(reverse('portal_residente:comunicado', args=[self.beta.pk])).status_code, 404)
        self.entrar(self.luis.usuario)
        self.assertContains(self.client.get(reverse('portal_residente:comunicados')), 'Asamblea de propietarios')

    def test_solo_ve_sus_incidencias(self):
        self.entrar(self.ana.usuario)
        self.assertNotContains(self.client.get(reverse('portal_residente:incidencias')), 'Filtración baño Luis')
        self.assertEqual(self.client.get(reverse('portal_residente:incidencia', args=[self.inc_luis.pk])).status_code,
                         404)

    def test_reportar_con_foto(self):
        self.entrar(self.ana.usuario)
        respuesta = self.client.post(reverse('portal_residente:reportar'), {
            'unidad': self.a101.pk, 'categoria': 'electricidad', 'titulo': 'Luz del pasillo',
            'ubicacion': 'Pasillo piso 1', 'descripcion': 'No enciende',
            'fotos': SimpleUploadedFile('f.png', PNG, content_type='image/png')})
        inc = Incidencia.objects.get(titulo='Luz del pasillo')
        self.assertRedirects(respuesta, reverse('portal_residente:incidencia', args=[inc.pk]))
        self.assertEqual((inc.comunidad, inc.residente, inc.origen, inc.estado), (self.A, self.ana, 'residente',
                                                                                  'reportada'))
        foto = inc.fotos.get()
        self.assertEqual(self.client.get(reverse('portal_residente:foto', args=[inc.pk, foto.pk])).status_code, 200)
        self.entrar(self.luis.usuario)
        self.assertEqual(self.client.get(reverse('portal_residente:foto', args=[inc.pk, foto.pk])).status_code, 404)
        # El equipo la ve en su módulo con origen residente.
        self.entrar(self.admin_a)
        self.assertContains(self.client.get(reverse('incidencias:detalle', args=[inc.pk])), 'Luz del pasillo')

    def test_no_reporta_en_unidad_ajena(self):
        self.entrar(self.ana.usuario)
        respuesta = self.client.post(reverse('portal_residente:reportar'), {
            'unidad': self.b1.pk, 'categoria': 'agua', 'titulo': 'X', 'ubicacion': 'Y', 'descripcion': 'Z'})
        self.assertEqual(respuesta.status_code, 200)
        self.assertFalse(Incidencia.objects.filter(titulo='X').exists())

    def test_documentos_solo_publicados_para_residentes(self):
        visible = self.doc('Reglamento interno', 'residentes', self.A)
        self.doc('Acta del comité', 'comite', self.A)
        self.doc('Contrato interno', 'interno', self.A)
        self.doc('Reglamento Beta', 'residentes', self.B)
        self.doc('Borrador', 'residentes', self.A, estado='pendiente')
        self.entrar(self.ana.usuario)
        respuesta = self.client.get(reverse('portal_residente:documentos'))
        self.assertContains(respuesta, 'Reglamento interno')
        for oculto in ('Acta del comité', 'Contrato interno', 'Reglamento Beta', 'Borrador'):
            self.assertNotContains(respuesta, oculto)
        self.assertEqual(self.client.get(reverse('portal_residente:documento', args=[visible.pk])).status_code, 200)
        oculto = Documento.objects.get(nombre='Contrato interno')
        self.assertEqual(self.client.get(reverse('portal_residente:documento', args=[oculto.pk])).status_code, 404)

    def test_preferencia_de_correo(self):
        self.entrar(self.ana.usuario)
        self.client.post(reverse('portal_residente:perfil'), {'correo': 'ana@example.com', 'telefono': '9'})
        self.ana.refresh_from_db()
        self.assertFalse(self.ana.recibe_correos)
        normal = publicar('Normal', [self.A], canal_correo=True)
        crear_envios(normal)
        self.assertEqual(normal.envios.get(residente=self.ana).estado, EnvioComunicado.Estado.OMITIDO)
        urgente = publicar('Urgente', [self.A], canal_correo=True, prioridad='urgente')
        crear_envios(urgente)
        self.assertEqual(urgente.envios.get(residente=self.ana).estado, EnvioComunicado.Estado.PENDIENTE)

    def test_cambiar_clave(self):
        self.entrar(self.ana.usuario)
        respuesta = self.client.post(reverse('portal_residente:clave'), {
            'old_password': CLAVE, 'new_password1': 'Otra-clave-segura-2026', 'new_password2': 'Otra-clave-segura-2026'})
        self.assertRedirects(respuesta, reverse('portal_residente:clave_lista'))


class ComiteTests(Base):
    def test_inicio_y_secciones_por_defecto(self):
        self.entrar(self.comite_a)
        respuesta = self.client.get(reverse('portal_comite:inicio'))
        self.assertContains(respuesta, 'Corte de agua')
        self.assertContains(respuesta, 'Asamblea de propietarios')  # el comité ve todos los de su comunidad
        self.assertNotContains(respuesta, 'Aviso Beta')
        self.assertNotContains(respuesta, 'Finanzas')

    def test_incidencias_sin_datos_personales(self):
        self.entrar(self.comite_a)
        respuesta = self.client.get(reverse('portal_comite:incidencias'))
        self.assertContains(respuesta, 'Filtración baño Luis')
        self.assertNotContains(respuesta, 'unidad 102')
        self.assertNotContains(respuesta, 'Luis Soto')
        self.assertNotIn('Responsable', [c for c, _ in respuesta.context['r'].columnas])
        self.assertNotContains(respuesta, 'Incidencia Beta')

    def test_costos_y_finanzas_solo_si_se_habilitan(self):
        self.entrar(self.comite_a)
        respuesta = self.client.get(reverse('portal_comite:mantenciones'))
        self.assertNotIn('Costo', [c for c, _ in respuesta.context['r'].columnas])
        informe = self.client.get(reverse('portal_comite:informe'), {'periodo': f'{self.hoy:%Y-%m}'})
        self.assertNotIn('finanzas', informe.context['secciones'])
        self.assertNotContains(informe, '777.000')
        PermisoComite.objects.create(comunidad=self.A, finanzas=True)
        informe = self.client.get(reverse('portal_comite:informe'), {'periodo': f'{self.hoy:%Y-%m}'})
        self.assertContains(informe, '777.000')
        self.assertNotContains(informe, '650.000')  # nunca remuneraciones

    def test_seccion_deshabilitada(self):
        PermisoComite.objects.create(comunidad=self.A, incidencias=False, documentos=False)
        self.entrar(self.comite_a)
        self.assertEqual(self.client.get(reverse('portal_comite:incidencias')).status_code, 403)
        self.assertEqual(self.client.get(reverse('portal_comite:documentos')).status_code, 403)

    def test_documentos_del_comite_y_comunidad_ajena(self):
        self.doc('Acta del comité', 'comite', self.A)
        self.doc('Contrato interno', 'interno', self.A)
        self.doc('Acta Beta', 'comite', self.B)
        self.entrar(self.comite_a)
        respuesta = self.client.get(reverse('portal_comite:documentos'), {'comunidad': self.B.pk})
        self.assertEqual(respuesta.context['comunidad'], self.A)  # se ignora la comunidad ajena
        self.assertContains(respuesta, 'Acta del comité')
        self.assertNotContains(respuesta, 'Contrato interno')
        self.assertNotContains(respuesta, 'Acta Beta')

    def test_informe_imprimible_queda_registrado(self):
        self.entrar(self.comite_a)
        respuesta = self.client.get(reverse('portal_comite:informe'), {'formato': 'pdf'})
        self.assertContains(respuesta, 'window.print')
        from informes.models import RegistroInforme
        self.assertTrue(RegistroInforme.objects.filter(usuario=self.comite_a, formato='pdf').exists())


class GestionTests(Base):
    def test_crear_y_quitar_acceso_residente(self):
        maria = Residente.objects.create(nombres='María', apellidos='Rojas', correo='maria@example.com')
        RelacionUnidad.objects.create(residente=maria, unidad=self.a101, tipo='propietario', fecha_inicio=self.hoy)
        self.entrar(self.admin_a)
        self.client.post(reverse('portales:crear_acceso_residente', args=[maria.pk]), {
            'usuario': 'maria', 'clave': 'Clave-segura-2026', 'clave2': 'Clave-segura-2026'})
        maria.refresh_from_db()
        self.assertEqual(maria.usuario.username, 'maria')
        self.assertFalse(maria.usuario.is_staff)
        self.client.post(reverse('portales:quitar_acceso_residente', args=[maria.pk]))
        maria.refresh_from_db()
        self.assertIsNone(maria.usuario)
        self.assertFalse(Usuario.objects.get(username='maria').is_active)

    def test_no_da_acceso_a_residente_de_otra_comunidad(self):
        pedro = Residente.objects.create(nombres='Pedro', apellidos='B')
        RelacionUnidad.objects.create(residente=pedro, unidad=self.b1, tipo='propietario', fecha_inicio=self.hoy)
        self.entrar(self.admin_a)
        respuesta = self.client.post(reverse('portales:crear_acceso_residente', args=[pedro.pk]), {
            'usuario': 'pedro', 'clave': 'Clave-segura-2026', 'clave2': 'Clave-segura-2026'})
        self.assertEqual(respuesta.status_code, 404)

    def test_permisos_del_comite(self):
        self.entrar(self.admin_a)
        respuesta = self.client.get(reverse('portales:comite'))
        self.assertContains(respuesta, 'comite_a')
        self.assertNotContains(respuesta, 'Comunidad Beta')
        self.client.post(reverse('portales:comite'), {'comunidad': self.A.pk, f'c{self.A.pk}-comunicados': 'on',
                                                      f'c{self.A.pk}-finanzas': 'on'})
        permisos = PermisoComite.objects.get(comunidad=self.A)
        self.assertEqual(permisos.habilitadas(), ['comunicados', 'finanzas'])
        self.assertEqual(self.client.post(reverse('portales:comite'), {'comunidad': self.B.pk}).status_code, 404)
