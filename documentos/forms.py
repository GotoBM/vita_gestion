import zipfile
from pathlib import Path

from django import forms
from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError

from incidencias.forms import EntradaMultiplesArchivos
from .models import Documento

MAX_BYTES_DOCUMENTO = 10 * 1024 * 1024  # 10 MB
MAX_ARCHIVOS_POR_CARGA = 10

# Formatos iniciales de la especificación. DOCX y XLSX son ZIP: se revisa además su contenido.
FIRMAS = {
    '.pdf': b'%PDF-',
    '.jpg': b'\xff\xd8\xff',
    '.jpeg': b'\xff\xd8\xff',
    '.png': b'\x89PNG\r\n\x1a\n',
    '.docx': b'PK\x03\x04',
    '.xlsx': b'PK\x03\x04',
}
PARTE_PRINCIPAL_OFFICE = {'.docx': 'word/document.xml', '.xlsx': 'xl/workbook.xml'}
ACEPTA = '.pdf,.docx,.xlsx,.jpg,.jpeg,.png'


def validar_documento(archivo):
    extension = Path(archivo.name).suffix.lower()
    if extension not in FIRMAS:
        raise ValidationError(f'"{archivo.name}": solo se aceptan PDF, DOCX, XLSX, JPG o PNG.')
    if archivo.size > MAX_BYTES_DOCUMENTO:
        raise ValidationError(f'"{archivo.name}" supera el máximo de 10 MB.')
    inicio = archivo.read(8)
    archivo.seek(0)
    if not inicio.startswith(FIRMAS[extension]):
        raise ValidationError(f'"{archivo.name}" no corresponde a un archivo {extension[1:].upper()} válido.')
    if extension in PARTE_PRINCIPAL_OFFICE:
        try:
            with zipfile.ZipFile(archivo) as zf:
                nombres = set(zf.namelist())
        except zipfile.BadZipFile:
            nombres = set()
        finally:
            archivo.seek(0)
        if PARTE_PRINCIPAL_OFFICE[extension] not in nombres:
            raise ValidationError(f'"{archivo.name}" no corresponde a un archivo {extension[1:].upper()} válido.')
        if any(n.lower().endswith('vbaproject.bin') for n in nombres):
            raise ValidationError(f'"{archivo.name}" contiene macros y no se acepta.')


class CampoDocumentos(forms.FileField):
    """Uno o varios documentos validados por contenido, no solo por extensión."""

    def __init__(self, *args, multiple=True, **kwargs):
        self.multiple = multiple
        attrs = {'accept': ACEPTA}
        widget = EntradaMultiplesArchivos(attrs=attrs) if multiple else forms.ClearableFileInput(attrs=attrs)
        kwargs.setdefault('widget', widget)
        super().__init__(*args, **kwargs)

    def clean(self, data, initial=None):
        archivos = data if isinstance(data, (list, tuple)) else ([data] if data else [])
        archivos = [super(CampoDocumentos, self).clean(a, initial) for a in archivos]
        if self.required and not archivos:
            raise ValidationError('Adjunta al menos un archivo.')
        if len(archivos) > MAX_ARCHIVOS_POR_CARGA:
            raise ValidationError(f'Puedes subir hasta {MAX_ARCHIVOS_POR_CARGA} archivos por vez.')
        errores = []
        for archivo in archivos:
            try:
                validar_documento(archivo)
            except ValidationError as error:
                errores.extend(error.messages)
        if errores:
            raise ValidationError(errores)
        return archivos if self.multiple else (archivos[0] if archivos else None)


class DatosDocumentoForm(forms.ModelForm):
    class Meta:
        model = Documento
        fields = ['comunidad', 'categoria', 'nombre', 'descripcion', 'etiquetas', 'vence', 'aviso_dias',
                  'visibilidad', 'responsable']
        widgets = {
            'descripcion': forms.Textarea(attrs={'rows': 3}),
            'vence': forms.DateInput(attrs={'type': 'date'}, format='%Y-%m-%d'),
            'etiquetas': forms.TextInput(attrs={'placeholder': 'reglamento, asamblea 2026'}),
            'aviso_dias': forms.NumberInput(attrs={'min': 1, 'max': 365}),
        }

    def __init__(self, *args, comunidad_obligatoria=False, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['comunidad'].empty_label = 'Biblioteca general (todas las comunidades)'
        if comunidad_obligatoria:
            # Solo la administración general carga en la biblioteca común.
            self.fields['comunidad'].required = True
            self.fields['comunidad'].empty_label = 'Selecciona una comunidad'
            self.fields['comunidad'].help_text = ''
        self.fields['responsable'].queryset = get_user_model().objects.filter(
            is_active=True, proveedor__isnull=True).order_by('first_name', 'username')
        self.fields['responsable'].label_from_instance = lambda u: u.get_full_name() or u.username

    def clean_etiquetas(self):
        partes = [p.strip() for p in self.cleaned_data['etiquetas'].split(',') if p.strip()]
        return ', '.join(dict.fromkeys(partes))


class SubirDocumentosForm(DatosDocumentoForm):
    archivos = CampoDocumentos(label='Archivos', required=True,
                               help_text='PDF, DOCX, XLSX, JPG o PNG. Hasta 10 archivos de 10 MB cada uno.')

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['nombre'].required = False
        self.fields['nombre'].help_text = 'Si subes varios archivos, se usa el nombre de cada archivo.'

    def clean(self):
        datos = super().clean()
        archivos = datos.get('archivos') or []
        if len(archivos) == 1 and not datos.get('nombre'):
            datos['nombre'] = Path(archivos[0].name).stem[:200]
        return datos


class NuevaVersionForm(forms.Form):
    archivo = CampoDocumentos(label='Archivo', required=True, multiple=False)
    nota = forms.CharField(label='Qué cambió', max_length=250, required=False)


class RechazoForm(forms.Form):
    motivo = forms.CharField(label='Motivo', max_length=300)
