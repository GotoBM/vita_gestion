"""Importación de movimientos desde CSV (exportaciones de ComunidadFeliz, Swappi o planillas).

No se asume ninguna API externa (ver documentación: integraciones sujetas a validación).
Reglas:
- Se valida todo el archivo antes de guardar: si una fila tiene errores no se importa nada.
- Cada movimiento importado guarda su origen y la importación de la que viene.
- Una fila ya importada (misma columna `id`, o mismo contenido si no hay `id`) se omite.
"""
import csv
import hashlib
import io
import re
from datetime import datetime

from django.db import transaction

from comunidades.models import Unidad
from .models import CategoriaFinanciera, Importacion, Movimiento, Tipo

MAX_BYTES = 2 * 1024 * 1024
MAX_FILAS = 5000
COLUMNAS_OBLIGATORIAS = ['fecha', 'tipo', 'categoria', 'descripcion', 'monto']
COLUMNAS = COLUMNAS_OBLIGATORIAS + ['estado', 'vence', 'fecha_pago', 'unidad', 'documento', 'id']
ALIAS = {'categoría': 'categoria', 'descripción': 'descripcion', 'n° documento': 'documento',
         'folio': 'id', 'fecha pago': 'fecha_pago', 'vencimiento': 'vence'}


class ErrorImportacion(Exception):
    def __init__(self, errores):
        super().__init__('; '.join(errores))
        self.errores = errores


def leer_texto(archivo):
    if archivo.size > MAX_BYTES:
        raise ErrorImportacion(['El archivo supera los 2 MB.'])
    datos = archivo.read()
    for codificacion in ('utf-8-sig', 'cp1252'):
        try:
            return datos.decode(codificacion)
        except UnicodeDecodeError:
            continue
    raise ErrorImportacion(['No se pudo leer el archivo: guárdalo como CSV UTF-8.'])


def parsear_fecha(texto):
    texto = (texto or '').strip()
    if not texto:
        return None
    for formato in ('%d-%m-%Y', '%d/%m/%Y', '%Y-%m-%d'):
        try:
            return datetime.strptime(texto, formato).date()
        except ValueError:
            continue
    raise ValueError(f'fecha «{texto}» no válida (usa dd-mm-aaaa)')


def parsear_monto(texto):
    limpio = re.sub(r'[$\s.]', '', (texto or '').strip())
    if ',' in limpio:  # decimales: los pesos no tienen, se redondea
        limpio = limpio.replace(',', '.')
    try:
        monto = round(float(limpio))
    except ValueError:
        raise ValueError(f'monto «{texto}» no válido')
    if monto <= 0:
        raise ValueError('el monto debe ser mayor que cero')
    return monto


def normalizar(texto):
    return (texto or '').strip().lower()


def importar(archivo, comunidad, fuente, usuario):
    """Devuelve la Importacion creada o lanza ErrorImportacion con la lista de errores."""
    texto = leer_texto(archivo)
    try:
        dialecto = csv.Sniffer().sniff(texto[:2048], delimiters=',;\t')
    except csv.Error:
        dialecto = csv.excel
    lector = csv.DictReader(io.StringIO(texto), dialect=dialecto)
    if not lector.fieldnames:
        raise ErrorImportacion(['El archivo está vacío.'])
    lector.fieldnames = [ALIAS.get(normalizar(c), normalizar(c)) for c in lector.fieldnames]
    faltantes = [c for c in COLUMNAS_OBLIGATORIAS if c not in lector.fieldnames]
    if faltantes:
        raise ErrorImportacion([f'Faltan columnas: {", ".join(faltantes)}. Columnas esperadas: {", ".join(COLUMNAS)}.'])

    categorias = CategoriaFinanciera.objects.filter(activa=True)
    if not usuario.has_perm('finanzas.ver_remuneraciones'):
        categorias = categorias.exclude(restringida=True)
    por_nombre = {(normalizar(c.nombre), c.tipo): c for c in categorias}
    unidades = {}
    for u in Unidad.objects.filter(comunidad=comunidad):
        unidades.setdefault(normalizar(u.identificador), []).append(u)
        if u.torre:
            unidades.setdefault(normalizar(f'{u.torre}-{u.identificador}'), []).append(u)
    existentes = set(Movimiento.objects.filter(comunidad=comunidad).exclude(ref_externa='').values_list(
        'ref_externa', flat=True))

    nuevos, errores, vistos, duplicadas = [], [], set(), 0
    for numero, fila in enumerate(lector, start=2):  # la fila 1 es el encabezado
        if numero - 1 > MAX_FILAS:
            raise ErrorImportacion([f'El archivo tiene más de {MAX_FILAS} filas.'])
        if not any((v or '').strip() for v in fila.values() if isinstance(v, str)):
            continue
        try:
            tipo = normalizar(fila.get('tipo'))
            if tipo not in Tipo.values:
                raise ValueError(f'tipo «{fila.get("tipo")}» debe ser ingreso o egreso')
            categoria = por_nombre.get((normalizar(fila.get('categoria')), tipo))
            if categoria is None:
                raise ValueError(f'categoría «{fila.get("categoria")}» no existe para {tipo}s')
            descripcion = (fila.get('descripcion') or '').strip()
            if not descripcion:
                raise ValueError('falta la descripción')
            fecha = parsear_fecha(fila.get('fecha'))
            if fecha is None:
                raise ValueError('falta la fecha')
            monto = parsear_monto(fila.get('monto'))
            estado = normalizar(fila.get('estado')) or Movimiento.Estado.PENDIENTE
            if estado not in (Movimiento.Estado.PENDIENTE, Movimiento.Estado.PAGADO):
                raise ValueError(f'estado «{fila.get("estado")}» debe ser pendiente o pagado')
            vence = parsear_fecha(fila.get('vence'))
            fecha_pago = parsear_fecha(fila.get('fecha_pago'))
            if estado == Movimiento.Estado.PAGADO and fecha_pago is None:
                fecha_pago = fecha
            unidad = None
            if (fila.get('unidad') or '').strip():
                candidatas = unidades.get(normalizar(fila['unidad']), [])
                if len(candidatas) != 1:
                    raise ValueError(f'unidad «{fila["unidad"]}» ' + (
                        'no existe en la comunidad' if not candidatas else 'es ambigua: usa TORRE-UNIDAD'))
                unidad = candidatas[0]
        except ValueError as error:
            errores.append(f'Fila {numero}: {error}.')
            if len(errores) >= 30:
                errores.append('Hay más errores; corrige estos primero.')
                break
            continue
        identificador = (fila.get('id') or '').strip()
        if not identificador:
            contenido = '|'.join([fecha.isoformat(), tipo, categoria.nombre, descripcion, str(monto),
                                  unidad.identificador if unidad else '', (fila.get('documento') or '').strip()])
            identificador = hashlib.sha1(contenido.encode()).hexdigest()[:32]
        ref = f'{fuente}:{identificador}'[:64]
        if ref in existentes or ref in vistos:
            duplicadas += 1
            continue
        vistos.add(ref)
        nuevos.append(Movimiento(
            comunidad=comunidad, tipo=tipo, categoria=categoria, descripcion=descripcion[:200], monto=monto,
            fecha=fecha, vence=vence, estado=estado,
            fecha_pago=fecha_pago if estado == Movimiento.Estado.PAGADO else None, unidad=unidad,
            numero_documento=(fila.get('documento') or '').strip()[:40], origen=Movimiento.Origen.IMPORTADO,
            ref_externa=ref, creado_por=usuario,
        ))
    if errores:
        raise ErrorImportacion(errores)
    if not nuevos and not duplicadas:
        raise ErrorImportacion(['El archivo no tiene filas con datos.'])

    with transaction.atomic():
        importacion = Importacion.objects.create(
            comunidad=comunidad, fuente=fuente, nombre_archivo=archivo.name[:200], filas=len(nuevos) + duplicadas,
            importadas=len(nuevos), duplicadas=duplicadas, creado_por=usuario)
        for m in nuevos:
            m.importacion = importacion
        Movimiento.objects.bulk_create(nuevos)
    return importacion


def plantilla_csv():
    filas = [
        COLUMNAS,
        ['05-12-2026', 'ingreso', 'Gastos comunes', 'Gasto común diciembre', '85000', 'pendiente', '10-12-2026', '',
         '101', '', 'GC-2026-12-101'],
        ['03-12-2026', 'egreso', 'Servicios básicos', 'Cuenta de luz áreas comunes', '120450', 'pagado', '',
         '05-12-2026', '', 'F-55821', ''],
    ]
    salida = io.StringIO()
    escritor = csv.writer(salida, delimiter=';')
    escritor.writerows(filas)
    return salida.getvalue()

