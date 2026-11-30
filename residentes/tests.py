from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse

from .models import Residente


class FormularioResidenteTests(TestCase):
    def setUp(self):
        get_user_model().objects.create_superuser('admin_res', 'a@example.com', 'test-pass-12345')
        self.client.login(username='admin_res', password='test-pass-12345')

    def test_formulario_nuevo_muestra_campos(self):
        r = self.client.get(reverse('residentes:crear'))
        self.assertEqual(r.status_code, 200)
        self.assertContains(r, 'name="nombres"')
        self.assertContains(r, 'name="apellidos"')
        self.assertContains(r, 'Guardar residente')

    def test_crear_residente_redirige_a_ficha(self):
        r = self.client.post(reverse('residentes:crear'), {
            'nombres': 'Ana', 'apellidos': 'Pérez', 'correo': 'ana@example.com',
            'telefono': '', 'estado': 'activo', 'observaciones': '',
        })
        residente = Residente.objects.get(nombres='Ana')
        self.assertRedirects(r, reverse('residentes:detalle', args=[residente.pk]))

    def test_formulario_editar_trae_datos(self):
        residente = Residente.objects.create(nombres='Luis', apellidos='Soto')
        r = self.client.get(reverse('residentes:editar', args=[residente.pk]))
        self.assertEqual(r.status_code, 200)
        self.assertContains(r, 'value="Luis"')
