from datetime import date, timedelta

from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from accesos.models import PerfilUsuario
from comunidades.models import Comunidad, Unidad
from .models import CategoriaFinanciera, Importacion, Movimiento, PresupuestoLinea, RegistroFinanzas
from .servicio import periodo_de
from .templatetags.finanzas_tags import clp

Usuario = get_user_model()
CLAVE = 'test-pass-12345'
E = Movimiento.Estado


def usuario_con_rol(username, rol, *comunidades):
    u = Usuario.objects.create_user(username, password=CLAVE)
    perfil = PerfilUsuario.objects.create(usuario=u, rol=rol)
    perfil.comunidades.set(comunidades)
    return u


def cat(nombre):
    return CategoriaFinanciera.objects.get(nombre=nombre)


def csv_archivo(texto, nombre='movimientos.csv'):
    return SimpleUploadedFile(nombre, texto.encode('utf-8'), content_type='text/csv')


class Base(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.A = Comunidad.objects.create(nombre='Comunidad Alfa', direccion='A 1', comuna='Santiago')
        cls.B = Comunidad.objects.create(nombre='Comunidad Beta', direccion='B 2', comuna='Ñuñoa')
        cls.a101 = Unidad.objects.create(comunidad=cls.A, identificador='101')
        cls.a102 = Unidad.objects.create(comunidad=cls.A, identificador='102')
        cls.general = usuario_con_rol('general', 'admin_general')
        cls.admin_a = usuario_con_rol('admin_a', 'admin_comunidad', cls.A)
        cls.adminvo_a = usuario_con_rol('adminvo_a', 'administrativo', cls.A)
        cls.oper_a = usuario_con_rol('oper_a', 'operativo', cls.A)
        cls.hoy = timezone.localdate()

    def mov(self, comunidad, categoria, monto, tipo=None, **kw):
        c = cat(categoria)
        return Movimiento.objects.create(comunidad=comunidad, tipo=tipo or c.tipo, categoria=c, monto=monto,
                                         descripcion=kw.pop('descripcion', categoria), fecha=kw.pop('fecha', self.hoy),
                                         **kw)

    def datos(self, **extra):
        datos = {'comunidad': self.A.pk, 'tipo': 'egreso', 'categoria': cat('Servicios básicos').pk,
                 'descripcion': 'Cuenta de luz', 'monto': '120450', 'fecha': self.hoy.isoformat(), 'vence': '',
                 'estado': 'pendiente', 'fecha_pago': '', 'unidad': '', 'proveedor': '', 'numero_documento': '',
                 'documento': '', 'observaciones': ''}
        datos.update(extra)
        return datos


class UtilidadesTests(TestCase):
    def test_periodos(self):
        p = periodo_de('2026-12')
        self.assertEqual((p.desde, p.hasta, p.etiqueta), (date(2026, 12, 1), date(2026, 12, 31), 'Diciembre 2026'))
        self.assertEqual(p.siguiente().valor, '2027-01')
        self.assertEqual(periodo_de('2026-01').anterior().valor, '2025-12')
        anual = periodo_de('2026')
        self.assertTrue(anual.anual)
        self.assertEqual(anual.meses, 12)
        self.assertEqual(periodo_de('basura').valor, f'{timezone.localdate():%Y-%m}')

    def test_formato_clp(self):
        self.assertEqual(clp(1234567), '$1.234.567')
        self.assertEqual(clp(-5000), '-$5.000')
        self.assertEqual(clp(0), '$0')


class MovimientoTests(Base):
    def test_administrativo_registra_y_queda_en_bitacora(self):
        self.client.force_login(self.adminvo_a)
        respuesta = self.client.post(reverse('finanzas:crear'), self.datos())
        mov = Movimiento.objects.get()
        self.assertRedirects(respuesta, reverse('finanzas:detalle', args=[mov.pk]))
        self.assertEqual((mov.monto, mov.creado_por, mov.origen), (120450, self.adminvo_a, 'manual'))
        self.assertIn('$120.450', mov.historial.get().accion)

    def test_validaciones(self):
        self.client.force_login(self.admin_a)
        respuesta = self.client.post(reverse('finanzas:crear'), self.datos(categoria=cat('Gastos comunes').pk))
        self.assertContains(respuesta, 'es una categoría de ingresos')
        unidad_b = Unidad.objects.create(comunidad=self.B, identificador='9')
        respuesta = self.client.post(reverse('finanzas:crear'), self.datos(unidad=unidad_b.pk))
        self.assertEqual(respuesta.status_code, 200)
        respuesta = self.client.post(reverse('finanzas:crear'), self.datos(comunidad=self.B.pk))
        self.assertEqual(respuesta.status_code, 200)
        respuesta = self.client.post(reverse('finanzas:crear'), self.datos(monto='0'))
        self.assertEqual(respuesta.status_code, 200)
        self.assertFalse(Movimiento.objects.exists())

    def test_pagado_sin_fecha_usa_hoy(self):
        self.client.force_login(self.admin_a)
        self.client.post(reverse('finanzas:crear'), self.datos(estado='pagado'))
        self.assertEqual(Movimiento.objects.get().fecha_pago, self.hoy)

    def test_pagar_revertir_y_anular(self):
        mov = self.mov(self.A, 'Servicios básicos', 50000)
        self.client.force_login(self.adminvo_a)
        self.client.post(reverse('finanzas:pagar', args=[mov.pk]), {'fecha_pago': self.hoy.isoformat()})
        mov.refresh_from_db()
        self.assertEqual((mov.estado, mov.fecha_pago), (E.PAGADO, self.hoy))
        self.client.post(reverse('finanzas:revertir_pago', args=[mov.pk]))
        mov.refresh_from_db()
        self.assertEqual((mov.estado, mov.fecha_pago), (E.PENDIENTE, None))
        futuro = (self.hoy + timedelta(days=3)).isoformat()
        self.client.post(reverse('finanzas:pagar', args=[mov.pk]), {'fecha_pago': futuro})
        mov.refresh_from_db()
        self.assertEqual(mov.estado, E.PENDIENTE)
        self.client.post(reverse('finanzas:anular', args=[mov.pk]), {'motivo': 'Duplicado'})
        mov.refresh_from_db()
        self.assertEqual((mov.estado, mov.motivo_anulacion), (E.ANULADO, 'Duplicado'))
        respuesta = self.client.get(reverse('finanzas:editar', args=[mov.pk]))
        self.assertRedirects(respuesta, reverse('finanzas:detalle', args=[mov.pk]))
        self.assertEqual(mov.historial.count(), 3)  # pagar, revertir y anular (el pago futuro se rechazó)

    def test_volver_no_redirige_fuera_del_modulo(self):
        mov = self.mov(self.A, 'Servicios básicos', 50000)
        self.client.force_login(self.admin_a)
        respuesta = self.client.post(reverse('finanzas:pagar', args=[mov.pk]),
                                     {'fecha_pago': self.hoy.isoformat(), 'volver': 'https://evil.example.com/'})
        self.assertRedirects(respuesta, reverse('finanzas:detalle', args=[mov.pk]))


class ResumenTests(Base):
    def test_totales_del_periodo_sin_anulados_ni_otras_comunidades(self):
        self.mov(self.A, 'Gastos comunes', 300000, estado=E.PAGADO, fecha_pago=self.hoy)
        self.mov(self.A, 'Servicios básicos', 100000)
        self.mov(self.A, 'Seguridad', 999999, estado=E.ANULADO)
        self.mov(self.B, 'Gastos comunes', 777777)
        self.mov(self.A, 'Gastos comunes', 55555, fecha=self.hoy - timedelta(days=400))
        self.client.force_login(self.admin_a)
        respuesta = self.client.get(reverse('finanzas:resumen'))
        t = respuesta.context['totales']
        self.assertEqual((t['ingresos'], t['egresos'], t['saldo'], t['cobrado']), (300000, 100000, 200000, 300000))
        self.assertContains(respuesta, '$300.000')
        self.assertNotContains(respuesta, '777.777')

    def test_remuneraciones_requieren_permiso_especifico(self):
        sueldo = self.mov(self.A, 'Remuneraciones', 650000, descripcion='Sueldo conserje')
        self.mov(self.A, 'Servicios básicos', 100000)
        self.client.force_login(self.admin_a)
        respuesta = self.client.get(reverse('finanzas:movimientos'))
        self.assertNotContains(respuesta, 'Sueldo conserje')
        self.assertEqual(respuesta.context['sumas']['egresos'], 100000)
        self.assertEqual(self.client.get(reverse('finanzas:detalle', args=[sueldo.pk])).status_code, 404)
        self.assertNotContains(self.client.get(reverse('finanzas:bitacora')), '650.000')
        self.client.force_login(self.general)
        respuesta = self.client.get(reverse('finanzas:movimientos'))
        self.assertContains(respuesta, 'Sueldo conserje')
        self.assertEqual(respuesta.context['sumas']['egresos'], 750000)

    def test_pendientes_y_vencidos(self):
        vencido = self.mov(self.A, 'Servicios básicos', 40000, vence=self.hoy - timedelta(days=5))
        self.mov(self.A, 'Aseo y jardines', 30000, vence=self.hoy + timedelta(days=5))
        self.mov(self.A, 'Seguros', 20000, estado=E.PAGADO, fecha_pago=self.hoy)
        self.client.force_login(self.admin_a)
        respuesta = self.client.get(reverse('finanzas:pendientes'))
        self.assertEqual(respuesta.context['total'], 2)
        self.assertEqual(respuesta.context['resumen_pendientes']['por_pagar_vencido'], 40000)
        respuesta = self.client.get(reverse('finanzas:pendientes'), {'vencidos': '1'})
        self.assertEqual(list(respuesta.context['movimientos']), [vencido])
        self.assertContains(respuesta, '5 días de atraso')

    def test_morosidad_por_unidad(self):
        for meses in (1, 2):
            self.mov(self.A, 'Gastos comunes', 80000, unidad=self.a101, vence=self.hoy - timedelta(days=30 * meses),
                     fecha=self.hoy - timedelta(days=30 * meses + 5))
        self.mov(self.A, 'Gastos comunes', 80000, unidad=self.a102, estado=E.PAGADO, fecha_pago=self.hoy)
        self.client.force_login(self.adminvo_a)
        respuesta = self.client.get(reverse('finanzas:gastos'))
        morosos = respuesta.context['morosos']
        self.assertEqual(len(morosos), 1)
        self.assertEqual((morosos[0]['unidad__identificador'], morosos[0]['deuda'], morosos[0]['cuotas']),
                         ('101', 160000, 2))
        self.assertEqual(respuesta.context['gastos']['pagado'], 80000)

    def test_dashboard_solo_muestra_cantidad(self):
        self.mov(self.A, 'Servicios básicos', 123456, vence=self.hoy - timedelta(days=1))
        self.client.force_login(self.admin_a)
        respuesta = self.client.get(reverse('servicios:dashboard_vita'))
        self.assertEqual(respuesta.context['finanzas_vencidos'], 1)
        self.assertNotContains(respuesta, '123.456')


class PresupuestoTests(Base):
    def test_cargar_presupuesto_y_comparar(self):
        self.mov(self.A, 'Seguridad', 1300000, fecha=date(self.hoy.year, 1, 15))
        self.client.force_login(self.admin_a)
        url = f"{reverse('finanzas:presupuesto')}?comunidad={self.A.pk}&periodo={self.hoy.year}"
        respuesta = self.client.post(url, {f'cat_{cat("Seguridad").pk}': '1200000',
                                           f'cat_{cat("Gastos comunes").pk}': '24000000'})
        self.assertEqual(respuesta.status_code, 302)
        self.assertEqual(PresupuestoLinea.objects.get(categoria=cat('Seguridad')).monto, 1200000)
        respuesta = self.client.get(url)
        fila = next(f for _, filas in respuesta.context['grupos'] for f in filas if f['categoria'].nombre == 'Seguridad')
        self.assertEqual((fila['real'], fila['ejecucion'], fila['alerta']), (1300000, 108, True))
        mensual = self.client.get(reverse('finanzas:resumen'), {'comunidad': self.A.pk, 'periodo': f'{self.hoy.year}-01'})
        linea = next(f for f in mensual.context['presupuesto'] if f['categoria'].nombre == 'Seguridad')
        self.assertEqual(linea['presupuesto'], 100000)
        self.assertTrue(RegistroFinanzas.objects.filter(accion__startswith='Actualizó el presupuesto').exists())

    def test_administrativo_ve_pero_no_edita(self):
        self.client.force_login(self.adminvo_a)
        url = f"{reverse('finanzas:presupuesto')}?comunidad={self.A.pk}"
        self.assertEqual(self.client.get(url).status_code, 200)
        self.assertEqual(self.client.post(url, {f'cat_{cat("Seguridad").pk}': '1'}).status_code, 403)


class ImportacionTests(Base):
    CSV = ('fecha;tipo;categoria;descripcion;monto;estado;vence;unidad;id\n'
           '05-12-2026;ingreso;Gastos comunes;GC diciembre 101;$85.000;pendiente;10-12-2026;101;GC-1\n'
           '03-12-2026;egreso;Servicios básicos;Luz;120450;pagado;;;F-1\n')

    def importar(self, usuario, texto, fuente='comunidadfeliz'):
        self.client.force_login(usuario)
        return self.client.post(reverse('finanzas:importar'), {
            'comunidad': self.A.pk, 'fuente': fuente, 'archivo': csv_archivo(texto)})

    def test_importa_marca_origen_y_no_duplica(self):
        self.importar(self.admin_a, self.CSV)
        self.assertEqual(Movimiento.objects.count(), 2)
        gc = Movimiento.objects.get(descripcion='GC diciembre 101')
        self.assertEqual((gc.monto, gc.unidad, gc.origen, gc.importacion.fuente), (85000, self.a101, 'importado',
                                                                                   'comunidadfeliz'))
        luz = Movimiento.objects.get(descripcion='Luz')
        self.assertEqual((luz.estado, luz.fecha_pago), (E.PAGADO, date(2026, 12, 3)))
        self.importar(self.admin_a, self.CSV)
        self.assertEqual(Movimiento.objects.count(), 2)
        self.assertEqual(Importacion.objects.latest('pk').duplicadas, 2)
        detalle = self.client.get(reverse('finanzas:detalle', args=[gc.pk]))
        self.assertContains(detalle, 'ComunidadFeliz')

    def test_un_error_no_importa_nada(self):
        texto = self.CSV + '07-12-2026;egreso;Categoría inventada;X;100;;;;\n31-02-2026;egreso;Seguros;Y;100;;;;\n'
        respuesta = self.importar(self.admin_a, texto)
        self.assertContains(respuesta, 'Fila 4')
        self.assertContains(respuesta, 'Fila 5')
        self.assertFalse(Movimiento.objects.exists())

    def test_sin_columnas_obligatorias(self):
        respuesta = self.importar(self.admin_a, 'fecha,monto\n01-12-2026,100\n')
        self.assertContains(respuesta, 'Faltan columnas')

    def test_remuneraciones_no_se_importan_sin_permiso(self):
        texto = 'fecha;tipo;categoria;descripcion;monto\n01-12-2026;egreso;Remuneraciones;Sueldo;500000\n'
        respuesta = self.importar(self.admin_a, texto)
        self.assertContains(respuesta, 'no existe para egresos')
        self.assertFalse(Movimiento.objects.exists())

    def test_administrativo_no_importa_ni_exporta(self):
        self.assertEqual(self.importar(self.adminvo_a, self.CSV).status_code, 403)
        self.assertEqual(self.client.get(reverse('finanzas:exportar')).status_code, 403)

    def test_exportar_csv_queda_registrado(self):
        self.mov(self.A, 'Seguros', 45000, descripcion='Póliza incendio')
        self.mov(self.B, 'Seguros', 99000, descripcion='Póliza ajena')
        self.client.force_login(self.admin_a)
        respuesta = self.client.get(reverse('finanzas:exportar'))
        contenido = respuesta.content.decode('utf-8-sig')
        self.assertIn('Póliza incendio', contenido)
        self.assertNotIn('Póliza ajena', contenido)
        self.assertTrue(RegistroFinanzas.objects.filter(accion__startswith='Exportó 1 movimiento').exists())

    def test_plantilla(self):
        self.client.force_login(self.admin_a)
        respuesta = self.client.get(reverse('finanzas:plantilla'))
        self.assertIn('fecha;tipo;categoria', respuesta.content.decode('utf-8-sig'))


class AlcanceTests(Base):
    def test_otra_comunidad_da_404(self):
        mov = self.mov(self.B, 'Seguros', 10000)
        self.client.force_login(self.admin_a)
        self.assertEqual(self.client.get(reverse('finanzas:detalle', args=[mov.pk])).status_code, 404)
        self.assertEqual(self.client.post(reverse('finanzas:anular', args=[mov.pk]), {'motivo': 'x'}).status_code, 404)

    def test_operativo_y_sin_rol_no_acceden(self):
        sin_rol = Usuario.objects.create_user('sin_rol', password=CLAVE)
        for usuario in (self.oper_a, sin_rol):
            self.client.force_login(usuario)
            self.assertEqual(self.client.get(reverse('finanzas:resumen')).status_code, 403)
            self.assertEqual(self.client.get(reverse('finanzas:crear')).status_code, 403)

    def test_selector_de_comunidad_ajena_se_ignora(self):
        self.mov(self.B, 'Seguros', 99000)
        self.client.force_login(self.admin_a)
        respuesta = self.client.get(reverse('finanzas:resumen'), {'comunidad': self.B.pk})
        self.assertIsNone(respuesta.context['comunidad'])
        self.assertEqual(respuesta.context['totales']['egresos'], 0)
