from django import forms
from django.contrib.auth import get_user_model, password_validation

from comunidades.models import Comunidad
from incidencias.forms import FIRMAS_IMAGEN_Y_PDF, validar_archivo
from .models import CategoriaProveedor, DocumentoProveedor, EvaluacionProveedor, Proveedor, normalizar_rut


class ProveedorForm(forms.ModelForm):
    class Meta:
        model = Proveedor
        fields = [
            'tipo', 'rut', 'nombre', 'nombre_fantasia', 'contacto', 'correo', 'telefono', 'direccion',
            'categorias', 'comunidades', 'observaciones',
        ]
        widgets = {
            'categorias': forms.CheckboxSelectMultiple,
            'comunidades': forms.CheckboxSelectMultiple,
            'observaciones': forms.Textarea(attrs={'rows': 3}),
            'rut': forms.TextInput(attrs={'placeholder': '76.123.456-7'}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        categorias = CategoriaProveedor.objects.filter(activa=True)
        comunidades = Comunidad.objects.filter(estado='activa')
        if self.instance.pk:  # conserva las ya asignadas aunque hoy estén inactivas
            categorias = categorias | self.instance.categorias.all()
            comunidades = comunidades | self.instance.comunidades.all()
        self.fields['categorias'].queryset = categorias.distinct().order_by('nombre')
        self.fields['comunidades'].queryset = comunidades.distinct().order_by('nombre')

    def clean_rut(self):
        rut = normalizar_rut(self.cleaned_data['rut'])
        if Proveedor.objects.filter(rut=rut).exclude(pk=self.instance.pk).exists():
            raise forms.ValidationError('Ya existe un proveedor con este RUT.')
        return rut


class DocumentoForm(forms.ModelForm):
    class Meta:
        model = DocumentoProveedor
        fields = ['tipo', 'descripcion', 'archivo', 'vence']
        widgets = {'vence': forms.DateInput(attrs={'type': 'date'}, format='%Y-%m-%d'),
                   'archivo': forms.ClearableFileInput(attrs={'accept': 'application/pdf,image/jpeg,image/png,image/webp'})}

    def clean_archivo(self):
        archivo = self.cleaned_data['archivo']
        validar_archivo(archivo, FIRMAS_IMAGEN_Y_PDF)
        return archivo


class EvaluacionForm(forms.ModelForm):
    class Meta:
        model = EvaluacionProveedor
        fields = ['cumplimiento', 'calidad', 'trabajo', 'observaciones']
        widgets = {'cumplimiento': forms.RadioSelect, 'calidad': forms.RadioSelect,
                   'observaciones': forms.Textarea(attrs={'rows': 3})}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for campo in ('cumplimiento', 'calidad'):  # sin la opción vacía "---------"
            self.fields[campo].choices = EvaluacionProveedor.ESCALA


class DesactivarForm(forms.Form):
    motivo = forms.CharField(max_length=250)


class AccesoPortalForm(forms.Form):
    """Crea la cuenta con la que el proveedor entra a su portal limitado."""

    usuario = forms.CharField(label='Nombre de usuario', max_length=150)
    clave = forms.CharField(label='Contraseña', widget=forms.PasswordInput, strip=False)
    clave2 = forms.CharField(label='Repetir contraseña', widget=forms.PasswordInput, strip=False)

    def clean_usuario(self):
        nombre = self.cleaned_data['usuario'].strip()
        if get_user_model().objects.filter(username__iexact=nombre).exists():
            raise forms.ValidationError('Ese nombre de usuario ya está en uso.')
        return nombre

    def clean(self):
        datos = super().clean()
        clave, clave2 = datos.get('clave'), datos.get('clave2')
        if clave and clave2 and clave != clave2:
            self.add_error('clave2', 'Las contraseñas no coinciden.')
        elif clave:
            usuario_temporal = get_user_model()(username=datos.get('usuario', ''))
            try:
                password_validation.validate_password(clave, usuario_temporal)
            except forms.ValidationError as error:
                self.add_error('clave', error)
        return datos
