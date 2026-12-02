from pathlib import Path

from django import forms
from django.core.exceptions import ValidationError
from django.utils import timezone

from accesos.alcance import comunidades_visibles, documentos_de, limitar_comunidades
from comunidades.models import Unidad
from documentos.models import Documento
from proveedores.models import Proveedor
from .models import Importacion, Movimiento
from .servicio import categorias_visibles

FECHA = {'type': 'date'}


class MovimientoForm(forms.ModelForm):
    class Meta:
        model = Movimiento
        fields = ['comunidad', 'tipo', 'categoria', 'descripcion', 'monto', 'fecha', 'vence', 'estado', 'fecha_pago',
                  'unidad', 'proveedor', 'numero_documento', 'documento', 'observaciones']
        widgets = {
            'fecha': forms.DateInput(attrs=FECHA, format='%Y-%m-%d'),
            'vence': forms.DateInput(attrs=FECHA, format='%Y-%m-%d'),
            'fecha_pago': forms.DateInput(attrs=FECHA, format='%Y-%m-%d'),
            'monto': forms.NumberInput(attrs={'min': 1, 'step': 1, 'inputmode': 'numeric'}),
            'observaciones': forms.Textarea(attrs={'rows': 3}),
        }

    def __init__(self, *args, usuario=None, **kwargs):
        super().__init__(*args, **kwargs)
        limitar_comunidades(self, usuario)
        self.fields['comunidad'].empty_label = 'Selecciona una comunidad'
        self.fields['estado'].choices = [c for c in Movimiento.Estado.choices if c[0] != Movimiento.Estado.ANULADO]
        categorias = categorias_visibles(usuario).filter(activa=True)
        if self.instance.pk:
            categorias = categorias | categorias_visibles(usuario).filter(pk=self.instance.categoria_id)
        self.fields['categoria'].queryset = categorias.distinct().order_by('tipo', 'orden', 'nombre')
        self.fields['categoria'].empty_label = 'Selecciona una categoría'
        self.fields['unidad'].queryset = Unidad.objects.filter(
            comunidad__in=comunidades_visibles(usuario)).select_related('comunidad').order_by(
            'comunidad__nombre', 'torre', 'identificador')
        self.fields['unidad'].label_from_instance = lambda u: (
            f'{u.comunidad.nombre} · {u.identificador}' + (f' (torre {u.torre})' if u.torre else ''))
        proveedores = Proveedor.objects.filter(estado=Proveedor.Estado.ACTIVO)
        if self.instance.proveedor_id:
            proveedores = proveedores | Proveedor.objects.filter(pk=self.instance.proveedor_id)
        self.fields['proveedor'].queryset = proveedores.distinct().order_by('nombre')
        self.fields['documento'].queryset = documentos_de(usuario).exclude(
            estado=Documento.Estado.ARCHIVADO).select_related('comunidad').order_by('-actualizado')
        self.fields['documento'].label_from_instance = lambda d: f'{d.codigo} · {d.nombre}'
        self.fields['documento'].help_text = 'Factura, boleta o contrato subido en Documentos.'

    def clean(self):
        datos = super().clean()
        tipo, categoria, comunidad = datos.get('tipo'), datos.get('categoria'), datos.get('comunidad')
        if tipo and categoria and categoria.tipo != tipo:
            self.add_error('categoria', f'«{categoria}» es una categoría de {categoria.get_tipo_display().lower()}s.')
        unidad = datos.get('unidad')
        if unidad and comunidad and unidad.comunidad_id != comunidad.pk:
            self.add_error('unidad', 'La unidad no pertenece a la comunidad elegida.')
        documento = datos.get('documento')
        if documento and comunidad and documento.comunidad_id not in (None, comunidad.pk):
            self.add_error('documento', 'El documento es de otra comunidad.')
        if datos.get('estado') == Movimiento.Estado.PAGADO:
            if not datos.get('fecha_pago'):
                datos['fecha_pago'] = timezone.localdate()
        else:
            datos['fecha_pago'] = None
        return datos


class PagoForm(forms.Form):
    fecha_pago = forms.DateField(label='Fecha de pago', widget=forms.DateInput(attrs=FECHA, format='%Y-%m-%d'))

    def clean_fecha_pago(self):
        fecha = self.cleaned_data['fecha_pago']
        if fecha > timezone.localdate():
            raise ValidationError('La fecha de pago no puede ser futura.')
        return fecha


class AnularForm(forms.Form):
    motivo = forms.CharField(label='Motivo', max_length=300)


class ImportarForm(forms.Form):
    comunidad = forms.ModelChoiceField(queryset=None, label='Comunidad', empty_label='Selecciona una comunidad')
    fuente = forms.ChoiceField(label='Origen de los datos', choices=Importacion.Fuente.choices)
    archivo = forms.FileField(label='Archivo CSV', widget=forms.ClearableFileInput(attrs={'accept': '.csv'}))

    def __init__(self, *args, usuario=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['comunidad'].queryset = comunidades_visibles(usuario).order_by('nombre')

    def clean_archivo(self):
        archivo = self.cleaned_data['archivo']
        if Path(archivo.name).suffix.lower() != '.csv':
            raise ValidationError('Sube un archivo .csv (en Excel: Guardar como → CSV UTF-8).')
        return archivo


class PresupuestoForm(forms.Form):
    """Un campo por categoría visible: monto anual en pesos."""

    def __init__(self, *args, categorias=(), iniciales=None, **kwargs):
        super().__init__(*args, **kwargs)
        iniciales = iniciales or {}
        self.categorias = list(categorias)
        for c in self.categorias:
            self.fields[f'cat_{c.pk}'] = forms.IntegerField(
                label=c.nombre, min_value=0, max_value=10**13, required=False, initial=iniciales.get(c.pk, 0),
                widget=forms.NumberInput(attrs={'min': 0, 'step': 1000, 'inputmode': 'numeric'}))

    def montos(self):
        return {c.pk: self.cleaned_data.get(f'cat_{c.pk}') or 0 for c in self.categorias}

    def filas(self):
        return [(c, self[f'cat_{c.pk}']) for c in self.categorias]
