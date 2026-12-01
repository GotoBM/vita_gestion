import io
import shutil
import tempfile
import zipfile
from datetime import timedelta

from django.contrib.auth import get_user_model
from django.core.files.storage import FileSystemStorage
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from accesos.models import PerfilUsuario
from comunidades.models import Comunidad
from .models import Documento, VersionDocumento

Usuario = get_user_model()
CLAVE = 'test-pass-12345'


def usuario_con_rol(username, rol, *comunidades):
    u = Usuario.objects.create_user(username, password=CLAVE)
    perfil = PerfilUsuario.objects.create(usuario=u, rol=rol)
    perfil.comunidades.set(comunidades)
    return u


def pdf(nombre='acta.pdf', contenido=b'%PDF-1.4 contenido'):
    return SimpleUploadedFile(nombre, contenido, content_type='application/pdf')


def office(nombre, parte, macro=False):
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, 'w') as zf:
        zf.writestr('[Content_Types].xml', '<Types/>')
        zf.writestr(parte, '<x/>')
        if macro:
            zf.writestr('word/vbaProject.bin', 'x')
    return SimpleUploadedFile(nombre, buffer.getvalue())


class Base(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.A = Comunidad.objects.create(nombre='Comunidad Alfa', direccion='A 1', comuna='Santiago')
        cls.B = Comunidad.objects.create(nombre='Comunidad Beta', direccion='B 2', comuna='Ñuñoa')
        cls.general = usuario_con_rol('general', 'admin_general')
        cls.admin_a = usuario_con_rol('admin_a', 'admin_comunidad', cls.A)
        cls.adminvo_a = usuario_con_rol('adminvo_a', 'administrativo', cls.A)
        cls.oper_a = usuario_con_rol('oper_a', 'operativo', cls.A)

    def setUp(self):
        self.carpeta = tempfile.mkdtemp()
        self.campo = VersionDocumento._meta.get_field('archivo')
        self.original = self.campo.storage
        self.campo.storage = FileSystemStorage(location=self.carpeta)

    def tearDown(self):
        self.campo.storage = self.original
        shutil.rmtree(self.carpeta, ignore_errors=True)

    def subir(self, usuario, archivos, **datos):
        self.client.force_login(usuario)
        payload = {'comunidad': self.A.pk, 'categoria': 'otro', 'nombre': '', 'descripcion': '', 'etiquetas': '',
                   'vence': '', 'aviso_dias': 30, 'visibilidad': 'interno', 'responsable': '', 'archivos': archivos}
        payload.update(datos)
        return self.client.post(reverse('documentos:subir'), payload)

    def crear_doc(self, comunidad, usuario=None, **campos):
        doc = Documento.objects.create(nombre=campos.pop('nombre', 'Doc'), categoria=campos.pop('categoria', 'otro'),
                                       comunidad=comunidad, creado_por=usuario, **campos)
        v = VersionDocumento(documento=doc, numero=1, nombre_original='doc.pdf', subida_por=usuario)
        v.archivo.save('doc.pdf', pdf(), save=False)
        v.save()
        return doc


class CargaTests(Base):
    def test_subir_un_pdf_usa_nombre_del_archivo_y_crea_version(self):
        r = self.subir(self.adminvo_a, [pdf('Reglamento interno.pdf')], etiquetas='reglamento, reglamento , 2026')
        doc = Documento.objects.get()
        self.assertRedirects(r, reverse('documentos:detalle', args=[doc.pk]))
        self.assertEqual(doc.nombre, 'Reglamento interno')
        self.assertEqual(doc.estado, 'vigente')
        self.assertEqual(doc.etiquetas, 'reglamento, 2026')
        self.assertEqual(doc.responsable, self.adminvo_a)
        v = doc.versiones.get()
        self.assertEqual((v.numero, v.nombre_original), (1, 'Reglamento interno.pdf'))
        self.assertRegex(v.archivo.name, r'^documentos/\d{4}/\d{2}/[0-9a-f]{32}\.pdf$')

    def test_carga_multiple(self):
        archivos = [pdf('uno.pdf'), office('dos.docx', 'word/document.xml'), office('tres.xlsx', 'xl/workbook.xml')]
        r = self.subir(self.adminvo_a, archivos, nombre='ignorado')
        self.assertEqual(r.status_code, 302)
        self.assertEqual(sorted(Documento.objects.values_list('nombre', flat=True)), ['dos', 'tres', 'uno'])

    def test_rechaza_archivos_falsos_y_macros(self):
        casos = [
            SimpleUploadedFile('falso.pdf', b'MZ ejecutable'),
            SimpleUploadedFile('script.exe', b'MZ'),
            office('falso.docx', 'xl/workbook.xml'),
            office('macro.docx', 'word/document.xml', macro=True),
            SimpleUploadedFile('roto.xlsx', b'PK\x03\x04 no es zip'),
        ]
        for archivo in casos:
            with self.subTest(archivo=archivo.name):
                r = self.subir(self.adminvo_a, [archivo])
                self.assertEqual(r.status_code, 200)
                self.assertTrue(r.context['form'].errors.get('archivos'))
        self.assertFalse(Documento.objects.exists())

    def test_rechaza_archivo_grande(self):
        grande = pdf('grande.pdf', b'%PDF-' + b'0' * (10 * 1024 * 1024))
        r = self.subir(self.adminvo_a, [grande])
        self.assertIn('10 MB', str(r.context['form'].errors['archivos']))

    def test_no_global_no_carga_en_biblioteca_general_ni_en_otra_comunidad(self):
        r = self.subir(self.admin_a, [pdf()], comunidad='')
        self.assertTrue(r.context['form'].errors.get('comunidad'))
        r = self.subir(self.admin_a, [pdf()], comunidad=self.B.pk)
        self.assertTrue(r.context['form'].errors.get('comunidad'))
        self.assertFalse(Documento.objects.exists())

    def test_global_carga_en_biblioteca_general(self):
        self.subir(self.general, [pdf()], comunidad='')
        self.assertIsNone(Documento.objects.get().comunidad)

    def test_operativo_no_puede_subir_ni_ver_biblioteca(self):
        self.client.force_login(self.oper_a)
        self.assertEqual(self.client.get(reverse('documentos:subir')).status_code, 403)
        self.assertEqual(self.client.get(reverse('documentos:lista')).status_code, 403)


class AprobacionTests(Base):
    def test_categoria_legal_queda_pendiente_si_lo_sube_administrativo(self):
        self.subir(self.adminvo_a, [pdf()], categoria='legal')
        doc = Documento.objects.get()
        self.assertEqual(doc.estado, 'pendiente')
        self.client.force_login(self.adminvo_a)
        self.assertEqual(self.client.post(reverse('documentos:aprobar', args=[doc.pk])).status_code, 403)

        self.client.force_login(self.admin_a)
        self.client.post(reverse('documentos:aprobar', args=[doc.pk]))
        doc.refresh_from_db()
        self.assertEqual((doc.estado, doc.aprobado_por), ('vigente', self.admin_a))

    def test_aprobador_lo_deja_vigente_al_subir(self):
        self.subir(self.admin_a, [pdf()], categoria='financiero')
        doc = Documento.objects.get()
        self.assertEqual((doc.estado, doc.aprobado_por), ('vigente', self.admin_a))

    def test_rechazo_y_nueva_version_vuelve_a_pendiente(self):
        self.subir(self.adminvo_a, [pdf()], categoria='legal')
        doc = Documento.objects.get()
        self.client.force_login(self.admin_a)
        self.client.post(reverse('documentos:rechazar', args=[doc.pk]), {'motivo': 'Falta la firma'})
        doc.refresh_from_db()
        self.assertEqual((doc.estado, doc.motivo_rechazo), ('rechazado', 'Falta la firma'))

        self.client.force_login(self.adminvo_a)
        self.client.post(reverse('documentos:nueva_version', args=[doc.pk]), {'archivo': pdf('firmado.pdf'), 'nota': 'Con firma'})
        doc.refresh_from_db()
        self.assertEqual((doc.estado, doc.motivo_rechazo), ('pendiente', ''))
        self.assertEqual(doc.versiones.count(), 2)

    def test_nueva_version_de_documento_aprobado_requiere_nueva_aprobacion(self):
        doc = self.crear_doc(self.A, categoria='legal', estado='vigente', aprobado_por=self.admin_a)
        self.client.force_login(self.adminvo_a)
        self.client.post(reverse('documentos:nueva_version', args=[doc.pk]), {'archivo': pdf(), 'nota': ''})
        doc.refresh_from_db()
        self.assertEqual(doc.estado, 'pendiente')
        self.assertIsNone(doc.aprobado_por)


class VersionesTests(Base):
    def test_restaurar_crea_version_nueva_con_contenido_anterior(self):
        doc = self.crear_doc(self.A)
        self.client.force_login(self.adminvo_a)
        self.client.post(reverse('documentos:nueva_version', args=[doc.pk]),
                         {'archivo': pdf('v2.pdf', b'%PDF-version dos'), 'nota': 'Corrección'})
        v1 = doc.versiones.get(numero=1)
        self.client.post(reverse('documentos:restaurar', args=[doc.pk, v1.pk]))
        versiones = list(doc.versiones.order_by('numero'))
        self.assertEqual([v.numero for v in versiones], [1, 2, 3])
        self.assertEqual(versiones[2].nota, 'Restaurada desde la versión 1')
        with versiones[2].archivo.open('rb') as f:
            self.assertEqual(f.read(), b'%PDF-1.4 contenido')
        self.assertTrue(doc.historial.filter(accion__startswith='Restauró la versión 1').exists())

    def test_descarga_y_previsualizacion(self):
        doc = self.crear_doc(self.A)
        v = doc.versiones.get()
        self.client.force_login(self.adminvo_a)
        r = self.client.get(reverse('documentos:archivo', args=[doc.pk, v.pk]))
        self.assertEqual(r.status_code, 200)
        self.assertTrue(r['Content-Disposition'].startswith('inline'))
        self.assertEqual(r['X-Frame-Options'], 'SAMEORIGIN')
        self.assertEqual(r['X-Content-Type-Options'], 'nosniff')
        r = self.client.get(reverse('documentos:archivo', args=[doc.pk, v.pk]) + '?descargar=1')
        self.assertTrue(r['Content-Disposition'].startswith('attachment'))
        self.assertIn('doc.pdf', r['Content-Disposition'])

    def test_archivar_y_reactivar(self):
        doc = self.crear_doc(self.A)
        self.client.force_login(self.adminvo_a)
        self.client.post(reverse('documentos:archivar', args=[doc.pk]))
        doc.refresh_from_db()
        self.assertEqual(doc.estado, 'archivado')
        r = self.client.get(reverse('documentos:lista'))
        self.assertNotContains(r, doc.codigo)
        self.client.post(reverse('documentos:archivar', args=[doc.pk]))
        doc.refresh_from_db()
        self.assertEqual(doc.estado, 'vigente')


class AlcanceTests(Base):
    def test_otra_comunidad_da_404_incluido_el_archivo(self):
        doc_b = self.crear_doc(self.B, nombre='Contrato Beta')
        v = doc_b.versiones.get()
        self.client.force_login(self.admin_a)
        for url in [reverse('documentos:detalle', args=[doc_b.pk]),
                    reverse('documentos:archivo', args=[doc_b.pk, v.pk]),
                    reverse('documentos:editar', args=[doc_b.pk])]:
            with self.subTest(url=url):
                self.assertEqual(self.client.get(url).status_code, 404)
        self.assertEqual(self.client.post(reverse('documentos:archivar', args=[doc_b.pk])).status_code, 404)
        self.assertNotContains(self.client.get(reverse('documentos:lista')), 'Contrato Beta')

    def test_version_de_otro_documento_da_404(self):
        doc_a = self.crear_doc(self.A)
        doc_b = self.crear_doc(self.B)
        self.client.force_login(self.admin_a)
        r = self.client.get(reverse('documentos:archivo', args=[doc_a.pk, doc_b.versiones.get().pk]))
        self.assertEqual(r.status_code, 404)

    def test_biblioteca_general_visible_pero_solo_global_la_modifica(self):
        doc = self.crear_doc(None, nombre='Política de privacidad')
        self.client.force_login(self.admin_a)
        self.assertContains(self.client.get(reverse('documentos:lista')), 'Política de privacidad')
        self.assertEqual(self.client.get(reverse('documentos:detalle', args=[doc.pk])).status_code, 200)
        self.assertEqual(self.client.get(reverse('documentos:editar', args=[doc.pk])).status_code, 403)
        self.client.force_login(self.general)
        self.assertEqual(self.client.get(reverse('documentos:editar', args=[doc.pk])).status_code, 200)

    def test_editar_no_permite_mover_a_otra_comunidad(self):
        doc = self.crear_doc(self.A)
        self.client.force_login(self.admin_a)
        r = self.client.post(reverse('documentos:editar', args=[doc.pk]), {
            'comunidad': self.B.pk, 'categoria': 'otro', 'nombre': 'x', 'descripcion': '', 'etiquetas': '',
            'vence': '', 'aviso_dias': 30, 'visibilidad': 'interno', 'responsable': ''})
        self.assertEqual(r.status_code, 200)
        doc.refresh_from_db()
        self.assertEqual(doc.comunidad, self.A)


class AlertasTests(Base):
    def test_indicadores_y_filtro_de_vencimiento(self):
        hoy = timezone.localdate()
        vencido = self.crear_doc(self.A, nombre='Certificado gas', vence=hoy - timedelta(days=1))
        self.crear_doc(self.A, nombre='Seguro', vence=hoy + timedelta(days=10), aviso_dias=15)
        self.crear_doc(self.A, nombre='Contrato lejano', vence=hoy + timedelta(days=100), aviso_dias=30)
        self.crear_doc(self.A, nombre='Viejo', vence=hoy - timedelta(days=5), estado='archivado')
        self.assertEqual(vencido.estado_vencimiento, 'vencido')
        self.client.force_login(self.adminvo_a)
        r = self.client.get(reverse('documentos:lista'))
        self.assertEqual(r.context['indicadores']['vencidos'], 1)
        self.assertEqual(r.context['indicadores']['por_vencer'], 1)
        r = self.client.get(reverse('documentos:lista') + '?alerta=por_vencer')
        self.assertContains(r, 'Seguro')
        self.assertNotContains(r, 'Contrato lejano')

    def test_dashboard_muestra_documentos_por_vencer(self):
        hoy = timezone.localdate()
        self.crear_doc(self.A, nombre='Certificado ascensor', vence=hoy + timedelta(days=3))
        self.crear_doc(self.B, nombre='Certificado ajeno', vence=hoy + timedelta(days=3))
        self.client.force_login(self.admin_a)
        r = self.client.get(reverse('servicios:dashboard_vita'))
        self.assertContains(r, 'Certificado ascensor')
        self.assertNotContains(r, 'Certificado ajeno')

    def test_busqueda_por_etiqueta(self):
        self.crear_doc(self.A, nombre='Acta', etiquetas='asamblea, 2026')
        self.crear_doc(self.A, nombre='Otro')
        self.client.force_login(self.adminvo_a)
        r = self.client.get(reverse('documentos:lista') + '?q=asamblea')
        self.assertContains(r, 'Acta')
        self.assertNotContains(r, '>Otro<')
