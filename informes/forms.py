from django import forms
from django.contrib.auth import get_user_model
from django.contrib.auth.models import Permission
from django.db.models import Q

from accesos import roles
from accesos.alcance import comunidades_visibles, limitar_comunidades
from .models import InformeProgramado


def candidatos():
    """Equipo interno activo con permiso para ver informes (por su rol o directamente)."""
    permiso = Permission.objects.get(content_type__app_label='informes', codename='generar_informe')
    return get_user_model().objects.filter(is_active=True).filter(
        Q(is_superuser=True) | Q(groups__permissions=permiso) | Q(user_permissions=permiso)).distinct()


def tiene_acceso(usuario, comunidad):
    """Revalida al momento de guardar y de enviar: rol activo, permiso y comunidad asignada."""
    return (usuario.is_active and usuario.has_perm('informes.generar_informe')
            and comunidades_visibles(usuario).filter(pk=comunidad.pk).exists())


class InformeProgramadoForm(forms.ModelForm):
    class Meta:
        model = InformeProgramado
        fields = ['nombre', 'comunidad', 'dia', 'destinatarios', 'activo']
        widgets = {
            'destinatarios': forms.CheckboxSelectMultiple,
            'dia': forms.NumberInput(attrs={'min': 1, 'max': 28}),
        }

    def __init__(self, *args, usuario=None, **kwargs):
        super().__init__(*args, **kwargs)
        limitar_comunidades(self, usuario)
        self.fields['comunidad'].empty_label = 'Selecciona una comunidad'
        visibles = comunidades_visibles(usuario)
        # Solo personas que comparten alguna comunidad con quien programa (o globales).
        self.fields['destinatarios'].queryset = candidatos().filter(
            Q(is_superuser=True) | Q(perfil__rol=roles.ADMIN_GENERAL) | Q(perfil__comunidades__in=visibles)
        ).distinct().order_by('first_name', 'last_name', 'username')
        self.fields['destinatarios'].label_from_instance = lambda u: (
            f'{u.get_full_name() or u.username}' + (f' · {u.email}' if u.email else ' · sin correo'))
        if not self.instance.pk:
            self.fields['nombre'].initial = 'Informe mensual'

    def clean(self):
        datos = super().clean()
        comunidad = datos.get('comunidad')
        if comunidad:
            sin_acceso = [u for u in datos.get('destinatarios') or [] if not tiene_acceso(u, comunidad)]
            if sin_acceso:
                self.add_error('destinatarios', 'No tienen acceso a ' + comunidad.nombre + ': ' + ', '.join(
                    u.get_full_name() or u.username for u in sin_acceso) + '.')
            sin_correo = [u for u in datos.get('destinatarios') or [] if not u.email]
            if sin_correo:
                self.add_error('destinatarios', 'No tienen correo registrado: ' + ', '.join(
                    u.get_full_name() or u.username for u in sin_correo) + '.')
        return datos
