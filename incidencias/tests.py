import shutil
import tempfile

from django.contrib.auth import get_user_model
from django.core.files.storage import FileSystemStorage
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase
from django.urls import reverse

from comunidades.models import Comunidad, Unidad
from operaciones.models import Tarea
from .models import FotoIncidencia, HistorialIncidencia, Incidencia

Usuario = get_user_model()
CLAVE = 'test-pass-12345'
PNG = b'\x89PNG\r\n\x1a\n' + b'\x00' * 64


def foto(nombre='foto.png', contenido=PNG, tipo='image/png'):
    return SimpleUploadedFile(nombre, contenido, content_type=tipo)


class BaseIncidencias(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.admin = Usuario.objects.create_superuser('admin_in', 'a@example.com', CLAVE)
        cls.conserje = Usuario.objects.create_user('conserje', password=CLAVE)
        cls.comunidad = Comunidad.objects.create(nombre='Edificio Arrayán', direccion='Calle 2', comuna='Providencia')
        cls.otra = Comunidad.objects.create(nombre='Condominio Quillay', direccion='Calle 3', comuna='Maipú')
        cls.unidad_otra = Unidad.objects.create(comunidad=cls.otra, identificador='101')

    def setUp(self):
        # Las fotos se guardan en una carpeta temporal durante las pruebas.
        self.carpeta = tempfile.mkdtemp()
        self.campo = FotoIncidencia._meta.get_field('archivo')
        self.storage_original = self.campo.storage
        self.campo.storage = FileSystemStorage(location=self.carpeta)

    def tearDown(self):
        self.campo.storage = self.storage_original
        shutil.rmtree(self.carpeta, ignore_errors=True)

    def crear(self, **datos):
        valores = {'titulo': 'Filtración en sala de bombas', 'comunidad': self.comunidad,
                   'ubicacion': 'Subterráneo', 'categoria': 'agua', 'descripcion': 'Gotea agua del techo.'}
        valores.update(datos)
        return Incidencia.objects.create(**valores)

    def datos(self, **cambios):
        d = {'titulo': 'Luz quemada en hall', 'comunidad': self.comunidad.pk, 'unidad': '',
             'ubicacion': 'Hall torre A', 'categoria': 'electricidad', 'prioridad': 'media',
             'descripcion': 'No enciende.', 'fecha_reporte': '2026-11-30T10:00',
             'origen': 'administracion', 'residente': '', 'reportante_nombre': '', 'responsable': ''}
        d.update(cambios)
        return d


class CrearTests(BaseIncidencias):
    def setUp(self):
        super().setUp()
        self.client.login(username='admin_in', password=CLAVE)

    def test_requiere_login(self):
        self.client.logout()
        r = self.client.get(reverse('incidencias:lista'))
        self.assertRedirects(r, '/login/?next=/gestion/incidencias/', fetch_redirect_response=False)

    def test_crear_con_fotos(self):
        r = self.client.post(reverse('incidencias:crear'), self.datos(fotos=[foto('a.png'), foto('b.png')]))
        inc = Incidencia.objects.get()
        self.assertRedirects(r, reverse('incidencias:detalle', args=[inc.pk]))
        self.assertEqual(inc.fotos.count(), 2)
        self.assertTrue(all(f.tipo == 'antes' for f in inc.fotos.all()))
        self.assertTrue(HistorialIncidencia.objects.filter(incidencia=inc, accion__contains='2 fotografías').exists())
        # el nombre original del archivo no se conserva
        nombre = inc.fotos.first().archivo.name.rsplit('/', 1)[-1]
        self.assertRegex(nombre, r'^[0-9a-f]{32}\.png$')  # nombre aleatorio, no el original

    def test_responsable_deja_asignada(self):
        self.client.post(reverse('incidencias:crear'), self.datos(responsable=self.conserje.pk))
        self.assertEqual(Incidencia.objects.get().estado, 'asignada')

    def test_rechaza_archivo_que_no_es_imagen(self):
        falso = foto('virus.png', b'MZ esto no es una imagen')
        r = self.client.post(reverse('incidencias:crear'), self.datos(fotos=[falso]))
        self.assertContains(r, 'no es una imagen válida')
        self.assertFalse(Incidencia.objects.exists())

    def test_rechaza_extension_no_permitida(self):
        r = self.client.post(reverse('incidencias:crear'), self.datos(fotos=[foto('doc.pdf', b'%PDF-1.4')]))
        self.assertContains(r, 'solo se aceptan imágenes')

    def test_rechaza_foto_muy_grande(self):
        grande = foto('grande.png', PNG + b'\x00' * (5 * 1024 * 1024))
        r = self.client.post(reverse('incidencias:crear'), self.datos(fotos=[grande]))
        self.assertContains(r, 'supera el máximo de 5 MB')

    def test_unidad_debe_ser_de_la_comunidad(self):
        r = self.client.post(reverse('incidencias:crear'), self.datos(unidad=self.unidad_otra.pk))
        self.assertContains(r, 'no pertenece a la comunidad')

    def test_residente_requiere_quien_reporta(self):
        r = self.client.post(reverse('incidencias:crear'), self.datos(origen='residente'))
        self.assertContains(r, 'Indica qué residente reporta')

    def test_lista_filtra_por_categoria(self):
        self.crear(titulo='Filtración')
        self.crear(titulo='Robo de bicicleta', categoria='seguridad')
        r = self.client.get(reverse('incidencias:lista'), {'categoria': 'seguridad'})
        self.assertContains(r, 'Robo de bicicleta')
        self.assertNotContains(r, 'Filtración')
        self.assertEqual(r.context['indicadores']['abiertas'], 2)


class EstadoYFotosTests(BaseIncidencias):
    def test_no_procede_exige_justificacion(self):
        inc = self.crear()
        self.client.login(username='admin_in', password=CLAVE)
        url = reverse('incidencias:cambiar_estado', args=[inc.pk])
        self.client.post(url, {'estado': 'no_procede', 'justificacion': ''})
        inc.refresh_from_db()
        self.assertEqual(inc.estado, 'reportada')
        self.client.post(url, {'estado': 'no_procede', 'justificacion': 'Es responsabilidad del propietario'})
        inc.refresh_from_db()
        self.assertEqual(inc.estado, 'no_procede')

    def test_resolver_y_cerrar_registra_fechas(self):
        inc = self.crear()
        self.client.login(username='admin_in', password=CLAVE)
        url = reverse('incidencias:cambiar_estado', args=[inc.pk])
        self.client.post(url, {'estado': 'resuelta'})
        self.client.post(url, {'estado': 'cerrada'})
        inc.refresh_from_db()
        self.assertIsNotNone(inc.resuelta_en)
        self.assertIsNotNone(inc.cerrada_en)

    def test_responsable_actualiza_pero_no_cierra(self):
        inc = self.crear(responsable=self.conserje)
        self.client.login(username='conserje', password=CLAVE)
        url = reverse('incidencias:cambiar_estado', args=[inc.pk])
        self.client.post(url, {'estado': 'en_resolucion'})
        inc.refresh_from_db()
        self.assertEqual(inc.estado, 'en_resolucion')
        self.assertEqual(self.client.post(url, {'estado': 'cerrada'}).status_code, 403)

    def test_usuario_ajeno_no_cambia_estado(self):
        inc = self.crear()
        self.client.login(username='conserje', password=CLAVE)
        r = self.client.post(reverse('incidencias:cambiar_estado', args=[inc.pk]), {'estado': 'resuelta'})
        self.assertEqual(r.status_code, 404)  # no está asignado ni es de su comunidad: ni siquiera la ve

    def test_subir_foto_despues_y_verla_solo_con_sesion(self):
        inc = self.crear(responsable=self.conserje)
        self.client.login(username='conserje', password=CLAVE)
        self.client.post(reverse('incidencias:subir_fotos', args=[inc.pk]),
                         {'tipo': 'despues', 'descripcion': 'Reparado', 'fotos': [foto()]})
        f = inc.fotos.get()
        self.assertEqual(f.tipo, 'despues')
        url = reverse('incidencias:foto', args=[inc.pk, f.pk])
        r = self.client.get(url)
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r['Content-Type'], 'image/png')
        self.assertEqual(b''.join(r.streaming_content), PNG)
        self.client.logout()
        self.assertEqual(self.client.get(url).status_code, 302)

    def test_eliminar_foto_requiere_permiso(self):
        inc = self.crear()
        f = FotoIncidencia.objects.create(incidencia=inc, archivo=foto())
        self.client.login(username='conserje', password=CLAVE)
        url = reverse('incidencias:eliminar_foto', args=[inc.pk, f.pk])
        self.assertEqual(self.client.post(url).status_code, 403)
        self.client.login(username='admin_in', password=CLAVE)
        self.client.post(url)
        self.assertFalse(FotoIncidencia.objects.exists())


class GenerarTareaTests(BaseIncidencias):
    def test_generar_tarea_precarga_y_vincula(self):
        inc = self.crear(prioridad='alta')
        self.client.login(username='admin_in', password=CLAVE)
        r = self.client.get(reverse('operaciones:crear'), {'incidencia': inc.pk})
        self.assertContains(r, 'value="Filtración en sala de bombas"')
        self.assertContains(r, inc.codigo)
        self.client.post(reverse('operaciones:crear'), {
            'incidencia': inc.pk, 'titulo': inc.titulo, 'comunidad': self.comunidad.pk,
            'categoria': 'reparacion', 'prioridad': 'alta', 'tipo_responsable': 'interno',
            'responsable': self.conserje.pk, 'proveedor_externo': '', 'fecha_inicio': '',
            'fecha_limite': '', 'descripcion': '',
        })
        tarea = Tarea.objects.get()
        self.assertEqual(tarea.incidencia, inc)
        inc.refresh_from_db()
        self.assertEqual(inc.estado, 'asignada')
        self.assertTrue(inc.historial.filter(accion__contains=tarea.codigo).exists())
        r = self.client.get(reverse('incidencias:detalle', args=[inc.pk]))
        self.assertContains(r, tarea.codigo)

    def test_dashboard_muestra_incidencias(self):
        self.crear(prioridad='urgente')
        self.client.login(username='admin_in', password=CLAVE)
        r = self.client.get(reverse('servicios:dashboard_vita'))
        self.assertContains(r, 'Incidencias abiertas')
        self.assertContains(r, '1 urgente')
        self.assertContains(r, 'href="/gestion/incidencias/"')
