"""Pure-Python CSV (UTF-8 BOM) and OpenXML (.xlsx) multi-sheet workbook exporters."""

from __future__ import annotations

from collections.abc import Iterator
import csv
from dataclasses import dataclass, field
import io
import math
import re
from typing import Any
from xml.sax.saxutils import escape
import zipfile

_ILLEGAL_XML_CHARS_RE = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f]")
_INVALID_SHEET_CHARS_RE = re.compile(r"[:\\/?*\[\]]")
_FORMULA_PREFIXES = ("=", "+", "-", "@")


@dataclass
class WorksheetSpec:
    title: str
    headers: list[str]
    rows: list[list[Any]] = field(default_factory=list)
    banner_title: str | None = None
    banner_subtitle: str | None = None


def sanitize_cell_text(value: str) -> str:
    """Clean illegal XML control chars and guard against spreadsheet formula injection."""
    cleaned = _ILLEGAL_XML_CHARS_RE.sub("", value)
    stripped = cleaned.lstrip()
    if stripped.startswith(_FORMULA_PREFIXES):
        # Allow genuine numeric strings if any slip through as str, otherwise escape formula prefix
        try:
            float(stripped)
        except ValueError:
            return f"'{cleaned}"
    return cleaned


def build_csv_bytes(headers: list[str], rows: list[list[Any]]) -> bytes:
    """Generate UTF-8 with BOM CSV bytes so Excel renders Thai text cleanly."""
    out = io.BytesIO()
    text = io.TextIOWrapper(out, encoding="utf-8-sig", newline="")
    writer = csv.writer(text, lineterminator="\r\n")
    writer.writerow([sanitize_cell_text(str(h)) for h in headers])
    for row in rows:
        formatted_row: list[Any] = []
        for cell in row:
            if cell is None:
                formatted_row.append("")
            elif isinstance(cell, bool):
                formatted_row.append("TRUE" if cell else "FALSE")
            elif isinstance(cell, (int, float)):
                if isinstance(cell, float) and (math.isnan(cell) or math.isinf(cell)):
                    formatted_row.append("")
                else:
                    formatted_row.append(cell)
            else:
                formatted_row.append(sanitize_cell_text(str(cell)))
        writer.writerow(formatted_row)
    text.flush()
    return out.getvalue()


def _col_letter(col_idx_1based: int) -> str:
    result = []
    n = col_idx_1based
    while n > 0:
        n, rem = divmod(n - 1, 26)
        result.append(chr(65 + rem))
    return "".join(reversed(result))


def _sanitize_sheet_title(title: str, used: set[str]) -> str:
    clean = _INVALID_SHEET_CHARS_RE.sub("-", title).strip() or "Sheet"
    base = clean[:28]
    candidate = base
    counter = 2
    while candidate.lower() in used:
        candidate = f"{base[:25]}_{counter}"
        counter += 1
    used.add(candidate.lower())
    return candidate


def _styles_xml() -> str:
    return """<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<styleSheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">
  <numFmts count="2">
    <numFmt numFmtId="164" formatCode="#,##0.00"/>
    <numFmt numFmtId="165" formatCode="#,##0"/>
  </numFmts>
  <fonts count="4">
    <font><sz val="11"/><color rgb="FF102019"/><name val="Tahoma"/></font>
    <font><b/><sz val="11"/><color rgb="FFFFFFFF"/><name val="Tahoma"/></font>
    <font><b/><sz val="13"/><color rgb="FF083D2A"/><name val="Tahoma"/></font>
    <font><sz val="10"/><color rgb="FF405149"/><name val="Tahoma"/></font>
  </fonts>
  <fills count="4">
    <fill><patternFill patternType="none"/></fill>
    <fill><patternFill patternType="gray125"/></fill>
    <fill><patternFill patternType="solid"><fgColor rgb="FF0B5137"/><bgColor indexed="64"/></patternFill></fill>
    <fill><patternFill patternType="solid"><fgColor rgb="FFF1FAF5"/><bgColor indexed="64"/></patternFill></fill>
  </fills>
  <borders count="2">
    <border><left/><right/><top/><bottom/><diagonal/></border>
    <border>
      <left style="thin"><color rgb="FFD7E1DC"/></left>
      <right style="thin"><color rgb="FFD7E1DC"/></right>
      <top style="thin"><color rgb="FFD7E1DC"/></top>
      <bottom style="thin"><color rgb="FFD7E1DC"/></bottom>
      <diagonal/>
    </border>
  </borders>
  <cellStyleXfs count="1">
    <xf numFmtId="0" fontId="0" fillId="0" borderId="0"/>
  </cellStyleXfs>
  <cellXfs count="7">
    <xf numFmtId="0" fontId="0" fillId="0" borderId="0" xfId="0"/>
    <xf numFmtId="0" fontId="1" fillId="2" borderId="1" xfId="0" applyFont="1" applyFill="1" applyBorder="1" applyAlignment="1">
      <alignment vertical="center" wrapText="1"/>
    </xf>
    <xf numFmtId="0" fontId="2" fillId="3" borderId="0" xfId="0" applyFont="1" applyFill="1"/>
    <xf numFmtId="0" fontId="3" fillId="3" borderId="0" xfId="0" applyFont="1" applyFill="1"/>
    <xf numFmtId="0" fontId="0" fillId="0" borderId="1" xfId="0" applyBorder="1"/>
    <xf numFmtId="164" fontId="0" fillId="0" borderId="1" xfId="0" applyNumberFormat="1" applyBorder="1"/>
    <xf numFmtId="165" fontId="0" fillId="0" borderId="1" xfId="0" applyNumberFormat="1" applyBorder="1"/>
  </cellXfs>
</styleSheet>"""


def _render_cell_xml(cell_ref: str, value: Any, style_id: int | None = None) -> str:
    if value is None or value == "":
        s_attr = f' s="{style_id}"' if style_id is not None else ""
        return f'<c r="{cell_ref}"{s_attr}/>'
    if isinstance(value, bool):
        s_attr = f' s="{style_id if style_id is not None else 4}"'
        text = "TRUE" if value else "FALSE"
        return f'<c r="{cell_ref}" t="inlineStr"{s_attr}><is><t>{text}</t></is></c>'
    if isinstance(value, int):
        s_attr = f' s="{style_id if style_id is not None else 6}"'
        return f'<c r="{cell_ref}"{s_attr}><v>{value}</v></c>'
    if isinstance(value, float):
        if math.isnan(value) or math.isinf(value):
            s_attr = f' s="{style_id if style_id is not None else 4}"'
            return f'<c r="{cell_ref}"{s_attr}/>'
        s_attr = f' s="{style_id if style_id is not None else 5}"'
        return f'<c r="{cell_ref}"{s_attr}><v>{value}</v></c>'
    safe_str = escape(sanitize_cell_text(str(value)))
    s_attr = f' s="{style_id if style_id is not None else 4}"'
    preserve = ' xml:space="preserve"' if safe_str != safe_str.strip() or "\n" in safe_str else ""
    return f'<c r="{cell_ref}" t="inlineStr"{s_attr}><is><t{preserve}>{safe_str}</t></is></c>'


def _worksheet_xml(spec: WorksheetSpec) -> Iterator[str]:
    """The sheet in pieces, so that a long table never has to be held as one text."""
    col_count = max(len(spec.headers), max((len(r) for r in spec.rows), default=0), 1)
    widths = [14.0] * col_count
    for idx, h in enumerate(spec.headers):
        widths[idx] = max(widths[idx], min(48.0, len(str(h)) * 1.35 + 5.0))
    for row in spec.rows[:300]:
        for idx, cell in enumerate(row[:col_count]):
            if cell is not None:
                widths[idx] = max(widths[idx], min(48.0, len(str(cell)) * 1.15 + 4.0))

    cols_xml = "".join(
        f'<col min="{i + 1}" max="{i + 1}" width="{widths[i]:.1f}" customWidth="1"/>'
        for i in range(col_count)
    )

    yield (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
        f"<cols>{cols_xml}</cols><sheetData>"
    )
    current_row = 1

    if spec.banner_title:
        ref = f"A{current_row}"
        yield f'<row r="{current_row}" ht="24" customHeight="1">{_render_cell_xml(ref, spec.banner_title, style_id=2)}</row>'
        current_row += 1
    if spec.banner_subtitle:
        ref = f"A{current_row}"
        yield f'<row r="{current_row}" ht="19" customHeight="1">{_render_cell_xml(ref, spec.banner_subtitle, style_id=3)}</row>'
        current_row += 1
    if spec.banner_title or spec.banner_subtitle:
        current_row += 1  # Spacer row before table header

    if spec.headers:
        header_cells = "".join(
            _render_cell_xml(f"{_col_letter(c_idx + 1)}{current_row}", h, style_id=1)
            for c_idx, h in enumerate(spec.headers)
        )
        yield f'<row r="{current_row}" ht="24" customHeight="1">{header_cells}</row>'
        current_row += 1

    letters = [_col_letter(c_idx + 1) for c_idx in range(col_count)]
    for row in spec.rows:
        cells_xml = "".join(
            _render_cell_xml(f"{letter}{current_row}", row[c_idx] if c_idx < len(row) else None)
            for c_idx, letter in enumerate(letters)
        )
        yield f'<row r="{current_row}">{cells_xml}</row>'
        current_row += 1

    yield "</sheetData></worksheet>"


def build_xlsx_bytes(sheets: list[WorksheetSpec]) -> bytes:
    """Build a valid OpenXML .xlsx workbook with styled multi-sheet tables."""
    if not sheets:
        sheets = [WorksheetSpec(title="Data", headers=["ไม่มีข้อมูล"], rows=[])]

    used_titles: set[str] = set()
    clean_titles = [_sanitize_sheet_title(s.title, used_titles) for s in sheets]

    content_types_sheets = "".join(
        f'<Override PartName="/xl/worksheets/sheet{i + 1}.xml" '
        f'ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/>'
        for i in range(len(sheets))
    )
    content_types_xml = f"""<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">
  <Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>
  <Default Extension="xml" ContentType="application/xml"/>
  <Override PartName="/xl/workbook.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/>
  <Override PartName="/xl/styles.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.styles+xml"/>
  {content_types_sheets}
</Types>"""

    root_rels_xml = """<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">
  <Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="xl/workbook.xml"/>
</Relationships>"""

    workbook_sheets = "".join(
        f'<sheet name="{escape(clean_titles[i])}" sheetId="{i + 1}" r:id="rId{i + 1}"/>'
        for i in range(len(sheets))
    )
    workbook_xml = f"""<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"
          xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships">
  <sheets>{workbook_sheets}</sheets>
</workbook>"""

    wb_rels_sheets = "".join(
        f'<Relationship Id="rId{i + 1}" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet" Target="worksheets/sheet{i + 1}.xml"/>'
        for i in range(len(sheets))
    )
    styles_rel_id = len(sheets) + 1
    wb_rels_xml = f"""<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">
  {wb_rels_sheets}
  <Relationship Id="rId{styles_rel_id}" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/styles" Target="styles.xml"/>
</Relationships>"""

    out = io.BytesIO()
    with zipfile.ZipFile(out, mode="w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("[Content_Types].xml", content_types_xml)
        zf.writestr("_rels/.rels", root_rels_xml)
        zf.writestr("xl/workbook.xml", workbook_xml)
        zf.writestr("xl/_rels/workbook.xml.rels", wb_rels_xml)
        zf.writestr("xl/styles.xml", _styles_xml())
        for i, spec in enumerate(sheets):
            with zf.open(f"xl/worksheets/sheet{i + 1}.xml", mode="w") as sheet:
                for part in _worksheet_xml(spec):
                    sheet.write(part.encode("utf-8"))
    return out.getvalue()
