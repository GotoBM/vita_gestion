from django import forms
from django.contrib.auth import get_user_model
from django.utils import timezone

from comunidades.models import Comunidad
from proveedores.models import Proveedor
from incidencias.forms import CampoMultiplesFotos
from .models import ArchivoMantencion, Mantencion, PlanMantencion


def nombre_usuario(usuario):
    return usuario.get_full_name() or usuario.username


def proveedores_activos(actual_id=None):
    qs = Proveedor.objects.filter(estado='activo')
    if actual_id:
        qs = qs | Proveedor.objects.filter(pk=actual_id)
    return qs.distinct().order_by('nombre')


def completar_proveedor(datos):
    """Si se elige un proveedor registrado, su nombre llena el campo de texto."""
    if datos.get('proveedor_registrado'):
        datos['proveedor'] = datos['proveedor_registrado'].nombre_visible
    return datos


def usuarios_activos():
    return get_user_model().objects.filter(is_active=True).order_by('first_name', 'username')


class PlanForm(forms.ModelForm):
    class Meta:
        model = PlanMantencion
        fields = [
            'nombre', 'comunidad', 'instalacion', 'categoria', 'tipo', 'descripcion',
            'frecuencia', 'intervalo_meses', 'fecha_inicio', 'dias_aviso',
            'responsable', 'proveedor_registrado', 'proveedor', 'presupuesto', 'requiere_autorizacion', 'activo',
        ]
        widgets = {
            'fecha_inicio': forms.DateInput(attrs={'type': 'date'}, format='%Y-%m-%d'),
            'descripcion': forms.Textarea(attrs={'rows': 3}),
            'intervalo_meses': forms.NumberInput(attrs={'min': 1, 'max': 60}),
            'presupuesto': forms.NumberInput(attrs={'min': 0, 'step': 1000}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        comunidades = Comunidad.objects.filter(estado='activa')
        if self.instance.pk:
            comunidades = comunidades | Comunidad.objects.filter(pk=self.instance.comunidad_id)
        else:
            del self.fields['activo']
            self.initial.setdefault('fecha_inicio', timezone.localdate().strftime('%Y-%m-%d'))
        self.fields['comunidad'].queryset = comunidades.distinct().order_by('nombre')
        self.fields['responsable'].queryset = usuarios_activos()
        self.fields['responsable'].label_from_instance = nombre_usuario
        self.fields['proveedor_registrado'].queryset = proveedores_activos(self.instance.proveedor_registrado_id)

    def clean(self):
        datos = completar_proveedor(super().clean())
        if datos.get('frecuencia') == PlanMantencion.Frecuencia.PERSONALIZADA:
            meses = datos.get('intervalo_meses')
            if not meses or not 1 <= meses <= 60:
                self.add_error('intervalo_meses', 'Indica cada cuántos meses (entre 1 y 60).')
        else:
            datos['intervalo_meses'] = None
        inicio = datos.get('fecha_inicio')
        if not self.instance.pk and inicio and inicio < timezone.localdate():
            self.add_error('fecha_inicio', 'La primera fecha no puede estar en el pasado.')
        return datos


class MantencionForm(forms.ModelForm):
    """Ajustes de una fecha puntual (reprogramar, cambiar responsable)."""

    class Meta:
        model = Mantencion
        fields = ['fecha_programada', 'responsable', 'proveedor_registrado', 'proveedor']
        widgets = {'fecha_programada': forms.DateInput(attrs={'type': 'date'}, format='%Y-%m-%d')}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['responsable'].queryset = usuarios_activos()
        self.fields['responsable'].label_from_instance = nombre_usuario
        self.fields['proveedor_registrado'].queryset = proveedores_activos(self.instance.proveedor_registrado_id)
        self.fields['proveedor'].label = 'Otro proveedor (no registrado)'

    def clean(self):
        return completar_proveedor(super().clean())


class EjecucionForm(forms.ModelForm):
    """Registro de la intervención al terminar el trabajo."""

    class Meta:
        model = Mantencion
        fields = ['fecha_ejecucion', 'tecnico', 'costo', 'observaciones']
        widgets = {
            'fecha_ejecucion': forms.DateInput(attrs={'type': 'date'}, format='%Y-%m-%d'),
            'observaciones': forms.Textarea(attrs={'rows': 3}),
            'costo': forms.NumberInput(attrs={'min': 0, 'step': 1000}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['fecha_ejecucion'].required = True
        self.fields['observaciones'].required = True
        if not self.instance.fecha_ejecucion:
            self.initial.setdefault('fecha_ejecucion', timezone.localdate().strftime('%Y-%m-%d'))

    def clean_fecha_ejecucion(self):
        fecha = self.cleaned_data['fecha_ejecucion']
        if fecha > timezone.localdate():
            raise forms.ValidationError('La fecha de ejecución no puede estar en el futuro.')
        return fecha


class ArchivosForm(forms.Form):
    archivos = CampoMultiplesFotos(label='Archivos', required=True, permitir_pdf=True)
    tipo = forms.ChoiceField(choices=ArchivoMantencion.Tipo.choices)
    descripcion = forms.CharField(max_length=200, required=False)


class CancelarForm(forms.Form):
    motivo = forms.CharField(max_length=1000)
