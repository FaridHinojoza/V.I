"""Generador nativo de archivos Excel (.xlsx / OOXML) sin dependencias externas.

Construye un libro `.xlsx` con formato editorial simple (título, resumen de exportación,
encabezados oscuros en negrita, filas alternadas, bordes suaves y anchos de columna
predefinidos) usando únicamente la biblioteca estándar de Python 3.11 (`zipfile`).
"""

from __future__ import annotations

import io
from typing import Any
from xml.sax.saxutils import escape
import zipfile

_COLUMNAS_TABLA = (
    ("N.°", 8),
    ("Fecha", 16),
    ("Hora", 14),
    ("Motivo de Alerta", 30),
    ("Duración en zona (segundos)", 28),
    ("Archivo de Evidencia", 36),
)

_CONTENT_TYPES_XML = """<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">
  <Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>
  <Default Extension="xml" ContentType="application/xml"/>
  <Override PartName="/xl/workbook.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/>
  <Override PartName="/xl/worksheets/sheet1.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/>
  <Override PartName="/xl/styles.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.styles+xml"/>
</Types>"""

_RELS_XML = """<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">
  <Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="xl/workbook.xml"/>
</Relationships>"""

_WORKBOOK_XML = """<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"
          xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships">
  <sheets>
    <sheet name="Historial de Alertas" sheetId="1" r:id="rId1"/>
  </sheets>
</workbook>"""

_WORKBOOK_RELS_XML = """<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">
  <Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet" Target="worksheets/sheet1.xml"/>
  <Relationship Id="rId2" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/styles" Target="styles.xml"/>
</Relationships>"""

_STYLES_XML = """<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<styleSheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">
  <fonts count="4">
    <font><sz val="11"/><color rgb="FF26251E"/><name val="Calibri"/></font>
    <font><b/><sz val="14"/><color rgb="FF26251E"/><name val="Calibri"/></font>
    <font><b/><sz val="10"/><color rgb="FF5A5852"/><name val="Calibri"/></font>
    <font><b/><sz val="11"/><color rgb="FFFFFFFF"/><name val="Calibri"/></font>
  </fonts>
  <fills count="5">
    <fill><patternFill patternType="none"/></fill>
    <fill><patternFill patternType="gray125"/></fill>
    <fill><patternFill patternType="solid"><fgColor rgb="FFF7F7F4"/><bgColor indexed="64"/></patternFill></fill>
    <fill><patternFill patternType="solid"><fgColor rgb="FF26251E"/><bgColor indexed="64"/></patternFill></fill>
    <fill><patternFill patternType="solid"><fgColor rgb="FFFAFAF7"/><bgColor indexed="64"/></patternFill></fill>
  </fills>
  <borders count="3">
    <border><left/><right/><top/><bottom/><diagonal/></border>
    <border>
      <left style="thin"><color rgb="FFE6E5E0"/></left>
      <right style="thin"><color rgb="FFE6E5E0"/></right>
      <top style="thin"><color rgb="FFE6E5E0"/></top>
      <bottom style="thin"><color rgb="FFE6E5E0"/></bottom>
      <diagonal/>
    </border>
    <border>
      <left style="thin"><color rgb="FF26251E"/></left>
      <right style="thin"><color rgb="FF26251E"/></right>
      <top style="thin"><color rgb="FF26251E"/></top>
      <bottom style="thin"><color rgb="FF26251E"/></bottom>
      <diagonal/>
    </border>
  </borders>
  <cellStyleXfs count="1">
    <xf numFmtId="0" fontId="0" fillId="0" borderId="0"/>
  </cellStyleXfs>
  <cellXfs count="9">
    <xf numFmtId="0" fontId="0" fillId="0" borderId="0" xfId="0"/>
    <xf numFmtId="0" fontId="1" fillId="0" borderId="0" xfId="0" applyFont="1" applyAlignment="1"><alignment vertical="center"/></xf>
    <xf numFmtId="0" fontId="2" fillId="2" borderId="1" xfId="0" applyFont="1" applyFill="1" applyBorder="1" applyAlignment="1"><alignment vertical="center"/></xf>
    <xf numFmtId="0" fontId="0" fillId="0" borderId="1" xfId="0" applyFont="1" applyBorder="1" applyAlignment="1"><alignment vertical="center"/></xf>
    <xf numFmtId="0" fontId="3" fillId="3" borderId="2" xfId="0" applyFont="1" applyFill="1" applyBorder="1" applyAlignment="1"><alignment horizontal="center" vertical="center" wrapText="1"/></xf>
    <xf numFmtId="0" fontId="0" fillId="0" borderId="1" xfId="0" applyFont="1" applyBorder="1" applyAlignment="1"><alignment horizontal="left" vertical="center"/></xf>
    <xf numFmtId="0" fontId="0" fillId="0" borderId="1" xfId="0" applyFont="1" applyBorder="1" applyAlignment="1"><alignment horizontal="center" vertical="center"/></xf>
    <xf numFmtId="0" fontId="0" fillId="4" borderId="1" xfId="0" applyFont="1" applyFill="1" applyBorder="1" applyAlignment="1"><alignment horizontal="left" vertical="center"/></xf>
    <xf numFmtId="0" fontId="0" fillId="4" borderId="1" xfId="0" applyFont="1" applyFill="1" applyBorder="1" applyAlignment="1"><alignment horizontal="center" vertical="center"/></xf>
  </cellXfs>
</styleSheet>"""


def _celda_texto(ref: str, texto: Any, estilo: int) -> str:
    """Construye una celda inlineStr XML escapada con el índice de estilo indicado."""
    valor = escape(str(texto if texto is not None else ""))
    return f'<c r="{ref}" t="inlineStr" s="{estilo}"><is><t>{valor}</t></is></c>'


def _celda_numero(ref: str, numero: int | float, estilo: int) -> str:
    """Construye una celda numérica XML con el índice de estilo indicado."""
    return f'<c r="{ref}" s="{estilo}"><v>{numero}</v></c>'


def _construir_hoja_xml(paquete: dict[str, Any]) -> str:
    """Construye el XML de la hoja `Historial de Alertas` con formato predefinido."""
    usuario = paquete.get("usuario", "")
    fecha_exp = paquete.get("fecha_exportacion", "")
    filtro = paquete.get("filtro_motivo", "Todos los eventos")
    alertas = paquete.get("alertas", [])

    cols_xml = "".join(
        f'<col min="{idx}" max="{idx}" width="{ancho}" customWidth="1"/>'
        for idx, (_, ancho) in enumerate(_COLUMNAS_TABLA, start=1)
    )

    filas: list[str] = [
        f'<row r="1" ht="26" customHeight="1">'
        f'{_celda_texto("A1", "V.I - Reporte de Alertas de Merodeo", 1)}'
        f"</row>",
        f'<row r="2" ht="20" customHeight="1">'
        f'{_celda_texto("A2", "Usuario", 2)}{_celda_texto("B2", usuario, 3)}'
        f'{_celda_texto("C2", "Exportado", 2)}{_celda_texto("D2", fecha_exp, 3)}'
        f'{_celda_texto("E2", "Total de alertas", 2)}{_celda_numero("F2", len(alertas), 3)}'
        f"</row>",
        f'<row r="3" ht="20" customHeight="1">'
        f'{_celda_texto("A3", "Filtro", 2)}{_celda_texto("B3", filtro, 3)}'
        f"</row>",
        '<row r="4" ht="10" customHeight="1"/>',
    ]

    letras = ("A", "B", "C", "D", "E", "F")
    encabezados = "".join(
        _celda_texto(f"{letras[i]}5", titulo, 4)
        for i, (titulo, _) in enumerate(_COLUMNAS_TABLA)
    )
    filas.append(f'<row r="5" ht="24" customHeight="1">{encabezados}</row>')

    merges = ['<mergeCell ref="A1:F1"/>', '<mergeCell ref="B3:F3"/>']

    if not alertas:
        filas.append(
            f'<row r="6" ht="22" customHeight="1">'
            f'{_celda_texto("A6", "Sin alertas registradas para el criterio seleccionado.", 6)}'
            f"</row>"
        )
        merges.append('<mergeCell ref="A6:F6"/>')
    else:
        for idx, alerta in enumerate(alertas, start=1):
            fila_num = 5 + idx
            impar = (idx % 2) == 1
            st_izq = 5 if impar else 7
            st_cen = 6 if impar else 8
            duracion_raw = alerta.get("duracion_en_zona_segundos", 0.0)
            try:
                duracion_txt = f"{float(duracion_raw):.2f} s"
            except (TypeError, ValueError):
                duracion_txt = "0.00 s"

            celdas = "".join(
                (
                    _celda_numero(f"A{fila_num}", idx, st_cen),
                    _celda_texto(f"B{fila_num}", alerta.get("fecha", ""), st_cen),
                    _celda_texto(f"C{fila_num}", alerta.get("hora", ""), st_cen),
                    _celda_texto(f"D{fila_num}", alerta.get("motivo_alerta", ""), st_izq),
                    _celda_texto(f"E{fila_num}", duracion_txt, st_cen),
                    _celda_texto(f"F{fila_num}", alerta.get("nombre_archivo", ""), st_izq),
                )
            )
            filas.append(f'<row r="{fila_num}" ht="21" customHeight="1">{celdas}</row>')

    merges_xml = f'<mergeCells count="{len(merges)}">{"".join(merges)}</mergeCells>'
    return (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
        f"<cols>{cols_xml}</cols>"
        f"<sheetData>{''.join(filas)}</sheetData>"
        f"{merges_xml}"
        "</worksheet>"
    )


def generar_excel_alertas(paquete: dict[str, Any]) -> bytes:
    """Genera los bytes de un archivo `.xlsx` con el historial de alertas formateado.

    Args:
        paquete: Diccionario estructurado retornado por `ExportadorReportes.construir_paquete_datos`.

    Returns:
        Contenido binario válido de un libro Excel `.xlsx`.
    """
    hoja_xml = _construir_hoja_xml(paquete)
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, mode="w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("[Content_Types].xml", _CONTENT_TYPES_XML)
        zf.writestr("_rels/.rels", _RELS_XML)
        zf.writestr("xl/workbook.xml", _WORKBOOK_XML)
        zf.writestr("xl/_rels/workbook.xml.rels", _WORKBOOK_RELS_XML)
        zf.writestr("xl/styles.xml", _STYLES_XML)
        zf.writestr("xl/worksheets/sheet1.xml", hoja_xml)
    return buf.getvalue()
