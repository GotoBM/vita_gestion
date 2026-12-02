import io
import zipfile
from datetime import timedelta

from django.contrib.auth import get_user_model
from django.core import mail
from django.core.management import call_command
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from accesos.models import PerfilUsuario
from comunicaciones.models import Comunicado
from comunidades.models import Comunidad
from finanzas.models import CategoriaFinanciera, Movimiento
from incidencias.models import Incidencia
from mantenciones.models import Mantencion, PlanMantencion
from operaciones.models import Tarea
from proveedores.models import EvaluacionProveedor, Proveedor
from .envio import enviar_pendientes, periodo_anterior
from .exportar import a_csv, a_xlsx
from .models import InformeProgramado, RegistroInforme

Usuario = get_user_model()
CLAVE = 'test-pass-12345'


def usuario_con_rol(username, rol, *comunidades, email=''):
    u = Usuario.objects.create_user(username, password=CLAVE, email=email)
    perfil = PerfilUsuario.objects.create(usuario=u, rol=rol)
    perfil.comunidades.set(comunidades)
    return u


class Base(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.hoy = timezone.localdate()
        cls.mes = f'{cls.hoy:%Y-%m}'
        cls.A = Comunidad.objects.create(nombre='Comunidad Alfa', direccion='A 1', comuna='Santiago')
        cls.B = Comunidad.objects.create(nombre='Comunidad Beta', direccion='B 2', comuna='Ñuñoa')
        cls.general = usuario_con_rol('general', 'admin_general', email='general@example.com')
        cls.admin_a = usuario_con_rol('admin_a', 'admin_comunidad', cls.A, email='admin_a@example.com')
        cls.adminvo_a = usuario_con_rol('adminvo_a', 'administrativo', cls.A, email='adminvo_a@example.com')
        cls.oper_a = usuario_con_rol('oper_a', 'operativo', cls.A, email='oper@example.com')
        cls.admin_b = usuario_con_rol('admin_b', 'admin_comunidad', cls.B, email='admin_b@example.com')

        ayer = cls.hoy - timedelta(days=1)
        Tarea.objects.create(titulo='Revisar bombas Alfa', comunidad=cls.A, fecha_limite=ayer, responsable=cls.oper_a)
        Tarea.objects.create(titulo='Tarea Beta secreta', comunidad=cls.B, fecha_limite=cls.hoy)
        Incidencia.objects.create(titulo='Filtración Alfa', comunidad=cls.A, ubicacion='Torre A', categoria='agua',
                                  descripcion='d')
        Incidencia.objects.create(titulo='Incidencia Beta secreta', comunidad=cls.B, ubicacion='x',
                                  categoria='agua', descripcion='d')
        plan = PlanMantencion.objects.create(nombre='Ascensores Alfa', comunidad=cls.A, instalacion='Ascensor',
                                             categoria='otra', fecha_inicio=cls.hoy)
        Mantencion.objects.create(plan=plan, fecha_programada=cls.hoy, estado='completada', costo=150000,
                                  fecha_ejecucion=cls.hoy)
        cat = CategoriaFinanciera.objects.get(nombre='Seguridad')
        sueldo = CategoriaFinanciera.objects.get(nombre='Remuneraciones')
        Movimiento.objects.create(comunidad=cls.A, tipo='egreso', categoria=cat, descripcion='=HYPERLINK("x")',
                                  monto=200000, fecha=cls.hoy)
        Movimiento.objects.create(comunidad=cls.A, tipo='egreso', categoria=sueldo, descripcion='Sueldo conserje',
                                  monto=650000, fecha=cls.hoy)
        cls.proveedor = Proveedor.objects.create(rut='76086428-5', nombre='Ascensores del Sur')
        cls.proveedor.comunidades.set([cls.A])
        EvaluacionProveedor.objects.create(proveedor=cls.proveedor, cumplimiento=4, calidad=5)
        com = Comunicado.objects.create(titulo='Corte de agua Alfa', contenido='c', estado='publicado',
                                        publicado_en=timezone.now())
        com.comunidades.set([cls.A])

    def get(self, usuario, nombre, *args, **params):
        self.client.force_login(usuario)
        return self.client.get(reverse(nombre, args=args), params)


class AccesoTests(Base):
    def test_operativo_y_sin_rol_no_acceden(self):
        sin_rol = Usuario.objects.create_user('sin_rol', password=CLAVE)
        for usuario in (self.oper_a, sin_rol):
            self.assertEqual(self.get(usuario, 'informes:indice').status_code, 403)
            self.assertEqual(self.get(usuario, 'informes:reporte', 'incidencias').status_code, 403)

    def test_administrativo_genera_pero_no_programa_ni_ve_historial(self):
        self.assertEqual(self.get(self.adminvo_a, 'informes:indice').status_code, 200)
        self.assertEqual(self.get(self.adminvo_a, 'informes:programados').status_code, 403)
        self.assertEqual(self.get(self.adminvo_a, 'informes:historial').status_code, 403)

    def test_informe_inexistente(self):
        self.assertEqual(self.get(self.admin_a, 'informes:reporte', 'nada').status_code, 404)

    def test_menu_e_indice_listan_solo_lo_permitido(self):
        respuesta = self.get(self.adminvo_a, 'informes:indice')
        slugs = [i.slug for i in respuesta.context['informes']]
        self.assertEqual(slugs, ['general', 'operativo', 'incidencias', 'mantenciones', 'proveedores', 'finanzas'])
        self.assertContains(respuesta, reverse('informes:indice'))


class InformesTests(Base):
    def test_cada_informe_solo_ve_su_comunidad(self):
        for slug in ('operativo', 'incidencias', 'mantenciones', 'general'):
            respuesta = self.get(self.admin_a, 'informes:reporte', slug, periodo=self.mes)
            self.assertEqual(respuesta.status_code, 200, slug)
            self.assertNotContains(respuesta, 'Beta', msg_prefix=slug)
        respuesta = self.get(self.admin_a, 'informes:reporte', 'incidencias', comunidad=self.B.pk)
        self.assertIsNone(respuesta.context['filtros'].comunidad)

    def test_indicadores_operativo(self):
        r = self.get(self.admin_a, 'informes:reporte', 'operativo', periodo=self.mes).context['r']
        indicadores = {k['etiqueta']: k['valor'] for k in r.indicadores}
        self.assertEqual(indicadores['Atrasadas'], 1)
        r = self.get(self.admin_a, 'informes:reporte', 'operativo', periodo=self.mes,
                     responsable=self.admin_a.pk).context['r']
        self.assertEqual(r.filas, [])

    def test_mantenciones_y_proveedores(self):
        r = self.get(self.admin_a, 'informes:reporte', 'mantenciones', periodo=self.mes).context['r']
        indicadores = {k['etiqueta']: k['valor'] for k in r.indicadores}
        self.assertEqual((indicadores['Completadas'], indicadores['Costo ejecutado']), (1, 150000))
        r = self.get(self.admin_a, 'informes:reporte', 'proveedores').context['r']
        self.assertEqual(r.filas[0][0], 'Ascensores del Sur')
        self.assertEqual(r.filas[0][6], 4.5)
        self.assertEqual(self.get(self.admin_b, 'informes:reporte', 'proveedores').context['r'].filas, [])

    def test_finanzas_respeta_remuneraciones(self):
        r = self.get(self.admin_a, 'informes:reporte', 'finanzas', periodo=self.mes).context['r']
        self.assertEqual(r.indicadores[1]['valor'], 200000)
        self.assertIn('remuneraciones', r.nota)
        r = self.get(self.general, 'informes:reporte', 'finanzas', periodo=self.mes).context['r']
        self.assertEqual(r.indicadores[1]['valor'], 850000)

    def test_resumen_general_omite_modulos_sin_permiso(self):
        Usuario = get_user_model()
        from django.contrib.auth.models import Permission
        solo = Usuario.objects.create_user('solo', password=CLAVE)
        PerfilUsuario.objects.create(usuario=solo, rol='administrativo').comunidades.set([self.A])
        solo.groups.clear()
        solo.user_permissions.set(Permission.objects.filter(codename__in=['generar_informe', 'view_incidencia']))
        r = self.get(solo, 'informes:reporte', 'general', periodo=self.mes).context['r']
        self.assertEqual([c for c, _ in r.columnas], ['Comunidad', 'Incidencias reportadas', 'Incidencias abiertas'])
        self.assertEqual(self.get(solo, 'informes:reporte', 'finanzas').status_code, 403)

    def test_generar_imprimir_y_exportar_queda_registrado(self):
        self.get(self.admin_a, 'informes:reporte', 'incidencias', periodo=self.mes)
        respuesta = self.get(self.admin_a, 'informes:reporte', 'incidencias', periodo=self.mes, formato='pdf')
        self.assertContains(respuesta, 'window.print')
        csv = self.get(self.admin_a, 'informes:exportar', 'incidencias', 'csv', periodo=self.mes)
        self.assertIn('Filtración Alfa', csv.content.decode('utf-8-sig'))
        xlsx = self.get(self.admin_a, 'informes:exportar', 'incidencias', 'xlsx', periodo=self.mes)
        hoja = zipfile.ZipFile(io.BytesIO(xlsx.content)).read('xl/worksheets/sheet1.xml').decode()
        self.assertIn('Filtración Alfa', hoja)
        self.assertEqual(self.get(self.admin_a, 'informes:exportar', 'incidencias', 'doc').status_code, 404)
        formatos = list(RegistroInforme.objects.filter(usuario=self.admin_a).values_list('formato', flat=True))
        self.assertEqual(sorted(formatos), ['csv', 'excel', 'pantalla', 'pdf'])
        historial = self.get(self.admin_a, 'informes:historial')
        self.assertEqual(len(historial.context['pagina'].object_list), 4)
        self.assertEqual(len(self.get(self.admin_b, 'informes:historial').context['pagina'].object_list), 0)


class ExportarTests(TestCase):
    def test_csv_neutraliza_formulas(self):
        texto = a_csv([('Desc', 'texto'), ('Monto', 'clp')], [['=HYPERLINK("x")', -5000], ['@SUMA', 10]])
        self.assertIn("'=HYPERLINK", texto)
        self.assertIn("'@SUMA", texto)
        self.assertIn(';-5000', texto)

    def test_xlsx_valido(self):
        contenido = a_xlsx([('Nombre', 'texto'), ('Monto', 'clp')], [['Ñandú & <cía>', 1234], ['+56 9', 1.5]],
                           "Informe: 'mes'")
        z = zipfile.ZipFile(io.BytesIO(contenido))
        self.assertIsNone(z.testzip())
        hoja = z.read('xl/worksheets/sheet1.xml').decode()
        self.assertIn('Ñandú &amp; &lt;cía&gt;', hoja)
        self.assertIn('<v>1234</v>', hoja)
        self.assertIn("'+56 9", hoja)
        self.assertIn('name="Informe mes"', z.read('xl/workbook.xml').decode())

    def test_finanzas_exporta_sin_formulas(self):
        Base.setUpTestData.__func__(Base)
        admin = Usuario.objects.get(username='admin_a')
        self.client.force_login(admin)
        contenido = self.client.get(reverse('finanzas:exportar')).content.decode('utf-8-sig')
        self.assertIn('\'=HYPERLINK', contenido)


class MensualTests(Base):
    def test_secciones_segun_permisos(self):
        respuesta = self.get(self.admin_a, 'informes:mensual', comunidad=self.A.pk, periodo=self.mes)
        secciones = respuesta.context['secciones']
        self.assertEqual(set(secciones), {'incidencias', 'mantenciones', 'operativo', 'proveedores', 'finanzas'})
        self.assertContains(respuesta, 'Corte de agua Alfa')
        self.assertContains(respuesta, '1 tarea con plazo vencido')
        self.assertNotContains(respuesta, 'Sueldo conserje')

    def test_comunidad_ajena_no_se_genera(self):
        respuesta = self.get(self.admin_a, 'informes:mensual', comunidad=self.B.pk, periodo=self.mes)
        self.assertEqual(respuesta.context['comunidad'], self.A)  # se ignora la ajena; usa su única comunidad
        self.assertNotContains(respuesta, 'Beta secreta')
        self.client.force_login(self.general)
        respuesta = self.client.get(reverse('informes:mensual'), {'comunidad': 999})
        self.assertNotIn('secciones', respuesta.context)

    def test_imprimir_con_observaciones(self):
        respuesta = self.get(self.admin_a, 'informes:mensual', comunidad=self.A.pk, periodo=self.mes,
                             observaciones='Se cambió la empresa de aseo.', formato='pdf')
        self.assertContains(respuesta, 'Se cambió la empresa de aseo.')
        self.assertTrue(RegistroInforme.objects.filter(informe='mensual', formato='pdf').exists())


class ProgramadosTests(Base):
    def crear(self, usuario, **datos):
        self.client.force_login(usuario)
        base = {'nombre': 'Mensual comité', 'comunidad': self.A.pk, 'dia': 5, 'activo': 'on'}
        base.update(datos)
        return self.client.post(reverse('informes:programar'), base)

    def test_destinatarios_deben_tener_acceso(self):
        respuesta = self.crear(self.admin_a, destinatarios=[self.admin_b.pk])
        self.assertEqual(respuesta.status_code, 200)
        self.assertFalse(InformeProgramado.objects.exists())
        respuesta = self.crear(self.admin_a, destinatarios=[self.oper_a.pk])  # sin permiso de informes
        self.assertEqual(respuesta.status_code, 200)
        self.assertRedirects(self.crear(self.admin_a, destinatarios=[self.admin_a.pk, self.adminvo_a.pk]),
                             reverse('informes:programados'))

    def test_no_programa_para_comunidad_ajena(self):
        respuesta = self.crear(self.admin_a, comunidad=self.B.pk, destinatarios=[self.general.pk])
        self.assertEqual(respuesta.status_code, 200)
        self.assertFalse(InformeProgramado.objects.exists())

    def test_envio_mensual_por_destinatario(self):
        prog = InformeProgramado.objects.create(nombre='Mensual', comunidad=self.A, dia=1)
        prog.destinatarios.set([self.admin_a, self.adminvo_a, self.admin_b])  # admin_b perdió el acceso
        enviados = enviar_pendientes(self.hoy)
        self.assertEqual(enviados, 2)
        self.assertEqual(len(mail.outbox), 2)
        self.assertIn(periodo_anterior(self.hoy).etiqueta, mail.outbox[0].subject)
        prog.refresh_from_db()
        self.assertIn('admin_b', prog.ultimo_resultado)
        self.assertEqual(prog.ultimo_periodo, periodo_anterior(self.hoy).valor)
        self.assertEqual(enviar_pendientes(self.hoy), 0)  # no se repite en el mismo mes
        self.assertEqual(RegistroInforme.objects.filter(formato='correo').count(), 2)

    def test_comando(self):
        prog = InformeProgramado.objects.create(nombre='Mensual', comunidad=self.A, dia=1)
        prog.destinatarios.set([self.admin_a])
        call_command('enviar_informes_programados', stdout=io.StringIO())
        self.assertEqual(len(mail.outbox), 1)
        self.assertIn('Informe mensual', mail.outbox[0].alternatives[0][0])

    def test_enviar_ahora_y_alcance(self):
        prog = InformeProgramado.objects.create(nombre='Mensual', comunidad=self.A, dia=28)
        prog.destinatarios.set([self.admin_a])
        self.client.force_login(self.admin_b)
        self.assertEqual(self.client.post(reverse('informes:enviar_ahora', args=[prog.pk])).status_code, 404)
        self.client.force_login(self.admin_a)
        self.client.post(reverse('informes:enviar_ahora', args=[prog.pk]))
        self.assertEqual(len(mail.outbox), 1)
