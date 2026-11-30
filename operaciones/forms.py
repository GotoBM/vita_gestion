from django import forms
from django.contrib.auth import get_user_model

from comunidades.models import Comunidad
from proveedores.models import Proveedor
from .models import ComentarioTarea, Tarea


class TareaForm(forms.ModelForm):
    class Meta:
        model = Tarea
        fields = [
            'titulo', 'comunidad', 'categoria', 'prioridad',
            'tipo_responsable', 'responsable', 'proveedor', 'proveedor_externo',
            'fecha_inicio', 'fecha_limite', 'requiere_revision', 'descripcion',
        ]
        widgets = {
            'fecha_inicio': forms.DateInput(attrs={'type': 'date'}, format='%Y-%m-%d'),
            'fecha_limite': forms.DateInput(attrs={'type': 'date'}, format='%Y-%m-%d'),
            'descripcion': forms.Textarea(attrs={'rows': 4}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        comunidades = Comunidad.objects.filter(estado='activa')
        if self.instance.pk:
            # Conserva la comunidad original aunque hoy esté inactiva
            comunidades = comunidades | Comunidad.objects.filter(pk=self.instance.comunidad_id)
        self.fields['comunidad'].queryset = comunidades.distinct().order_by('nombre')

        self.fields['responsable'].queryset = get_user_model().objects.filter(is_active=True).order_by(
            'first_name', 'last_name', 'username'
        )
        self.fields['responsable'].label_from_instance = lambda u: u.get_full_name() or u.username

        proveedores = Proveedor.objects.filter(estado='activo')
        if self.instance.pk and self.instance.proveedor_id:
            proveedores = proveedores | Proveedor.objects.filter(pk=self.instance.proveedor_id)
        self.fields['proveedor'].queryset = proveedores.distinct().order_by('nombre')
        self.fields['proveedor_externo'].label = 'Otro proveedor (no registrado)'

    def clean(self):
        datos = super().clean()
        tipo = datos.get('tipo_responsable')
        inicio, limite = datos.get('fecha_inicio'), datos.get('fecha_limite')

        if inicio and limite and limite < inicio:
            self.add_error('fecha_limite', 'La fecha límite no puede ser anterior a la de inicio.')

        if tipo == Tarea.TipoResponsable.EXTERNO:
            proveedor = datos.get('proveedor')
            if proveedor:
                datos['proveedor_externo'] = proveedor.nombre_visible
            elif not datos.get('proveedor_externo', '').strip():
                self.add_error('proveedor', 'Elige un proveedor registrado o escribe el nombre de otro.')
            datos['responsable'] = None
        elif tipo == Tarea.TipoResponsable.INTERNO:
            datos['proveedor_externo'] = ''
            datos['proveedor'] = None
        return datos


class ComentarioForm(forms.ModelForm):
    class Meta:
        model = ComentarioTarea
        fields = ['texto']
        widgets = {'texto': forms.Textarea(attrs={'rows': 3, 'placeholder': 'Escribe un comentario o avance…'})}
        labels = {'texto': ''}


class CambioEstadoForm(forms.Form):
    estado = forms.ChoiceField(choices=Tarea.Estado.choices)
    motivo = forms.CharField(required=False, max_length=1000, widget=forms.Textarea(attrs={'rows': 2}))

    def clean(self):
        datos = super().clean()
        if datos.get('estado') == Tarea.Estado.CANCELADA and not datos.get('motivo', '').strip():
            self.add_error('motivo', 'Para cancelar una tarea debes indicar el motivo.')
        return datos
