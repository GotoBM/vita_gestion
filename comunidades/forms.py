
from django import forms

from .models import Comunidad, Unidad


class ComunidadForm(forms.ModelForm):
    class Meta:
        model = Comunidad
        fields = [
            'nombre',
            'tipo',
            'direccion',
            'comuna',
            'region',
            'cantidad_unidades',
            'cantidad_torres',
            'administrador',
            'correo_contacto',
            'telefono_contacto',
            'fecha_inicio',
            'estado',
            'observaciones',
        ]

        widgets = {
            'fecha_inicio': forms.DateInput(
                attrs={'type': 'date'}
            ),
            'observaciones': forms.Textarea(
                attrs={'rows': 3}
            ),
        }


class UnidadForm(forms.ModelForm):
    class Meta:
        model = Unidad
        fields = [
            'identificador',
            'torre',
            'piso',
            'tipo',
        ]

    def clean(self):
        cleaned_data = super().clean()

        identificador = cleaned_data.get('identificador')
        torre = cleaned_data.get('torre') or ''

        if identificador:
            identificador = identificador.strip()
            cleaned_data['identificador'] = identificador

            duplicada = Unidad.objects.filter(
                comunidad=self.comunidad,
                identificador__iexact=identificador,
                torre__iexact=torre
            )

            if self.instance.pk:
                duplicada = duplicada.exclude(pk=self.instance.pk)

            if duplicada.exists():
                self.add_error(
                    'identificador',
                    'Ya existe una unidad con ese identificador y torre.'
                )

        if torre:
            cleaned_data['torre'] = torre.strip()

        return cleaned_data

    def __init__(self, *args, comunidad=None, **kwargs):
        self.comunidad = comunidad or (
            kwargs.get('instance').comunidad
            if kwargs.get('instance')
            else None
        )

        super().__init__(*args, **kwargs)

        self.fields['identificador'].widget.attrs.update({
            'placeholder': 'Ej. 1204'
        })

        self.fields['torre'].widget.attrs.update({
            'placeholder': 'Ej. Torre A'
        })

        self.fields['piso'].widget.attrs.update({
            'placeholder': 'Ej. 12'
        })
