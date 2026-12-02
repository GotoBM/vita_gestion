from datetime import timedelta

from django import forms
from django.core.exceptions import ValidationError
from django.utils import timezone

from accesos.alcance import comunidades_visibles
from comunidades.models import Unidad
from documentos.forms import CampoDocumentos
from .models import Comunicado

MAX_ADJUNTOS = 5
MAX_BYTES_ADJUNTOS = 10 * 1024 * 1024  # en total: viajan en cada correo


class ComunicadoForm(forms.ModelForm):
    adjuntos = CampoDocumentos(
        label='Adjuntar archivos', required=False,
        help_text=f'PDF, DOCX, XLSX, JPG o PNG. Hasta {MAX_ADJUNTOS} archivos y 10 MB en total (se adjuntan al correo).')

    class Meta:
        model = Comunicado
        fields = ['titulo', 'tipo', 'prioridad', 'comunidades', 'publico', 'unidades', 'contenido',
                  'publicar_en', 'expira', 'canal_portal', 'canal_correo']
        widgets = {
            'comunidades': forms.CheckboxSelectMultiple,
            'unidades': forms.SelectMultiple(attrs={'size': 8}),
            'contenido': forms.Textarea(attrs={'rows': 9}),
            'publicar_en': forms.DateTimeInput(attrs={'type': 'datetime-local'}, format='%Y-%m-%dT%H:%M'),
            'expira': forms.DateInput(attrs={'type': 'date'}, format='%Y-%m-%d'),
        }

    def __init__(self, *args, usuario=None, **kwargs):
        super().__init__(*args, **kwargs)
        comunidades = comunidades_visibles(usuario).filter(estado='activa').order_by('nombre')
        if self.instance.pk:  # conservar las ya elegidas aunque hoy estén inactivas
            comunidades = (comunidades | comunidades_visibles(usuario).filter(
                pk__in=self.instance.comunidades.values('pk'))).distinct().order_by('nombre')
        self.fields['comunidades'].queryset = comunidades
        self.fields['unidades'].queryset = Unidad.objects.filter(
            comunidad__in=comunidades_visibles(usuario), activa=True).select_related('comunidad').order_by(
            'comunidad__nombre', 'torre', 'identificador')
        self.fields['unidades'].label_from_instance = lambda u: (
            f'{u.comunidad.nombre} · {u.identificador}' + (f' (torre {u.torre})' if u.torre else ''))
        self.fields['unidades'].help_text = 'Solo si eliges «Unidades seleccionadas». Ctrl o Cmd para elegir varias.'
        self.fields['contenido'].help_text = 'Texto simple. No incluyas datos personales de residentes.'

    def clean_publicar_en(self):
        fecha = self.cleaned_data.get('publicar_en')
        if fecha and fecha < timezone.now() - timedelta(minutes=5):
            raise ValidationError('Esa fecha ya pasó. Déjala vacía para publicar apenas se envíe.')
        return fecha

    def clean_adjuntos(self):
        nuevos = self.cleaned_data.get('adjuntos') or []
        existentes = list(self.instance.adjuntos.all()) if self.instance.pk else []
        if len(existentes) + len(nuevos) > MAX_ADJUNTOS:
            raise ValidationError(f'Un comunicado puede tener hasta {MAX_ADJUNTOS} archivos adjuntos.')
        total = sum(a.tamano for a in existentes) + sum(a.size for a in nuevos)
        if total > MAX_BYTES_ADJUNTOS:
            raise ValidationError('Los adjuntos superan los 10 MB en total.')
        return nuevos

    def clean(self):
        datos = super().clean()
        if not datos.get('canal_portal') and not datos.get('canal_correo'):
            raise ValidationError('Elige al menos un canal: portal o correo electrónico.')
        comunidades = datos.get('comunidades')
        if datos.get('publico') == Comunicado.Publico.UNIDADES:
            unidades = datos.get('unidades')
            if not unidades:
                self.add_error('unidades', 'Elige al menos una unidad.')
            elif comunidades is not None:
                ajenas = [u for u in unidades if u.comunidad not in comunidades]
                if ajenas:
                    self.add_error('unidades', 'Hay unidades de comunidades que no marcaste: '
                                   + ', '.join(f'{u.identificador} ({u.comunidad.nombre})' for u in ajenas[:3]) + '.')
        else:
            datos['unidades'] = Unidad.objects.none()
        expira, publicar_en = datos.get('expira'), datos.get('publicar_en')
        desde = timezone.localtime(publicar_en).date() if publicar_en else timezone.localdate()
        if expira and expira < desde:
            self.add_error('expira', 'Debe ser igual o posterior a la fecha de publicación.')
        return datos


class RechazoForm(forms.Form):
    motivo = forms.CharField(label='Motivo', max_length=300)
