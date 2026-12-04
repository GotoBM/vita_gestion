import base64

from django.conf import settings
from django.contrib.auth import get_user_model
from django.core.checks import run_checks
from django.test import TestCase, override_settings
from django.urls import reverse

from . import mfa, roles
from .models import CodigoRespaldo, FactorTOTP, PerfilUsuario, RegistroAuditoria

Usuario = get_user_model()
CLAVE = 'Clave-de-prueba-2026'


class TotpTests(TestCase):
    def test_vectores_rfc_6238(self):
        s = base64.b32encode(b'12345678901234567890').decode()
        self.assertEqual(mfa.codigo_en(s, 59 // 30), '287082')
        self.assertEqual(mfa.codigo_en(s, 1111111109 // 30), '081804')
        self.assertEqual(mfa.codigo_en(s, 20000000000 // 30), '353130')

    def test_ventana_y_repeticion(self):
        s = mfa.nuevo_secreto()
        ahora = 1_800_000_000
        paso = mfa.paso_actual(ahora)
        self.assertEqual(mfa.verificar_totp(s, mfa.codigo_en(s, paso - 1), 0, ahora), paso - 1)
        self.assertIsNone(mfa.verificar_totp(s, mfa.codigo_en(s, paso - 2), 0, ahora))
        self.assertIsNone(mfa.verificar_totp(s, mfa.codigo_en(s, paso), paso, ahora))  # ya usado
        self.assertIsNone(mfa.verificar_totp(s, 'abc123', 0, ahora))

    def test_cifrado_detecta_alteraciones_y_acepta_clave_anterior(self):
        c = mfa.cifrar('SECRETO')
        self.assertNotIn('SECRETO', c)
        self.assertEqual(mfa.descifrar(c), 'SECRETO')
        alterado = c[:-4] + ('AAAA' if not c.endswith('AAAA') else 'BBBB')
        with self.assertRaises(ValueError):
            mfa.descifrar(alterado)
        anterior = settings.SECRET_KEY
        with override_settings(SECRET_KEY='otra-clave-nueva-' + 'x' * 40, SECRET_KEY_FALLBACKS=[anterior]):
            self.assertEqual(mfa.descifrar(c), 'SECRETO')


@override_settings(VITA_MFA_OBLIGATORIO=True)
class FlujoMfaTests(TestCase):
    def setUp(self):
        self.admin = Usuario.objects.create_user('admin_g', password=CLAVE)
        PerfilUsuario.objects.create(usuario=self.admin, rol=roles.ADMIN_GENERAL)
        self.operativo = Usuario.objects.create_user('oper', password=CLAVE)
        PerfilUsuario.objects.create(usuario=self.operativo, rol=roles.OPERATIVO)

    def activar(self, usuario):
        secreto = mfa.nuevo_secreto()
        FactorTOTP.objects.create(usuario=usuario, secreto_cifrado=mfa.cifrar(secreto))
        return secreto

    def entrar(self, usuario):
        self.assertTrue(self.client.login(username=usuario.username, password=CLAVE))

    def test_cuenta_privilegiada_sin_mfa_debe_activarlo(self):
        self.entrar(self.admin)
        for ruta in ('/gestion/', '/gestion/residentes/', '/admin/'):
            r = self.client.get(ruta)
            self.assertEqual(r.status_code, 302, ruta)
            self.assertTrue(r['Location'].startswith(reverse('cuenta:configurar')), ruta)

    def test_no_obligatorio_para_roles_sin_privilegios(self):
        self.entrar(self.operativo)
        self.assertEqual(self.client.get('/gestion/').status_code, 200)

    @override_settings(VITA_MFA_OBLIGATORIO=False)
    def test_sin_exigencia_la_cuenta_privilegiada_entra(self):
        self.entrar(self.admin)
        self.assertEqual(self.client.get('/gestion/').status_code, 200)

    def test_activar_genera_codigos_y_deja_entrar(self):
        self.entrar(self.admin)
        url = reverse('cuenta:configurar')
        r = self.client.get(url)
        self.assertContains(r, 'clave de configuración')
        self.assertContains(r, '<svg')  # código QR generado en el servidor
        self.assertContains(r, 'viewBox')
        secreto = mfa.descifrar(self.client.session[mfa.SESION_PENDIENTE])
        r = self.client.post(url, {'codigo': '000000' if mfa.codigo_en(secreto, mfa.paso_actual()) != '000000' else '111111'})
        self.assertContains(r, 'no coincide')
        r = self.client.post(url, {'codigo': mfa.codigo_en(secreto, mfa.paso_actual())})
        self.assertEqual(r['Location'], reverse('cuenta:codigos') + '?next=/gestion/')
        factor = FactorTOTP.objects.get(usuario=self.admin)
        self.assertNotIn(secreto, factor.secreto_cifrado)
        self.assertEqual(factor.secreto, secreto)
        r = self.client.get(reverse('cuenta:codigos'))
        self.assertEqual(len(r.context['codigos']), 10)
        self.assertEqual(CodigoRespaldo.objects.filter(usuario=self.admin).count(), 10)
        self.assertNotIn(r.context['codigos'][0], ''.join(CodigoRespaldo.objects.values_list('huella', flat=True)))
        self.assertRedirects(self.client.get(reverse('cuenta:codigos')), reverse('cuenta:seguridad'))  # solo una vez
        self.assertEqual(self.client.get('/gestion/').status_code, 200)
        self.assertTrue(RegistroAuditoria.objects.filter(afectado=self.admin, accion__icontains='Activó').exists())

    def test_verificar_al_entrar(self):
        secreto = self.activar(self.operativo)  # también aplica a cuentas sin privilegios que lo activaron
        self.entrar(self.operativo)
        r = self.client.get('/gestion/residentes/?q=a')
        self.assertRedirects(r, reverse('cuenta:verificar') + '?next=/gestion/residentes/%3Fq%3Da',
                             fetch_redirect_response=False)
        url = reverse('cuenta:verificar')
        r = self.client.post(url, {'codigo': '12345', 'next': '/gestion/'})
        self.assertContains(r, 'no es válido')
        codigo = mfa.codigo_en(secreto, mfa.paso_actual())
        r = self.client.post(url, {'codigo': codigo, 'next': '/gestion/'})
        self.assertRedirects(r, '/gestion/', fetch_redirect_response=False)
        self.assertEqual(self.client.get('/gestion/').status_code, 200)
        # El mismo código no sirve en otra sesión (repetición).
        self.client.logout()
        self.entrar(self.operativo)
        r = self.client.post(url, {'codigo': codigo})
        self.assertEqual(r.status_code, 200)
        self.assertEqual(self.client.get('/gestion/').status_code, 302)

    def test_no_redirige_a_otros_sitios(self):
        secreto = self.activar(self.operativo)
        self.entrar(self.operativo)
        r = self.client.post(reverse('cuenta:verificar'), {
            'codigo': mfa.codigo_en(secreto, mfa.paso_actual()), 'next': 'https://malicioso.example/'})
        self.assertRedirects(r, '/gestion/', fetch_redirect_response=False)

    def test_codigo_de_respaldo_sirve_una_vez(self):
        self.activar(self.admin)
        CodigoRespaldo.objects.create(usuario=self.admin, huella=mfa.huella_respaldo('ABCDEF23'))
        self.entrar(self.admin)
        r = self.client.post(reverse('cuenta:verificar'), {'codigo': 'abcd-ef23'})
        self.assertEqual(r.status_code, 302)
        self.assertEqual(self.client.get('/gestion/').status_code, 200)
        self.client.logout()
        self.entrar(self.admin)
        r = self.client.post(reverse('cuenta:verificar'), {'codigo': 'ABCD-EF23'})
        self.assertEqual(r.status_code, 200)

    def test_bloqueo_por_intentos_fallidos(self):
        secreto = self.activar(self.admin)
        self.entrar(self.admin)
        url = reverse('cuenta:verificar')
        malo = '000000' if mfa.codigo_en(secreto, mfa.paso_actual()) != '000000' else '111111'
        for _ in range(mfa.MAX_INTENTOS - 1):
            self.assertEqual(self.client.post(url, {'codigo': malo}).status_code, 200)
        r = self.client.post(url, {'codigo': malo})
        self.assertRedirects(r, reverse('login'), fetch_redirect_response=False)
        self.assertNotIn('_auth_user_id', self.client.session)
        self.assertIsNotNone(FactorTOTP.objects.get(usuario=self.admin).bloqueado_hasta)
        self.assertTrue(RegistroAuditoria.objects.filter(afectado=self.admin, accion__icontains='bloqueada').exists())
        # Con el bloqueo vigente ni siquiera el código correcto sirve.
        self.entrar(self.admin)
        r = self.client.post(url, {'codigo': mfa.codigo_en(secreto, mfa.paso_actual())})
        self.assertRedirects(r, reverse('login'), fetch_redirect_response=False)

    def entrar_verificado(self, usuario, secreto):
        self.entrar(usuario)
        self.client.post(reverse('cuenta:verificar'), {'codigo': mfa.codigo_en(secreto, mfa.paso_actual())})

    def test_regenerar_codigos_exige_codigo_actual(self):
        secreto = self.activar(self.admin)
        CodigoRespaldo.objects.create(usuario=self.admin, huella=mfa.huella_respaldo('VIEJO234'))
        self.entrar_verificado(self.admin, secreto)
        self.client.post(reverse('cuenta:regenerar'), {'codigo': '000000'})
        self.assertTrue(CodigoRespaldo.objects.filter(huella=mfa.huella_respaldo('VIEJO234')).exists())
        r = self.client.post(reverse('cuenta:regenerar'), {'codigo': mfa.codigo_en(secreto, mfa.paso_actual() + 1)})
        self.assertRedirects(r, reverse('cuenta:codigos'), fetch_redirect_response=False)
        self.assertFalse(CodigoRespaldo.objects.filter(huella=mfa.huella_respaldo('VIEJO234')).exists())
        self.assertEqual(CodigoRespaldo.objects.filter(usuario=self.admin).count(), 10)

    def test_desactivar_solo_si_el_rol_no_lo_exige(self):
        secreto = self.activar(self.admin)
        self.entrar_verificado(self.admin, secreto)
        self.client.post(reverse('cuenta:desactivar'), {'codigo': mfa.codigo_en(secreto, mfa.paso_actual() + 1)})
        self.assertTrue(FactorTOTP.objects.filter(usuario=self.admin).exists())
        self.client.logout()
        secreto = self.activar(self.operativo)
        self.entrar_verificado(self.operativo, secreto)
        self.client.post(reverse('cuenta:desactivar'), {'codigo': mfa.codigo_en(secreto, mfa.paso_actual() + 1)})
        self.assertFalse(FactorTOTP.objects.filter(usuario=self.operativo).exists())
        self.assertEqual(self.client.get('/gestion/').status_code, 200)

    def test_administrador_restablece_mfa_de_otra_persona(self):
        otro = Usuario.objects.create_user('admin_c', password=CLAVE)
        PerfilUsuario.objects.create(usuario=otro, rol=roles.ADMIN_COMUNIDAD)
        self.activar(otro)
        CodigoRespaldo.objects.create(usuario=otro, huella='x' * 64)
        secreto = self.activar(self.admin)
        self.entrar_verificado(self.admin, secreto)
        r = self.client.get(reverse('accesos:editar', args=[otro.pk]))
        self.assertContains(r, 'Restablecer')
        self.client.post(reverse('accesos:restablecer_mfa', args=[otro.pk]))
        self.assertFalse(FactorTOTP.objects.filter(usuario=otro).exists())
        self.assertFalse(CodigoRespaldo.objects.filter(usuario=otro).exists())
        self.assertTrue(RegistroAuditoria.objects.filter(afectado=otro, accion__icontains='Restableció la verificación').exists())
        # Sin permiso de gestionar usuarios no se puede.
        self.client.logout()
        self.entrar(self.operativo)
        self.assertEqual(self.client.post(reverse('accesos:restablecer_mfa', args=[self.admin.pk])).status_code, 403)
        # La persona restablecida debe activarla de nuevo al entrar.
        self.client.logout()
        self.entrar(otro)
        self.assertTrue(self.client.get('/gestion/')['Location'].startswith(reverse('cuenta:configurar')))

    def test_pagina_de_seguridad(self):
        self.entrar(self.operativo)
        r = self.client.get(reverse('cuenta:seguridad'))
        self.assertContains(r, 'Verificación en dos pasos')
        self.assertContains(r, reverse('cuenta:configurar'))


class RevisionDespliegueTests(TestCase):
    def ids(self):
        return [m.id for m in run_checks(include_deployment_checks=True, tags=['security'])]

    def test_advierte_si_mfa_no_es_obligatorio(self):
        with override_settings(VITA_MFA_OBLIGATORIO=False):
            self.assertIn('accesos.W001', self.ids())
        with override_settings(VITA_MFA_OBLIGATORIO=True):
            self.assertNotIn('accesos.W001', self.ids())
