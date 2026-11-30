
from django import forms

from comunidades.models import Unidad
from .models import Residente, RelacionUnidad


class ResidenteForm(forms.ModelForm):
    class Meta:
        model = Residente
        fields = [
            'nombres',
            'apellidos',
            'correo',
            'telefono',
            'estado',
            'observaciones',
        ]

        widgets = {
            'observaciones': forms.Textarea(attrs={'rows': 3}),
        }


class RelacionUnidadForm(forms.ModelForm):
    class Meta:
        model = RelacionUnidad
        fields = [
            'unidad',
            'tipo',
            'fecha_inicio',
            'fecha_termino',
            'observaciones',
        ]

        widgets = {
            'fecha_inicio': forms.DateInput(
                attrs={'type': 'date'}
            ),
            'fecha_termino': forms.DateInput(
                attrs={'type': 'date'}
            ),
        }

    def __init__(self, *args, residente=None, comunidad_id=None, **kwargs):
        super().__init__(*args, **kwargs)

        self.residente = residente or (
            self.instance.residente
            if self.instance.pk
            else None
        )

        # Las relaciones nuevas solo pueden utilizar unidades activas
        # pertenecientes a comunidades activas.
        unidades = Unidad.objects.filter(
            activa=True,
            comunidad__estado='activa'
        ).select_related('comunidad')

        # Permite filtrar por comunidad cuando sea necesario.
        if comunidad_id:
            unidades = unidades.filter(
                comunidad_id=comunidad_id
            )

        # Al editar, conserva disponible la unidad original aunque
        # actualmente esté inactiva o su comunidad esté desactivada.
        if self.instance.pk and self.instance.unidad_id:
            unidades = (
                unidades
                | Unidad.objects.filter(
                    pk=self.instance.unidad_id
                ).select_related('comunidad')
            )

        self.fields['unidad'].queryset = unidades.distinct().order_by(
            'comunidad__nombre',
            'torre',
            'identificador'
        )

        self.fields['unidad'].label_from_instance = (
            lambda unidad:
            f'{unidad.comunidad.nombre} · {unidad.identificador}'
            + (f' · Torre {unidad.torre}' if unidad.torre else '')
            + ('' if unidad.activa else ' · INACTIVA')
        )

    def clean(self):
        cleaned = super().clean()

        unidad = cleaned.get('unidad')
        tipo = cleaned.get('tipo')
        inicio = cleaned.get('fecha_inicio')
        termino = cleaned.get('fecha_termino')

        if inicio and termino and termino < inicio:
            self.add_error(
                'fecha_termino',
                'La fecha de término no puede ser anterior al inicio.'
            )

        # Una relación nueva no puede asignarse a una unidad inactiva.
        # En una edición se permite conservar la unidad original.
        if unidad and not unidad.activa:
            es_unidad_original = (
                self.instance.pk
                and unidad.pk == self.instance.unidad_id
            )

            if not es_unidad_original:
                self.add_error(
                    'unidad',
                    'No puedes asignar una relación nueva a una unidad inactiva.'
                )

        # Evita duplicar relaciones vigentes del mismo tipo.
        if (
            self.residente
            and unidad
            and tipo
            and termino is None
        ):
            duplicada = RelacionUnidad.objects.filter(
                residente=self.residente,
                unidad=unidad,
                tipo=tipo,
                fecha_termino__isnull=True
            )

            if self.instance.pk:
                duplicada = duplicada.exclude(
                    pk=self.instance.pk
                )

            if duplicada.exists():
                self.add_error(
                    'unidad',
                    'Ya existe una relación vigente de este tipo para esa unidad.'
                )

        return cleaned
