"""
Report exports to Excel (.xlsx) and PDF, built with the standard library only
(no extra packages to install).

Both take a title, an optional summary line, the column headers and the rows
of plain text that the report window shows.
"""
import io
import re
import zipfile
from datetime import datetime
from xml.sax.saxutils import escape as _xml

# ----------------------------------------------------------------------------
# Excel
# ----------------------------------------------------------------------------
_NUMBER = re.compile(r"^-?\d+(\.\d+)?$")
_ILLEGAL_XML = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f]")


def _col(n: int) -> str:
    s = ""
    n += 1
    while n:
        n, r = divmod(n - 1, 26)
        s = chr(65 + r) + s
    return s


def _cell(ref: str, value, style: int = 0) -> str:
    text = _ILLEGAL_XML.sub("", str(value if value is not None else ""))
    if _NUMBER.match(text) and len(text) < 16:
        return f'<c r="{ref}" s="{style}"><v>{text}</v></c>'
    # Inline strings are never read as formulas
    return f'<c r="{ref}" s="{style}" t="inlineStr"><is><t xml:space="preserve">{_xml(text)}</t></is></c>'


def build_xlsx(title: str, headers: list, rows: list, summary: str = "") -> bytes:
    ncols = max([len(headers)] + [len(r) for r in rows] + [1])
    widths = [10] * ncols
    for r in [headers] + rows:
        for i, v in enumerate(r):
            widths[i] = min(60, max(widths[i], len(str(v)) + 2))
    sheet_rows = []
    r = 1
    sheet_rows.append(f'<row r="{r}">{_cell("A1", title, 1)}</row>'); r += 1
    stamp = f"Generated {datetime.now().strftime('%d %b %Y, %H:%M')}" + (f" · {summary}" if summary else "")
    sheet_rows.append(f'<row r="{r}">{_cell(f"A{r}", stamp, 2)}</row>'); r += 2
    header_row = r
    sheet_rows.append(f'<row r="{r}">' + "".join(_cell(f"{_col(i)}{r}", h, 3) for i, h in enumerate(headers)) + "</row>"); r += 1
    for row in rows:
        sheet_rows.append(f'<row r="{r}">' + "".join(_cell(f"{_col(i)}{r}", v, 4) for i, v in enumerate(row)) + "</row>")
        r += 1
    last = f"{_col(ncols - 1)}{max(header_row, r - 1)}"
    cols = "".join(f'<col min="{i + 1}" max="{i + 1}" width="{w}" customWidth="1"/>' for i, w in enumerate(widths))
    sheet = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
        f'<sheetViews><sheetView workbookViewId="0"><pane ySplit="{header_row}" topLeftCell="A{header_row + 1}" activePane="bottomLeft" state="frozen"/></sheetView></sheetViews>'
        f"<cols>{cols}</cols><sheetData>{''.join(sheet_rows)}</sheetData>"
        f'<autoFilter ref="A{header_row}:{last}"/>'
        "</worksheet>"
    )
    styles = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<styleSheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
        '<fonts count="4"><font><sz val="11"/><name val="Calibri"/></font>'
        '<font><b/><sz val="14"/><name val="Calibri"/></font>'
        '<font><i/><sz val="10"/><color rgb="FF666666"/><name val="Calibri"/></font>'
        '<font><b/><sz val="11"/><color rgb="FFFFFFFF"/><name val="Calibri"/></font></fonts>'
        '<fills count="3"><fill><patternFill patternType="none"/></fill><fill><patternFill patternType="gray125"/></fill>'
        '<fill><patternFill patternType="solid"><fgColor rgb="FF5B3FD9"/><bgColor indexed="64"/></patternFill></fill></fills>'
        '<borders count="2"><border/><border><bottom style="thin"><color rgb="FFDDDDDD"/></bottom></border></borders>'
        '<cellStyleXfs count="1"><xf numFmtId="0" fontId="0" fillId="0" borderId="0"/></cellStyleXfs>'
        '<cellXfs count="5"><xf numFmtId="0" fontId="0" fillId="0" borderId="0" xfId="0"/>'
        '<xf numFmtId="0" fontId="1" fillId="0" borderId="0" xfId="0" applyFont="1"/>'
        '<xf numFmtId="0" fontId="2" fillId="0" borderId="0" xfId="0" applyFont="1"/>'
        '<xf numFmtId="0" fontId="3" fillId="2" borderId="0" xfId="0" applyFont="1" applyFill="1"/>'
        '<xf numFmtId="0" fontId="0" fillId="0" borderId="1" xfId="0" applyBorder="1" applyAlignment="1"><alignment vertical="top" wrapText="1"/></xf></cellXfs>'
        "</styleSheet>"
    )
    sheet_name = _xml(re.sub(r"[\[\]:*?/\\]", " ", title)[:31] or "Report")
    files = {
        "[Content_Types].xml": (
            '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
            '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
            '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
            '<Default Extension="xml" ContentType="application/xml"/>'
            '<Override PartName="/xl/workbook.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/>'
            '<Override PartName="/xl/worksheets/sheet1.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/>'
            '<Override PartName="/xl/styles.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.styles+xml"/>'
            "</Types>"),
        "_rels/.rels": (
            '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
            '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
            '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="xl/workbook.xml"/>'
            "</Relationships>"),
        "xl/workbook.xml": (
            '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
            '<workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships">'
            f'<sheets><sheet name="{sheet_name}" sheetId="1" r:id="rId1"/></sheets>'
            f'<definedNames><definedName name="_xlnm._FilterDatabase" localSheetId="0" hidden="1">\'{sheet_name}\'!$A${header_row}:${_col(ncols - 1)}${max(header_row, r - 1)}</definedName></definedNames>'
            "</workbook>"),
        "xl/_rels/workbook.xml.rels": (
            '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
            '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
            '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet" Target="worksheets/sheet1.xml"/>'
            '<Relationship Id="rId2" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/styles" Target="styles.xml"/>'
            "</Relationships>"),
        "xl/worksheets/sheet1.xml": sheet,
        "xl/styles.xml": styles,
    }
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        for name, content in files.items():
            z.writestr(name, content)
    return buf.getvalue()


# ----------------------------------------------------------------------------
# PDF (A4 landscape, Helvetica)
# ----------------------------------------------------------------------------
_REPLACE = {"₦": "NGN ", "“": '"', "”": '"', "‘": "'", "’": "'", "–": "-", "—": "-", "…": "...",
            "•": "*", "·": "-", "→": "->", "✓": "v", "×": "x"}


def _latin(text) -> str:
    s = str(text if text is not None else "")
    for k, v in _REPLACE.items():
        s = s.replace(k, v)
    s = s.encode("latin-1", "replace").decode("latin-1")
    return re.sub(r"\s+", " ", s).strip()


def _w(text: str, size: float, bold: bool = False) -> float:
    """Approximate Helvetica width in points."""
    total = 0.0
    for ch in text:
        if ch in "iljI.,;:'|!`()[] ":
            total += 0.28
        elif ch in "mwMW@%":
            total += 0.86
        elif ch.isupper() or ch in "&#":
            total += 0.68
        elif ch.isdigit():
            total += 0.556
        else:
            total += 0.53
    return total * size * (1.06 if bold else 1.0)


def _wrap(text: str, width: float, size: float, bold=False, max_lines=4) -> list:
    words, lines, line = text.split(" "), [], ""
    for word in words:
        trial = (line + " " + word).strip()
        if _w(trial, size, bold) <= width:
            line = trial
            continue
        if line:
            lines.append(line)
        while _w(word, size, bold) > width and len(word) > 1:   # break very long words
            cut = len(word)
            while cut > 1 and _w(word[:cut], size, bold) > width:
                cut -= 1
            lines.append(word[:cut]); word = word[cut:]
        line = word
    if line:
        lines.append(line)
    if len(lines) > max_lines:
        lines = lines[:max_lines]
        lines[-1] = lines[-1][: max(1, len(lines[-1]) - 3)] + "..."
    return lines or [""]


def _esc(s: str) -> str:
    return s.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")


def build_pdf(title: str, headers: list, rows: list, summary: str = "") -> bytes:
    W, H, M = 842, 595, 36
    size, line_h, pad = 8, 10, 4
    headers = [_latin(h) for h in headers]
    rows = [[_latin(c) for c in r] + [""] * (len(headers) - len(r)) for r in rows]
    ncols = max(1, len(headers))
    usable = W - 2 * M
    # Column widths: proportional to content, within limits
    want = []
    for i in range(ncols):
        longest = max([_w(headers[i], size, True)] + [_w(r[i], size) for r in rows[:500]] + [20])
        want.append(min(longest + 2 * pad, 260))
    scale = usable / sum(want)
    widths = [w * scale for w in want]

    def layout(row, bold=False):
        cells = [_wrap(row[i], widths[i] - 2 * pad, size, bold) for i in range(ncols)]
        return cells, max(len(c) for c in cells) * line_h + 2 * pad

    head_cells, head_h = layout(headers, True)
    pages, current, y_top = [], [], H - M - 44
    y = y_top - head_h
    for row in rows:
        cells, h = layout(row)
        if y - h < M + 20 and current:
            pages.append(current); current = []; y = y_top - head_h
        current.append((cells, h)); y -= h
    pages.append(current)

    generated = datetime.now().strftime("%d %b %Y, %H:%M")
    streams = []
    for pno, page_rows in enumerate(pages, 1):
        out = []
        out.append(f"BT /F2 15 Tf {M} {H - M - 14} Td ({_esc(_latin(title))}) Tj ET")
        sub = f"Generated {generated}" + (f" - {_latin(summary)}" if summary else "") + f" - {len(rows)} row(s)"
        out.append(f"0.4 0.4 0.4 rg BT /F1 9 Tf {M} {H - M - 30} Td ({_esc(sub)}) Tj ET 0 0 0 rg")
        y = y_top
        # header
        out.append(f"0.357 0.247 0.851 rg {M} {y - head_h:.1f} {usable} {head_h:.1f} re f")
        x = M
        for i, lines in enumerate(head_cells):
            for li, text in enumerate(lines):
                out.append(f"1 1 1 rg BT /F2 {size} Tf {x + pad:.1f} {y - pad - (li + 1) * line_h + 2:.1f} Td ({_esc(text)}) Tj ET")
            x += widths[i]
        y -= head_h
        for ri, (cells, h) in enumerate(page_rows):
            if ri % 2:
                out.append(f"0.96 0.96 0.98 rg {M} {y - h:.1f} {usable} {h:.1f} re f")
            x = M
            for i, lines in enumerate(cells):
                for li, text in enumerate(lines):
                    out.append(f"0.1 0.1 0.12 rg BT /F1 {size} Tf {x + pad:.1f} {y - pad - (li + 1) * line_h + 2:.1f} Td ({_esc(text)}) Tj ET")
                x += widths[i]
            out.append(f"0.85 0.85 0.88 RG 0.5 w {M} {y - h:.1f} m {M + usable} {y - h:.1f} l S")
            y -= h
        if not page_rows and pno == 1:
            out.append(f"0.4 0.4 0.4 rg BT /F1 10 Tf {M} {y - 20:.1f} Td (No data) Tj ET")
        footer = f"Page {pno} of {len(pages)}"
        out.append(f"0.5 0.5 0.5 rg BT /F1 8 Tf {W - M - _w(footer, 8):.1f} {M - 14} Td ({footer}) Tj ET")
        out.append(f"0.5 0.5 0.5 rg BT /F1 8 Tf {M} {M - 14} Td (Xtopus) Tj ET")
        streams.append("\n".join(out).encode("latin-1"))

    # Assemble the file
    objects = []
    def add(obj: bytes) -> int:
        objects.append(obj); return len(objects)
    font1 = add(b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica /Encoding /WinAnsiEncoding >>")
    font2 = add(b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica-Bold /Encoding /WinAnsiEncoding >>")
    pages_id = len(objects) + 1 + 2 * len(streams)   # placeholder position, set below
    kids = []
    for st in streams:
        content = add(b"<< /Length %d >>\nstream\n" % len(st) + st + b"\nendstream")
        kids.append(add(b"PAGE"))  # filled in once the Pages id is known
        objects[kids[-1] - 1] = (content,)
    pages_id = add(b"PAGES")
    for k in kids:
        content = objects[k - 1][0]
        objects[k - 1] = (f"<< /Type /Page /Parent {pages_id} 0 R /MediaBox [0 0 {W} {H}] "
                          f"/Resources << /Font << /F1 {font1} 0 R /F2 {font2} 0 R >> >> /Contents {content} 0 R >>").encode()
    objects[pages_id - 1] = f"<< /Type /Pages /Kids [{' '.join(f'{k} 0 R' for k in kids)}] /Count {len(kids)} >>".encode()
    info = add(f"<< /Title ({_esc(_latin(title))}) /Producer (Xtopus) /CreationDate (D:{datetime.now().strftime('%Y%m%d%H%M%S')}) >>".encode("latin-1"))
    catalog = add(f"<< /Type /Catalog /Pages {pages_id} 0 R >>".encode())

    buf = io.BytesIO()
    buf.write(b"%PDF-1.4\n%\xe2\xe3\xcf\xd3\n")
    offsets = []
    for i, obj in enumerate(objects, 1):
        offsets.append(buf.tell())
        buf.write(f"{i} 0 obj\n".encode() + obj + b"\nendobj\n")
    xref = buf.tell()
    buf.write(f"xref\n0 {len(objects) + 1}\n0000000000 65535 f \n".encode())
    for off in offsets:
        buf.write(f"{off:010d} 00000 n \n".encode())
    buf.write(f"trailer\n<< /Size {len(objects) + 1} /Root {catalog} 0 R /Info {info} 0 R >>\nstartxref\n{xref}\n%%EOF\n".encode())
    return buf.getvalue()
