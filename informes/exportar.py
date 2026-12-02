"""Exportación de informes a CSV y Excel (.xlsx) sin dependencias externas.

El .xlsx se arma con la estructura mínima de Office Open XML: una hoja con encabezado en
negrita, montos y números como valores numéricos y fechas como texto dd-mm-aaaa.
Los textos que empiezan con = + - @ se anteponen con un apóstrofo para que la planilla
no los interprete como fórmulas (inyección CSV).
"""
import csv
import io
import zipfile
from datetime import date
from xml.sax.saxutils import escape

PELIGROSOS = ('=', '+', '-', '@', '\t', '\r')


def texto_seguro(valor):
    texto = str(valor)
    return "'" + texto if texto.startswith(PELIGROSOS) else texto


def celda(valor):
    """Valor listo para exportar: números tal cual, fechas dd-mm-aaaa, textos protegidos."""
    if valor is None:
        return ''
    if isinstance(valor, bool):
        return 'Sí' if valor else 'No'
    if isinstance(valor, (int, float)):
        return valor
    if isinstance(valor, date):
        return valor.strftime('%d-%m-%Y')
    return texto_seguro(valor)


def a_csv(columnas, filas, encabezado=()):
    salida = io.StringIO()
    escritor = csv.writer(salida, delimiter=';')
    for linea in encabezado:
        escritor.writerow([texto_seguro(linea)])
    if encabezado:
        escritor.writerow([])
    escritor.writerow([titulo for titulo, _ in columnas])
    for fila in filas:
        escritor.writerow([celda(v) for v in fila])
    return '﻿' + salida.getvalue()  # BOM: Excel reconoce los acentos


def letra(indice):
    nombre = ''
    indice += 1
    while indice:
        indice, resto = divmod(indice - 1, 26)
        nombre = chr(65 + resto) + nombre
    return nombre


def _fila_xml(numero, valores, estilo_texto=0):
    celdas = []
    for i, valor in enumerate(valores):
        ref = f'{letra(i)}{numero}'
        valor = celda(valor)
        if valor == '':
            continue
        if isinstance(valor, (int, float)):
            estilo = 2 if isinstance(valor, int) else 3
            celdas.append(f'<c r="{ref}" s="{estilo}"><v>{valor}</v></c>')
        else:
            celdas.append(f'<c r="{ref}" t="inlineStr" s="{estilo_texto}"><is><t xml:space="preserve">'
                          f'{escape(str(valor))}</t></is></c>')
    return f'<row r="{numero}">{"".join(celdas)}</row>'


def a_xlsx(columnas, filas, titulo='Informe', encabezado=()):
    numero, filas_xml = 1, []
    for linea in encabezado:
        filas_xml.append(_fila_xml(numero, [linea], estilo_texto=1 if numero == 1 else 0))
        numero += 1
    if encabezado:
        numero += 1
    fila_titulos = numero
    filas_xml.append(_fila_xml(numero, [t for t, _ in columnas], estilo_texto=1))
    for fila in filas:
        numero += 1
        filas_xml.append(_fila_xml(numero, fila))
    anchos = ''.join(f'<col min="{i + 1}" max="{i + 1}" width="{18 if tipo != "texto" else 30}" customWidth="1"/>'
                     for i, (_, tipo) in enumerate(columnas))
    ultima = f'{letra(max(len(columnas) - 1, 0))}{numero}'
    hoja = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
        f'<sheetViews><sheetView workbookViewId="0"><pane ySplit="{fila_titulos}" topLeftCell="A{fila_titulos + 1}" '
        'activePane="bottomLeft" state="frozen"/></sheetView></sheetViews>'
        f'<cols>{anchos}</cols><sheetData>{"".join(filas_xml)}</sheetData>'
        f'<autoFilter ref="A{fila_titulos}:{ultima}"/></worksheet>'
    )
    nombre_hoja = escape(''.join(c for c in titulo if c not in "[]:*?/\\'")[:31] or 'Informe', {'"': '&quot;'})
    archivos = {
        '[Content_Types].xml': (
            '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
            '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
            '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
            '<Default Extension="xml" ContentType="application/xml"/>'
            '<Override PartName="/xl/workbook.xml" '
            'ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/>'
            '<Override PartName="/xl/worksheets/sheet1.xml" '
            'ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/>'
            '<Override PartName="/xl/styles.xml" '
            'ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.styles+xml"/>'
            '</Types>'),
        '_rels/.rels': (
            '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
            '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
            '<Relationship Id="rId1" '
            'Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" '
            'Target="xl/workbook.xml"/></Relationships>'),
        'xl/workbook.xml': (
            '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
            '<workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" '
            'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships">'
            f'<sheets><sheet name="{nombre_hoja}" sheetId="1" r:id="rId1"/></sheets>'
            f'<definedNames><definedName name="_xlnm._FilterDatabase" localSheetId="0" hidden="1">'
            f"'{nombre_hoja}'!$A${fila_titulos}:${letra(max(len(columnas) - 1, 0))}${numero}</definedName>"
            '</definedNames></workbook>'),
        'xl/_rels/workbook.xml.rels': (
            '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
            '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
            '<Relationship Id="rId1" '
            'Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet" '
            'Target="worksheets/sheet1.xml"/>'
            '<Relationship Id="rId2" '
            'Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/styles" '
            'Target="styles.xml"/></Relationships>'),
        'xl/styles.xml': (
            '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
            '<styleSheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
            '<numFmts count="1"><numFmt numFmtId="164" formatCode="#,##0.0"/></numFmts>'
            '<fonts count="2"><font><sz val="11"/><name val="Calibri"/></font>'
            '<font><b/><sz val="11"/><name val="Calibri"/></font></fonts>'
            '<fills count="2"><fill><patternFill patternType="none"/></fill>'
            '<fill><patternFill patternType="gray125"/></fill></fills>'
            '<borders count="1"><border/></borders>'
            '<cellStyleXfs count="1"><xf/></cellStyleXfs>'
            '<cellXfs count="4"><xf/><xf fontId="1" applyFont="1"/>'
            '<xf numFmtId="3" applyNumberFormat="1"/><xf numFmtId="164" applyNumberFormat="1"/></cellXfs>'
            '</styleSheet>'),
        'xl/worksheets/sheet1.xml': hoja,
    }
    salida = io.BytesIO()
    with zipfile.ZipFile(salida, 'w', zipfile.ZIP_DEFLATED) as z:
        for nombre, contenido in archivos.items():
            z.writestr(nombre, contenido)
    return salida.getvalue()
