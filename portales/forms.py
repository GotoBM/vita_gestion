from django import forms

from incidencias.forms import CampoMultiplesFotos
from incidencias.models import Incidencia
from residentes.models import Residente
from .models import PermisoComite

MAX_FOTOS_RESIDENTE = 3


class IncidenciaResidenteForm(forms.ModelForm):
    """Reporte desde el portal: la comunidad sale de la unidad elegida, que debe ser del residente."""

    unidad = forms.ModelChoiceField(queryset=None, label='Unidad', empty_label=None)
    fotos = CampoMultiplesFotos(label='Fotografías (opcional)', help_text=f'Hasta {MAX_FOTOS_RESIDENTE} imágenes JPG, PNG o WebP.')

    class Meta:
        model = Incidencia
        fields = ['unidad', 'categoria', 'titulo', 'ubicacion', 'descripcion']
        widgets = {'descripcion': forms.Textarea(attrs={'rows': 5, 'maxlength': 2000})}
        labels = {'titulo': 'Qué pasa (en pocas palabras)'}
        help_texts = {'ubicacion': 'Dónde está el problema. Ej.: baño de mi departamento, pasillo piso 3, estacionamiento 12.'}

    def __init__(self, *args, relaciones=(), **kwargs):
        super().__init__(*args, **kwargs)
        unidades = {r.unidad_id: r.unidad for r in relaciones}
        from comunidades.models import Unidad
        self.fields['unidad'].queryset = Unidad.objects.filter(pk__in=unidades).select_related('comunidad').order_by(
            'comunidad__nombre', 'torre', 'identificador')
        self.fields['unidad'].label_from_instance = lambda u: (
            f'{u.comunidad.nombre} · {u.identificador}' + (f' (torre {u.torre})' if u.torre else ''))
        self.fields['categoria'].choices = [('', 'Selecciona una categoría')] + list(Incidencia.Categoria.choices)

    def clean_descripcion(self):
        return self.cleaned_data['descripcion'].strip()[:2000]

    def clean_fotos(self):
        fotos = self.cleaned_data.get('fotos') or []
        if len(fotos) > MAX_FOTOS_RESIDENTE:
            raise forms.ValidationError(f'Puedes adjuntar hasta {MAX_FOTOS_RESIDENTE} fotografías.')
        return fotos


class PerfilResidenteForm(forms.ModelForm):
    class Meta:
        model = Residente
        fields = ['correo', 'telefono', 'recibe_correos']
        labels = {'correo': 'Correo electrónico', 'telefono': 'Teléfono'}
        help_texts = {'correo': 'Aquí te llegan los comunicados de tu comunidad.'}


class PermisoComiteForm(forms.ModelForm):
    class Meta:
        model = PermisoComite
        fields = list(PermisoComite.SECCIONES)
