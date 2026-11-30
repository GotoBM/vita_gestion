import shutil
import tempfile
from datetime import timedelta

from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.core.files.storage import FileSystemStorage
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from comunidades.models import Comunidad
from mantenciones.models import ArchivoMantencion, Mantencion, PlanMantencion
from operaciones.models import Tarea
from .models import CategoriaProveedor, DocumentoProveedor, Proveedor, formatear_rut, validar_rut

Usuario = get_user_model()
CLAVE = 'test-pass-12345'
RUT_OK = '76.086.428-5'
RUT_OK_2 = '11.111.111-1'


class RutTests(TestCase):
    def test_ruts_validos_e_invalidos(self):
        for rut in ['76.086.428-5', '76086428-5', '11111111-1', '12.345.678-5', '10.000.013-k']:
            validar_rut(rut)
        for rut in ['76.086.428-4', '123', 'abc', '12.345.678-K']:
            with self.assertRaises(ValidationError, msg=rut):
                validar_rut(rut)

    def test_formato(self):
        self.assertEqual(formatear_rut('76086428-5'), '76.086.428-5')


class Base(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.admin = Usuario.objects.create_superuser('admin_pv', 'a@example.com', CLAVE)
        cls.comunidad = Comunidad.objects.create(nombre='Parque Central', direccion='Av. 1', comuna='Santiago')
        cls.otra = Comunidad.objects.create(nombre='Los Aromos', direccion='Av. 2', comuna='Ñuñoa')
        cls.cat = CategoriaProveedor.objects.get(nombre='Ascensores')
        cls.proveedor = Proveedor.objects.create(rut=RUT_OK, nombre='Ascensores del Sur Ltda.', contacto='Rosa')
        cls.proveedor.categorias.add(cls.cat)
        cls.proveedor.comunidades.add(cls.comunidad)
        cls.ajeno = Proveedor.objects.create(rut=RUT_OK_2, nombre='Otra Empresa SpA')

    def datos(self, **cambios):
        d = {'tipo': 'empresa', 'rut': '12.345.678-5', 'nombre': 'Gasfitería Rápida',
             'nombre_fantasia': '', 'contacto': 'Pedro', 'correo': 'pedro@example.com', 'telefono': '+56911111111',
             'direccion': '', 'categorias': [self.cat.pk], 'comunidades': [self.comunidad.pk], 'observaciones': ''}
        d.update(cambios)
        return d


class PanelTests(Base):
    def setUp(self):
        self.client.login(username='admin_pv', password=CLAVE)

    def test_categorias_iniciales_existen(self):
        self.assertTrue(CategoriaProveedor.objects.filter(nombre='Gasfitería').exists())

    def test_crear_normaliza_rut_y_rechaza_duplicado(self):
        r = self.client.post(reverse('proveedores:crear'), self.datos(rut='12.345.678-5'))
        p = Proveedor.objects.get(nombre='Gasfitería Rápida')
        self.assertEqual(p.rut, '12345678-5')
        self.assertRedirects(r, reverse('proveedores:detalle', args=[p.pk]) + '?tab=general')
        r = self.client.post(reverse('proveedores:crear'), self.datos(rut='12345678-5', nombre='Copia'))
        self.assertContains(r, 'Ya existe un proveedor con este RUT')

    def test_rut_invalido(self):
        r = self.client.post(reverse('proveedores:crear'), self.datos(rut='12.345.678-0'))
        self.assertContains(r, 'dígito verificador')

    def test_lista_tarjetas_y_filtros(self):
        r = self.client.get(reverse('proveedores:lista'), {'categoria': self.cat.pk})
        self.assertContains(r, 'Ascensores del Sur Ltda.')
        self.assertNotContains(r, 'Otra Empresa SpA')

    def test_pestanas(self):
        for tab in ['general', 'servicios', 'trabajos', 'documentos', 'evaluacion']:
            r = self.client.get(reverse('proveedores:detalle', args=[self.proveedor.pk]), {'tab': tab})
            self.assertEqual(r.status_code, 200, tab)

    def test_desactivar_conserva_historial_y_bloquea_portal(self):
        usuario = Usuario.objects.create_user('ascensores', password=CLAVE)
        self.proveedor.usuario = usuario
        self.proveedor.save()
        Tarea.objects.create(titulo='T', comunidad=self.comunidad, tipo_responsable='externo', proveedor=self.proveedor)
        url = reverse('proveedores:cambiar_estado', args=[self.proveedor.pk])
        self.client.post(url, {'motivo': ''})
        self.proveedor.refresh_from_db()
        self.assertTrue(self.proveedor.activo)  # sin motivo no se desactiva
        self.client.post(url, {'motivo': 'Contrato terminado'})
        self.proveedor.refresh_from_db()
        usuario.refresh_from_db()
        self.assertFalse(self.proveedor.activo)
        self.assertFalse(usuario.is_active)
        self.assertEqual(self.proveedor.tareas.count(), 1)
        # no aparece al asignar trabajo nuevo
        r = self.client.get(reverse('operaciones:crear'))
        self.assertNotContains(r, 'Ascensores del Sur Ltda.')
        self.client.post(url)
        usuario.refresh_from_db()
        self.assertTrue(usuario.is_active)

    def test_evaluacion_y_promedio(self):
        url = reverse('proveedores:evaluar', args=[self.proveedor.pk])
        self.client.post(url, {'cumplimiento': 4, 'calidad': 5, 'trabajo': 'Mantención mensual'})
        self.client.post(url, {'cumplimiento': 2, 'calidad': 3})
        self.assertEqual(self.proveedor.nota, 3.5)
        self.client.post(url, {'cumplimiento': 9, 'calidad': 1})
        self.assertEqual(self.proveedor.evaluaciones.count(), 2)

    def test_crear_acceso_valida_clave(self):
        url = reverse('proveedores:crear_acceso', args=[self.proveedor.pk])
        self.client.post(url, {'usuario': 'ascensores', 'clave': '123', 'clave2': '123'})
        self.proveedor.refresh_from_db()
        self.assertIsNone(self.proveedor.usuario)
        self.client.post(url, {'usuario': 'ascensores', 'clave': 'Montaña-Azul-2026', 'clave2': 'Montaña-Azul-2026'})
        self.proveedor.refresh_from_db()
        self.assertEqual(self.proveedor.usuario.username, 'ascensores')
        self.assertFalse(self.proveedor.usuario.is_staff)
        self.assertFalse(self.proveedor.usuario.user_permissions.exists())

    def test_tarea_con_proveedor_registrado(self):
        self.client.post(reverse('operaciones:crear'), {
            'titulo': 'Revisar ascensor', 'comunidad': self.comunidad.pk, 'categoria': 'reparacion',
            'prioridad': 'alta', 'tipo_responsable': 'externo', 'responsable': '', 'proveedor': self.proveedor.pk,
            'proveedor_externo': '', 'fecha_inicio': '', 'fecha_limite': '', 'descripcion': ''})
        t = Tarea.objects.get()
        self.assertEqual(t.proveedor, self.proveedor)
        self.assertEqual(t.responsable_nombre, 'Ascensores del Sur Ltda.')


class DocumentosTests(Base):
    def setUp(self):
        self.carpeta = tempfile.mkdtemp()
        self.campo = DocumentoProveedor._meta.get_field('archivo')
        self.original = self.campo.storage
        self.campo.storage = FileSystemStorage(location=self.carpeta)
        self.client.login(username='admin_pv', password=CLAVE)

    def tearDown(self):
        self.campo.storage = self.original
        shutil.rmtree(self.carpeta, ignore_errors=True)

    def test_subir_documento_y_vencimiento(self):
        hoy = timezone.localdate()
        pdf = SimpleUploadedFile('contrato.pdf', b'%PDF-1.4 x', content_type='application/pdf')
        self.client.post(reverse('proveedores:subir_documento', args=[self.proveedor.pk]), {
            'tipo': 'contrato', 'descripcion': 'Contrato 2026', 'archivo': pdf,
            'vence': (hoy + timedelta(days=10)).isoformat()})
        doc = DocumentoProveedor.objects.get()
        self.assertEqual(doc.estado_vencimiento, 'por_vencer')
        r = self.client.get(reverse('proveedores:documento', args=[self.proveedor.pk, doc.pk]))
        self.assertEqual(r['Content-Type'], 'application/pdf')
        falso = SimpleUploadedFile('x.pdf', b'MZ', content_type='application/pdf')
        self.client.post(reverse('proveedores:subir_documento', args=[self.proveedor.pk]),
                         {'tipo': 'otro', 'descripcion': 'x', 'archivo': falso})
        self.assertEqual(DocumentoProveedor.objects.count(), 1)


class PortalTests(Base):
    def setUp(self):
        self.usuario = Usuario.objects.create_user('portal_asc', password=CLAVE)
        self.proveedor.usuario = self.usuario
        self.proveedor.save()
        hoy = timezone.localdate()
        self.mia = Tarea.objects.create(titulo='Cambiar cable', comunidad=self.comunidad, tipo_responsable='externo',
                                        proveedor=self.proveedor, requiere_revision=True)
        self.ajena = Tarea.objects.create(titulo='Trabajo ajeno', comunidad=self.otra, tipo_responsable='externo',
                                          proveedor=self.ajeno)
        plan = PlanMantencion.objects.create(nombre='Mantención ascensor', comunidad=self.comunidad, instalacion='A',
                                             categoria='ascensores', fecha_inicio=hoy, proveedor_registrado=self.proveedor)
        self.mant = Mantencion.objects.create(plan=plan, fecha_programada=hoy, estado='programada',
                                              proveedor_registrado=self.proveedor)
        self.sin_confirmar = Mantencion.objects.create(plan=plan, fecha_programada=hoy + timedelta(days=30),
                                                       estado='por_confirmar', proveedor_registrado=self.proveedor)
        self.client.login(username='portal_asc', password=CLAVE)

    def test_login_lleva_al_portal_y_no_puede_salir_de_el(self):
        for ruta in ['/gestion/', '/gestion/residentes/', '/gestion/proveedores/', '/admin/', '/catalogo/', '/']:
            r = self.client.get(ruta)
            self.assertRedirects(r, reverse('portal:inicio'), fetch_redirect_response=False, msg_prefix=ruta)

    def test_solo_ve_lo_propio(self):
        r = self.client.get(reverse('portal:inicio'))
        self.assertContains(r, 'Cambiar cable')
        self.assertContains(r, 'Mantención ascensor')
        self.assertNotContains(r, 'Trabajo ajeno')
        self.assertEqual(self.client.get(reverse('portal:tarea', args=[self.ajena.pk])).status_code, 404)
        # una fecha "por confirmar" no se muestra ni se puede abrir
        self.assertEqual(self.client.get(reverse('portal:mantencion', args=[self.sin_confirmar.pk])).status_code, 404)

    def test_terminar_tarea_con_revision_queda_en_revision(self):
        self.client.post(reverse('portal:tarea_estado', args=[self.mia.pk]), {'estado': 'en_proceso'})
        self.client.post(reverse('portal:tarea_estado', args=[self.mia.pk]), {'estado': 'completada'})
        self.mia.refresh_from_db()
        self.assertEqual(self.mia.estado, 'en_revision')
        # no puede cancelar
        self.client.post(reverse('portal:tarea_estado', args=[self.mia.pk]), {'estado': 'cancelada'})
        self.mia.refresh_from_db()
        self.assertEqual(self.mia.estado, 'en_revision')

    def test_comentar(self):
        self.client.post(reverse('portal:tarea_comentar', args=[self.mia.pk]), {'texto': 'Voy el lunes'})
        self.assertEqual(self.mia.comentarios.get().autor, self.usuario)

    def test_mantencion_ejecucion_queda_en_revision(self):
        self.client.post(reverse('portal:mantencion_iniciar', args=[self.mant.pk]))
        self.client.post(reverse('portal:mantencion_ejecucion', args=[self.mant.pk]), {
            'fecha_ejecucion': timezone.localdate().isoformat(), 'tecnico': 'Luis', 'costo': '',
            'observaciones': 'Todo en orden'})
        self.mant.refresh_from_db()
        self.assertEqual(self.mant.estado, 'en_revision')

    def test_subir_evidencia(self):
        carpeta = tempfile.mkdtemp()
        campo = ArchivoMantencion._meta.get_field('archivo')
        original, campo.storage = campo.storage, FileSystemStorage(location=carpeta)
        try:
            png = SimpleUploadedFile('f.png', b'\x89PNG\r\n\x1a\n' + b'\x00' * 20, content_type='image/png')
            self.client.post(reverse('portal:mantencion_archivos', args=[self.mant.pk]),
                             {'tipo': 'foto', 'descripcion': 'Antes', 'archivos': [png]})
            a = ArchivoMantencion.objects.get()
            self.assertEqual(a.subido_por, self.usuario)
            self.assertEqual(self.client.get(reverse('portal:mantencion_archivo', args=[self.mant.pk, a.pk])).status_code, 200)
        finally:
            campo.storage = original
            shutil.rmtree(carpeta, ignore_errors=True)

    def test_personal_interno_no_entra_al_portal(self):
        self.client.login(username='admin_pv', password=CLAVE)
        r = self.client.get(reverse('portal:inicio'))
        self.assertRedirects(r, reverse('servicios:dashboard_vita'), fetch_redirect_response=False)

    def test_proveedor_inactivo_no_ve_trabajos(self):
        self.proveedor.estado = 'inactivo'
        self.proveedor.save()
        self.assertEqual(self.client.get(reverse('portal:inicio')).status_code, 404)
