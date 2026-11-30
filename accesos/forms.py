from django import forms
from django.contrib.auth import get_user_model, password_validation

from comunidades.models import Comunidad
from . import roles

Usuario = get_user_model()


class DatosUsuarioForm(forms.Form):
    """Datos de una persona del equipo interno: identidad, rol y comunidades."""

    first_name = forms.CharField(label='Nombre', max_length=150)
    last_name = forms.CharField(label='Apellido', max_length=150, required=False)
    email = forms.EmailField(label='Correo', required=False)
    cargo = forms.CharField(label='Cargo', max_length=100, required=False)
    rol = forms.ChoiceField(label='Rol', choices=roles.CHOICES, widget=forms.RadioSelect)
    comunidades = forms.ModelMultipleChoiceField(
        label='Comunidades asignadas', queryset=Comunidad.objects.order_by('nombre'), required=False,
        widget=forms.CheckboxSelectMultiple,
        help_text='No aplica al Administrador general, que ve todas.')

    def clean(self):
        datos = super().clean()
        rol = datos.get('rol')
        if rol and not roles.ROLES[rol]['global'] and not datos.get('comunidades'):
            self.add_error('comunidades', 'Asigna al menos una comunidad para este rol.')
        if rol and roles.ROLES[rol]['global']:
            datos['comunidades'] = Comunidad.objects.none()
        return datos


class NuevoUsuarioForm(DatosUsuarioForm):
    username = forms.CharField(label='Nombre de usuario', max_length=150)
    clave = forms.CharField(label='Contraseña inicial', widget=forms.PasswordInput, strip=False)
    clave2 = forms.CharField(label='Repetir contraseña', widget=forms.PasswordInput, strip=False)

    field_order = ['username', 'first_name', 'last_name', 'email', 'cargo', 'rol', 'comunidades', 'clave', 'clave2']

    def clean_username(self):
        nombre = self.cleaned_data['username'].strip()
        if Usuario.objects.filter(username__iexact=nombre).exists():
            raise forms.ValidationError('Ese nombre de usuario ya está en uso.')
        return nombre

    def clean(self):
        datos = super().clean()
        clave, clave2 = datos.get('clave'), datos.get('clave2')
        if clave and clave2 and clave != clave2:
            self.add_error('clave2', 'Las contraseñas no coinciden.')
        elif clave:
            try:
                password_validation.validate_password(
                    clave, Usuario(username=datos.get('username', ''), first_name=datos.get('first_name', ''),
                                   email=datos.get('email', '')))
            except forms.ValidationError as error:
                self.add_error('clave', error)
        return datos


class ClaveForm(forms.Form):
    clave = forms.CharField(label='Nueva contraseña', widget=forms.PasswordInput, strip=False)
    clave2 = forms.CharField(label='Repetir contraseña', widget=forms.PasswordInput, strip=False)

    def __init__(self, *args, usuario=None, **kwargs):
        self.usuario = usuario
        super().__init__(*args, **kwargs)

    def clean(self):
        datos = super().clean()
        clave, clave2 = datos.get('clave'), datos.get('clave2')
        if clave and clave2 and clave != clave2:
            self.add_error('clave2', 'Las contraseñas no coinciden.')
        elif clave:
            try:
                password_validation.validate_password(clave, self.usuario)
            except forms.ValidationError as error:
                self.add_error('clave', error)
        return datos
