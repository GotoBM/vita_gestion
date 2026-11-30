"""Pruebas de roles y de acceso cruzado entre comunidades (RNF-15, F2 del backlog)."""
from datetime import timedelta
from io import StringIO

from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.core.management import call_command
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from comunidades.models import Comunidad, Unidad
from incidencias.models import Incidencia
from mantenciones.models import Mantencion, PlanMantencion
from operaciones.models import Tarea
from residentes.models import RelacionUnidad, Residente
from .models import PerfilUsuario, RegistroAuditoria
from .roles import nombre_grupo

Usuario = get_user_model()
CLAVE = 'test-pass-12345'
CLAVE_NUEVA = 'Cordillera-Verde-2026'


def usuario_con_rol(username, rol, *comunidades):
    u = Usuario.objects.create_user(username, password=CLAVE, first_name=username.title())
    perfil = PerfilUsuario.objects.create(usuario=u, rol=rol)
    perfil.comunidades.set(comunidades)
    return u


class Base(TestCase):
    @classmethod
    def setUpTestData(cls):
        hoy = timezone.localdate()
        cls.A = Comunidad.objects.create(nombre='Comunidad Alfa', direccion='A 1', comuna='Santiago')
        cls.B = Comunidad.objects.create(nombre='Comunidad Beta', direccion='B 2', comuna='Ñuñoa')
        cls.unidad_a = Unidad.objects.create(comunidad=cls.A, identificador='A-101')
        cls.unidad_b = Unidad.objects.create(comunidad=cls.B, identificador='B-202')

        cls.root = Usuario.objects.create_superuser('root', 'r@example.com', CLAVE)
        cls.general = usuario_con_rol('general', 'admin_general')
        cls.admin_a = usuario_con_rol('admin_a', 'admin_comunidad', cls.A)
        cls.adminvo_a = usuario_con_rol('adminvo_a', 'administrativo', cls.A)
        cls.oper_a = usuario_con_rol('oper_a', 'operativo', cls.A)
        cls.sin_rol = Usuario.objects.create_user('sin_rol', password=CLAVE)

        cls.tarea_a = Tarea.objects.create(titulo='Tarea Alfa', comunidad=cls.A)
        cls.tarea_b = Tarea.objects.create(titulo='Tarea Beta', comunidad=cls.B)
        cls.tarea_oper = Tarea.objects.create(titulo='Tarea del operativo', comunidad=cls.A, responsable=cls.oper_a)
        cls.inc_a = Incidencia.objects.create(titulo='Incidencia Alfa', comunidad=cls.A, ubicacion='x', categoria='agua', descripcion='d')
        cls.inc_b = Incidencia.objects.create(titulo='Incidencia Beta', comunidad=cls.B, ubicacion='x', categoria='agua', descripcion='d')
        plan_a = PlanMantencion.objects.create(nombre='Plan Alfa', comunidad=cls.A, instalacion='i', categoria='otra', fecha_inicio=hoy)
        plan_b = PlanMantencion.objects.create(nombre='Plan Beta', comunidad=cls.B, instalacion='i', categoria='otra', fecha_inicio=hoy)
        cls.mant_a = Mantencion.objects.create(plan=plan_a, fecha_programada=hoy, estado='por_confirmar')
        cls.mant_b = Mantencion.objects.create(plan=plan_b, fecha_programada=hoy, estado='por_confirmar')

        cls.res_a = Residente.objects.create(nombres='Ana', apellidos='Alfa')
        cls.res_b = Residente.objects.create(nombres='Bruno', apellidos='Beta')
        cls.res_ambas = Residente.objects.create(nombres='Carla', apellidos='Ambas')
        cls.res_nuevo = Residente.objects.create(nombres='Diego', apellidos='Sinunidad')
        inicio = hoy - timedelta(days=30)
        RelacionUnidad.objects.create(residente=cls.res_a, unidad=cls.unidad_a, tipo='propietario', fecha_inicio=inicio)
        cls.rel_b = RelacionUnidad.objects.create(residente=cls.res_b, unidad=cls.unidad_b, tipo='propietario', fecha_inicio=inicio)
        RelacionUnidad.objects.create(residente=cls.res_ambas, unidad=cls.unidad_a, tipo='arrendatario', fecha_inicio=inicio)
        cls.rel_ambas_b = RelacionUnidad.objects.create(residente=cls.res_ambas, unidad=cls.unidad_b, tipo='propietario', fecha_inicio=inicio)

    def entrar(self, usuario):
        self.client.force_login(usuario)


class RolesTests(Base):
    def test_grupos_y_permisos(self):
        self.assertTrue(self.general.has_perm('accesos.gestionar_usuarios'))
        self.assertTrue(self.admin_a.has_perm('mantenciones.confirmar_mantencion'))
        self.assertTrue(self.admin_a.has_perm('operaciones.validar_tarea'))
        self.assertFalse(self.admin_a.has_perm('comunidades.add_comunidad'))
        self.assertFalse(self.adminvo_a.has_perm('mantenciones.confirmar_mantencion'))
        self.assertTrue(self.adminvo_a.has_perm('residentes.add_residente'))
        self.assertFalse(self.oper_a.has_perm('residentes.view_residente'))
        self.assertTrue(self.oper_a.has_perm('incidencias.add_incidencia'))

    def test_cambiar_rol_cambia_grupo(self):
        perfil = self.adminvo_a.perfil
        perfil.rol = 'admin_comunidad'
        perfil.save()
        nombres = set(self.adminvo_a.groups.values_list('name', flat=True))
        self.assertEqual(nombres, {nombre_grupo('admin_comunidad')})

    def test_comando_sincronizar(self):
        Group.objects.get(name=nombre_grupo('operativo')).permissions.clear()
        call_command('sincronizar_roles', stdout=StringIO())
        self.assertTrue(Group.objects.get(name=nombre_grupo('operativo')).permissions.exists())


class AccesoCruzadoTests(Base):
    """Un administrador de la comunidad Alfa nunca debe ver ni tocar datos de Beta."""

    def setUp(self):
        self.entrar(self.admin_a)

    def test_listas_solo_muestran_su_comunidad(self):
        casos = [('operaciones:lista', 'Tarea Alfa', 'Tarea Beta'),
                 ('incidencias:lista', 'Incidencia Alfa', 'Incidencia Beta'),
                 ('mantenciones:lista', 'Plan Alfa', 'Plan Beta'),
                 ('comunidades:lista', 'Comunidad Alfa', 'Comunidad Beta')]
        for url, ve, no_ve in casos:
            r = self.client.get(reverse(url))
            self.assertContains(r, ve, msg_prefix=url)
            self.assertNotContains(r, no_ve, msg_prefix=url)

    def test_abrir_por_id_de_otra_comunidad_da_404(self):
        urls = [
            reverse('operaciones:detalle', args=[self.tarea_b.pk]),
            reverse('operaciones:editar', args=[self.tarea_b.pk]),
            reverse('incidencias:detalle', args=[self.inc_b.pk]),
            reverse('incidencias:editar', args=[self.inc_b.pk]),
            reverse('mantenciones:detalle', args=[self.mant_b.pk]),
            reverse('mantenciones:plan', args=[self.mant_b.plan_id]),
            reverse('comunidades:detalle', args=[self.B.pk]),
            reverse('comunidades:crear_unidad', args=[self.B.pk]),
            reverse('residentes:detalle', args=[self.res_b.pk]),
        ]
        for url in urls:
            self.assertEqual(self.client.get(url).status_code, 404, url)

    def test_acciones_sobre_otra_comunidad_dan_404_y_no_cambian_nada(self):
        posts = [
            (reverse('operaciones:cambiar_estado', args=[self.tarea_b.pk]), {'estado': 'cancelada', 'motivo': 'x'}),
            (reverse('operaciones:comentar', args=[self.tarea_b.pk]), {'texto': 'hola'}),
            (reverse('incidencias:cambiar_estado', args=[self.inc_b.pk]), {'estado': 'cerrada'}),
            (reverse('mantenciones:confirmar', args=[self.mant_b.pk]), {}),
            (reverse('mantenciones:cancelar', args=[self.mant_b.pk]), {'motivo': 'x'}),
            (reverse('residentes:finalizar_relacion', args=[self.res_b.pk, self.rel_b.pk]), {}),
        ]
        for url, datos in posts:
            self.assertEqual(self.client.post(url, datos).status_code, 404, url)
        self.tarea_b.refresh_from_db()
        self.inc_b.refresh_from_db()
        self.mant_b.refresh_from_db()
        self.assertEqual((self.tarea_b.estado, self.inc_b.estado, self.mant_b.estado),
                         ('pendiente', 'reportada', 'por_confirmar'))

    def test_no_puede_crear_en_otra_comunidad(self):
        r = self.client.post(reverse('operaciones:crear'), {
            'titulo': 'Intrusa', 'comunidad': self.B.pk, 'categoria': 'otra', 'prioridad': 'media',
            'tipo_responsable': 'interno', 'responsable': '', 'proveedor': '', 'proveedor_externo': '',
            'fecha_inicio': '', 'fecha_limite': '', 'descripcion': ''})
        self.assertEqual(r.status_code, 200)
        self.assertFalse(Tarea.objects.filter(titulo='Intrusa').exists())
        self.assertNotContains(self.client.get(reverse('incidencias:crear')), 'Comunidad Beta')

    def test_residentes_compartidos_muestran_solo_su_parte(self):
        r = self.client.get(reverse('residentes:lista'))
        self.assertContains(r, 'Ana')
        self.assertContains(r, 'Diego')  # aún sin unidad: visible para poder asociarlo
        self.assertNotContains(r, 'Bruno')
        r = self.client.get(reverse('residentes:detalle', args=[self.res_ambas.pk]))
        self.assertContains(r, 'A-101')
        self.assertNotContains(r, 'B-202')
        url = reverse('residentes:editar_relacion', args=[self.res_ambas.pk, self.rel_ambas_b.pk])
        self.assertEqual(self.client.get(url).status_code, 404)

    def test_dashboard_cuenta_solo_su_comunidad(self):
        r = self.client.get(reverse('servicios:dashboard_vita'))
        valores = {s['label']: s['value'] for s in r.context['stats']}
        self.assertEqual(valores['Comunidades'], 1)
        self.assertEqual(valores['Tareas abiertas'], 2)  # Alfa + la del operativo, también en Alfa
        self.assertEqual(valores['Incidencias abiertas'], 1)

    def test_no_puede_crear_comunidades_ni_gestionar_usuarios(self):
        self.assertEqual(self.client.get(reverse('comunidades:crear')).status_code, 403)
        self.assertEqual(self.client.get(reverse('accesos:usuarios')).status_code, 403)


class OtrosRolesTests(Base):
    def test_administrativo_no_confirma(self):
        self.entrar(self.adminvo_a)
        self.assertEqual(self.client.post(reverse('mantenciones:confirmar', args=[self.mant_a.pk])).status_code, 403)

    def test_operativo_solo_ve_lo_asignado(self):
        self.entrar(self.oper_a)
        r = self.client.get(reverse('operaciones:lista'))
        self.assertContains(r, 'Tarea del operativo')
        self.assertNotContains(r, 'Tarea Alfa')
        self.assertEqual(self.client.get(reverse('operaciones:detalle', args=[self.tarea_a.pk])).status_code, 404)
        self.assertNotContains(self.client.get(reverse('residentes:lista')), 'Ana')
        self.assertEqual(self.client.get(reverse('proveedores:lista')).status_code, 403)
        menu = self.client.get(reverse('servicios:dashboard_vita'))
        self.assertNotContains(menu, 'href="/gestion/residentes/"')
        self.assertNotContains(menu, 'href="/gestion/proveedores/"')

    def test_operativo_reporta_incidencia_y_la_ve(self):
        self.entrar(self.oper_a)
        r = self.client.post(reverse('incidencias:crear'), {
            'titulo': 'Luz quemada', 'comunidad': self.A.pk, 'unidad': '', 'ubicacion': 'Hall',
            'categoria': 'electricidad', 'prioridad': 'media', 'descripcion': 'No enciende',
            'fecha_reporte': timezone.localtime().strftime('%Y-%m-%dT%H:%M'), 'origen': 'personal',
            'residente': '', 'reportante_nombre': '', 'responsable': ''})
        inc = Incidencia.objects.get(titulo='Luz quemada')
        self.assertRedirects(r, reverse('incidencias:detalle', args=[inc.pk]))

    def test_sin_rol_no_ve_nada(self):
        self.entrar(self.sin_rol)
        for url in ['operaciones:lista', 'incidencias:lista', 'mantenciones:lista']:
            self.assertNotContains(self.client.get(reverse(url)), 'Alfa', msg_prefix=url)
        valores = {s['label']: s['value'] for s in self.client.get(reverse('servicios:dashboard_vita')).context['stats']}
        self.assertEqual(sum(valores.values()), 0)

    def test_administrador_general_ve_todo(self):
        self.entrar(self.general)
        r = self.client.get(reverse('operaciones:lista'))
        self.assertContains(r, 'Tarea Alfa')
        self.assertContains(r, 'Tarea Beta')
        self.assertEqual(self.client.get(reverse('residentes:detalle', args=[self.res_b.pk])).status_code, 200)


class GestionUsuariosTests(Base):
    def setUp(self):
        self.entrar(self.general)

    def datos(self, **cambios):
        d = {'username': 'nueva', 'first_name': 'Nueva', 'last_name': 'Persona', 'email': 'n@example.com',
             'cargo': 'Asistente', 'rol': 'administrativo', 'comunidades': [self.A.pk],
             'clave': CLAVE_NUEVA, 'clave2': CLAVE_NUEVA}
        d.update(cambios)
        return d

    def test_crear_usuario_con_rol_y_comunidades(self):
        r = self.client.post(reverse('accesos:crear'), self.datos())
        u = Usuario.objects.get(username='nueva')
        self.assertRedirects(r, reverse('accesos:editar', args=[u.pk]))
        self.assertEqual(u.perfil.rol, 'administrativo')
        self.assertEqual(list(u.perfil.comunidades.all()), [self.A])
        self.assertTrue(u.has_perm('residentes.add_residente'))
        self.assertFalse(u.is_staff)
        self.assertTrue(RegistroAuditoria.objects.filter(afectado=u, actor=self.general).exists())

    def test_validaciones(self):
        r = self.client.post(reverse('accesos:crear'), self.datos(comunidades=[]))
        self.assertContains(r, 'Asigna al menos una comunidad')
        r = self.client.post(reverse('accesos:crear'), self.datos(clave='123', clave2='123'))
        self.assertFalse(Usuario.objects.filter(username='nueva').exists())
        r = self.client.post(reverse('accesos:crear'), self.datos(username='ADMIN_A'))
        self.assertContains(r, 'ya está en uso')

    def test_editar_rol_y_comunidades_queda_auditado(self):
        url = reverse('accesos:editar', args=[self.adminvo_a.pk])
        self.client.post(url, {'first_name': 'X', 'last_name': '', 'email': '', 'cargo': '',
                               'rol': 'admin_comunidad', 'comunidades': [self.A.pk, self.B.pk]})
        self.adminvo_a.refresh_from_db()
        self.assertEqual(self.adminvo_a.perfil.rol, 'admin_comunidad')
        self.assertEqual(self.adminvo_a.perfil.comunidades.count(), 2)
        self.assertTrue(RegistroAuditoria.objects.filter(afectado=self.adminvo_a, accion__contains='rol').exists())

    def test_no_puede_cambiar_su_propio_rol_ni_desactivarse(self):
        url = reverse('accesos:editar', args=[self.general.pk])
        self.client.post(url, {'first_name': 'Gen', 'last_name': '', 'email': '', 'cargo': '',
                               'rol': 'operativo', 'comunidades': [self.A.pk]})
        self.general.refresh_from_db()
        self.assertEqual(self.general.perfil.rol, 'admin_general')
        self.assertEqual(self.general.first_name, 'Gen')
        self.client.post(reverse('accesos:cambiar_activo', args=[self.general.pk]))
        self.general.refresh_from_db()
        self.assertTrue(self.general.is_active)

    def test_no_superusuario_no_edita_superusuarios(self):
        self.assertEqual(self.client.get(reverse('accesos:editar', args=[self.root.pk])).status_code, 403)

    def test_desactivar_y_restablecer_clave(self):
        self.client.post(reverse('accesos:cambiar_activo', args=[self.oper_a.pk]))
        self.oper_a.refresh_from_db()
        self.assertFalse(self.oper_a.is_active)
        self.client.post(reverse('accesos:restablecer_clave', args=[self.oper_a.pk]),
                         {'clave': CLAVE_NUEVA, 'clave2': CLAVE_NUEVA})
        self.oper_a.refresh_from_db()
        self.assertTrue(self.oper_a.check_password(CLAVE_NUEVA))
        self.assertTrue(RegistroAuditoria.objects.filter(afectado=self.oper_a, accion='Restableció la contraseña').exists())

    def test_paginas(self):
        self.assertContains(self.client.get(reverse('accesos:usuarios')), 'admin_a')
        self.assertContains(self.client.get(reverse('accesos:auditoria')), 'Auditoría')
        self.assertContains(self.client.get(reverse('accesos:roles')), 'Personal operativo')
        self.client.force_login(self.oper_a)
        self.assertEqual(self.client.get(reverse('accesos:roles')).status_code, 200)
        self.assertEqual(self.client.get(reverse('accesos:auditoria')).status_code, 403)
