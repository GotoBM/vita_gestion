from datetime import timedelta

from django import forms
from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.utils import timezone

from comunidades.models import Comunidad, Unidad
from residentes.models import Residente
from .models import ComentarioIncidencia, FotoIncidencia, Incidencia

MAX_FOTOS_POR_CARGA = 6
MAX_BYTES_FOTO = 5 * 1024 * 1024  # 5 MB

# Firma (primeros bytes) de cada formato permitido: no basta con la extensión.
FIRMAS_IMAGEN = {
    '.jpg': (b'\xff\xd8\xff',),
    '.jpeg': (b'\xff\xd8\xff',),
    '.png': (b'\x89PNG\r\n\x1a\n',),
    '.webp': (b'RIFF',),
}


FIRMAS_IMAGEN_Y_PDF = {**FIRMAS_IMAGEN, '.pdf': (b'%PDF-',)}


def validar_archivo(archivo, firmas=FIRMAS_IMAGEN):
    nombre = archivo.name.lower()
    extension = '.' + nombre.rsplit('.', 1)[-1] if '.' in nombre else ''
    if extension not in firmas:
        permitidos = 'imágenes JPG, PNG o WEBP' + (' y documentos PDF' if '.pdf' in firmas else '')
        raise ValidationError(f'"{archivo.name}": solo se aceptan {permitidos}.')
    if archivo.size > MAX_BYTES_FOTO:
        raise ValidationError(f'"{archivo.name}" supera el máximo de 5 MB.')
    inicio = archivo.read(12)
    archivo.seek(0)
    es_valida = any(inicio.startswith(firma) for firma in firmas[extension])
    if extension == '.webp':
        es_valida = es_valida and inicio[8:12] == b'WEBP'
    if not es_valida:
        tipo = 'un PDF válido' if extension == '.pdf' else 'una imagen válida'
        raise ValidationError(f'"{archivo.name}" no es {tipo}.')


def validar_foto(archivo):
    validar_archivo(archivo, FIRMAS_IMAGEN)


class EntradaMultiplesArchivos(forms.ClearableFileInput):
    allow_multiple_selected = True


class CampoMultiplesFotos(forms.FileField):
    """Campo que acepta varios archivos a la vez (patrón recomendado en la documentación de Django).

    Por defecto solo imágenes; con `permitir_pdf=True` acepta también certificados en PDF.
    """

    def __init__(self, *args, permitir_pdf=False, **kwargs):
        self.firmas = FIRMAS_IMAGEN_Y_PDF if permitir_pdf else FIRMAS_IMAGEN
        acepta = 'image/jpeg,image/png,image/webp' + (',application/pdf' if permitir_pdf else '')
        kwargs.setdefault('widget', EntradaMultiplesArchivos(attrs={'accept': acepta}))
        kwargs.setdefault('required', False)
        super().__init__(*args, **kwargs)

    def clean(self, data, initial=None):
        archivos = data if isinstance(data, (list, tuple)) else ([data] if data else [])
        archivos = [super(CampoMultiplesFotos, self).clean(a, initial) for a in archivos]
        if self.required and not archivos:
            raise ValidationError('Adjunta al menos un archivo.')
        if len(archivos) > MAX_FOTOS_POR_CARGA:
            raise ValidationError(f'Puedes subir hasta {MAX_FOTOS_POR_CARGA} archivos por vez.')
        errores = []
        for archivo in archivos:
            try:
                validar_archivo(archivo, self.firmas)
            except ValidationError as error:
                errores.extend(error.messages)
        if errores:
            raise ValidationError(errores)
        return archivos


class SelectUnidad(forms.Select):
    """Agrega data-comunidad a cada opción para filtrarlas en el navegador."""

    def create_option(self, name, value, label, selected, index, subindex=None, attrs=None):
        opcion = super().create_option(name, value, label, selected, index, subindex, attrs)
        unidad = getattr(value, 'instance', None)
        if unidad is not None:
            opcion['attrs']['data-comunidad'] = unidad.comunidad_id
        return opcion


def nombre_usuario(usuario):
    return usuario.get_full_name() or usuario.username


class IncidenciaForm(forms.ModelForm):
    fotos = CampoMultiplesFotos(label='Fotografías', help_text='JPG, PNG o WEBP; hasta 6 imágenes de 5 MB cada una.')

    class Meta:
        model = Incidencia
        fields = [
            'titulo', 'comunidad', 'unidad', 'ubicacion', 'categoria', 'prioridad', 'descripcion',
            'fecha_reporte', 'origen', 'residente', 'reportante_nombre', 'responsable',
        ]
        widgets = {
            'descripcion': forms.Textarea(attrs={'rows': 4}),
            'unidad': SelectUnidad,
            'fecha_reporte': forms.DateTimeInput(attrs={'type': 'datetime-local'}, format='%Y-%m-%dT%H:%M'),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        if self.instance.pk:
            del self.fields['fotos']  # al editar, las fotos se agregan desde la ficha
        else:
            self.initial.setdefault('fecha_reporte', timezone.localtime().strftime('%Y-%m-%dT%H:%M'))
        self.fields['fecha_reporte'].input_formats = ['%Y-%m-%dT%H:%M', '%Y-%m-%d %H:%M']

        comunidades = Comunidad.objects.filter(estado='activa')
        if self.instance.pk:
            comunidades = comunidades | Comunidad.objects.filter(pk=self.instance.comunidad_id)
        self.fields['comunidad'].queryset = comunidades.distinct().order_by('nombre')

        self.fields['unidad'].queryset = Unidad.objects.select_related('comunidad').order_by(
            'comunidad__nombre', 'torre', 'identificador')
        self.fields['unidad'].label_from_instance = lambda u: (
            f'{u.comunidad.nombre} · {u.identificador}' + (f' · Torre {u.torre}' if u.torre else ''))

        self.fields['residente'].queryset = Residente.objects.filter(estado='activo')
        usuarios = get_user_model().objects.filter(is_active=True).order_by('first_name', 'username')
        self.fields['responsable'].queryset = usuarios
        self.fields['responsable'].label_from_instance = nombre_usuario

    def clean(self):
        datos = super().clean()
        comunidad, unidad = datos.get('comunidad'), datos.get('unidad')
        if comunidad and unidad and unidad.comunidad_id != comunidad.pk:
            self.add_error('unidad', 'La unidad no pertenece a la comunidad seleccionada.')
        if datos.get('origen') == Incidencia.Origen.RESIDENTE and not (
                datos.get('residente') or datos.get('reportante_nombre', '').strip()):
            self.add_error('residente', 'Indica qué residente reporta o escribe su nombre.')
        fecha = datos.get('fecha_reporte')
        if fecha and fecha > timezone.now() + timedelta(minutes=5):
            self.add_error('fecha_reporte', 'La fecha del reporte no puede estar en el futuro.')
        return datos


class FotosForm(forms.Form):
    fotos = CampoMultiplesFotos(label='Fotografías', required=True)
    tipo = forms.ChoiceField(choices=FotoIncidencia.Tipo.choices, initial=FotoIncidencia.Tipo.EVIDENCIA)
    descripcion = forms.CharField(max_length=200, required=False)


class ComentarioForm(forms.ModelForm):
    class Meta:
        model = ComentarioIncidencia
        fields = ['texto']
        widgets = {'texto': forms.Textarea(attrs={'rows': 3, 'placeholder': 'Escribe un comentario o avance…'})}
        labels = {'texto': ''}


class CambioEstadoForm(forms.Form):
    estado = forms.ChoiceField(choices=Incidencia.Estado.choices)
    justificacion = forms.CharField(required=False, max_length=1000)

    def clean(self):
        datos = super().clean()
        if datos.get('estado') == Incidencia.Estado.NO_PROCEDE and not datos.get('justificacion', '').strip():
            self.add_error('justificacion', 'Para marcar "No procede" debes escribir la justificación.')
        return datos
