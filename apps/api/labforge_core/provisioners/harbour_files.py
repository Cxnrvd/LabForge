"""The work files of Larkmoor Port Authority, a made-up port, for the ToddyCat lab.

``payload()`` is one zip with Word, Excel, PDF and text files. Dates are marks such as ``@D3@``, which
Bob's computer replaces, so that the files are always a few days old (see ``harbour-pc``):

- ``D3`` the working day 3 days ago, as 28 December 2026, and ``I3`` the same as 2026-12-28
- ``F24`` the day 24 days from now
- ``M1`` the name of last month, ``Y0`` the budget year, ``Y1`` the one before, ``Z540`` the year 540 days ago

``~`` after a mark is room for a longer text: in a PDF the length must not change.
"""

from __future__ import annotations

import base64
import io
import zipfile
from functools import lru_cache
from xml.sax.saxutils import escape

ORG = "Larkmoor Port Authority"
_NS = "http://schemas.openxmlformats.org/"
_HEAD = '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'
_WHEN = (2026, 1, 1, 9, 0, 0)  # fixed, so that the same lab always gives the same script

Row = list[str | int]


def _zip(files: dict[str, str | bytes]) -> bytes:
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w") as z:
        for name, data in files.items():
            info = zipfile.ZipInfo(name, _WHEN)
            info.create_system = 0
            info.compress_type = zipfile.ZIP_DEFLATED
            z.writestr(info, data)
    return out.getvalue()


def _package(parts: dict[str, tuple[str, str]], main: str, title: str, author: str) -> bytes:
    """An Office file: ``parts`` maps a name to its content type and XML."""
    types = "".join(f'<Override PartName="/{n}" ContentType="{t}"/>' for n, (t, _) in parts.items())
    rels = f'<Relationships xmlns="{_NS}package/2006/relationships">'
    files: dict[str, str | bytes] = {
        "[Content_Types].xml": _HEAD + f'<Types xmlns="{_NS}package/2006/content-types">'
        '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
        f'<Default Extension="xml" ContentType="application/xml"/>{types}'
        '<Override PartName="/docProps/core.xml" ContentType="application/vnd.openxmlformats-package.core-properties+xml"/></Types>',
        "_rels/.rels": _HEAD + rels
        + f'<Relationship Id="r1" Type="{_NS}officeDocument/2006/relationships/officeDocument" Target="{main}"/>'
        f'<Relationship Id="r2" Type="{_NS}package/2006/relationships/metadata/core-properties" Target="docProps/core.xml"/></Relationships>',
        "docProps/core.xml": _HEAD
        + f'<cp:coreProperties xmlns:cp="{_NS}package/2006/metadata/core-properties" xmlns:dc="http://purl.org/dc/elements/1.1/">'
        f"<dc:title>{escape(title)}</dc:title><dc:creator>{escape(author)}</dc:creator>"
        "<dc:description>Made up for a LabForge lab. No real people or organisations.</dc:description></cp:coreProperties>",
    }
    if main.startswith("xl/"):
        files["xl/_rels/workbook.xml.rels"] = (
            _HEAD + rels + f'<Relationship Id="r1" Type="{_NS}officeDocument/2006/relationships/worksheet" Target="sheet1.xml"/>'
            f'<Relationship Id="r2" Type="{_NS}officeDocument/2006/relationships/styles" Target="styles.xml"/></Relationships>')
    files.update({n: _HEAD + body for n, (_, body) in parts.items()})
    return _zip(files)


def _para(text: str, bold: bool = False, size: int = 22, after: int = 140) -> str:
    return (f'<w:p><w:pPr><w:spacing w:after="{after}"/></w:pPr><w:r><w:rPr><w:rFonts w:ascii="Calibri" w:hAnsi="Calibri"/>'
            f'{"<w:b/>" if bold else ""}<w:sz w:val="{size}"/></w:rPr><w:t xml:space="preserve">{escape(text)}</w:t></w:r></w:p>')


def _docx(title: str, author: str, blocks: list[str | list[list[str]]]) -> bytes:
    """A text is a paragraph, ``# text`` a heading, and a list of rows a table."""
    body = _para(ORG, size=20) + _para(title, True, 34, 240)
    for b in blocks:
        if isinstance(b, str):
            body += _para(b[2:], True, 26) if b.startswith("# ") else _para(b)
            continue
        width = 9000 // len(b[0])
        edge = "".join(f'<w:{s} w:val="single" w:sz="4" w:color="999999"/>' for s in ("top", "left", "bottom", "right", "insideH", "insideV"))
        grid = f'<w:gridCol w:w="{width}"/>' * len(b[0])
        body += (f'<w:tbl><w:tblPr><w:tblW w:w="9000" w:type="dxa"/><w:tblBorders>{edge}</w:tblBorders></w:tblPr>'
                 f'<w:tblGrid>{grid}</w:tblGrid>')
        for i, row in enumerate(b):
            cells = "".join(f'<w:tc><w:tcPr><w:tcW w:w="{width}" w:type="dxa"/></w:tcPr>{_para(c, i == 0, 20, 40)}</w:tc>' for c in row)
            body += f"<w:tr>{cells}</w:tr>"
        body += "</w:tbl>" + _para("")
    doc = (f'<w:document xmlns:w="{_NS}wordprocessingml/2006/main"><w:body>{body}<w:sectPr><w:pgSz w:w="11906" w:h="16838"/>'
           '<w:pgMar w:top="1300" w:right="1300" w:bottom="1300" w:left="1300" w:header="700" w:footer="700" w:gutter="0"/></w:sectPr></w:body></w:document>')
    kind = "application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"
    return _package({"word/document.xml": (kind, doc)}, "word/document.xml", title, author)


def _xlsx(title: str, author: str, sheet: str, widths: list[int], rows: list[Row], total: str = "") -> bytes:
    """The first row is the heading. ``total`` names the columns that get a sum below them, such as ``BC``."""
    lines = []
    for r, row in enumerate(rows, 1):
        cells = ""
        for c, v in enumerate(row):
            ref = f"{chr(65 + c)}{r}"
            cells += (f'<c r="{ref}" s="2"><v>{v}</v></c>' if isinstance(v, int)
                      else f'<c r="{ref}" s="{int(r == 1)}" t="inlineStr"><is><t>{escape(v)}</t></is></c>')
        lines.append(f'<row r="{r}">{cells}</row>')
    if total:
        r = len(rows) + 1
        cells = f'<c r="A{r}" s="1" t="inlineStr"><is><t>Total</t></is></c>'
        for col in total:
            amount = sum(int(row[ord(col) - 65]) for row in rows[1:])
            cells += f'<c r="{col}{r}" s="3"><f>SUM({col}2:{col}{r - 1})</f><v>{amount}</v></c>'
        lines.append(f'<row r="{r}">{cells}</row>')
    ns = f'xmlns="{_NS}spreadsheetml/2006/main"'
    cols = "".join(f'<col min="{i}" max="{i}" width="{w}" customWidth="1"/>' for i, w in enumerate(widths, 1))
    styles = (f'<styleSheet {ns}><fonts count="2"><font><sz val="11"/><name val="Calibri"/></font><font><b/><sz val="11"/><name val="Calibri"/></font></fonts>'
              '<fills count="2"><fill><patternFill patternType="none"/></fill><fill><patternFill patternType="gray125"/></fill></fills>'
              '<borders count="1"><border/></borders><cellStyleXfs count="1"><xf/></cellStyleXfs><cellXfs count="4"><xf/><xf fontId="1" applyFont="1"/>'
              '<xf numFmtId="3" applyNumberFormat="1"/><xf numFmtId="3" fontId="1" applyFont="1" applyNumberFormat="1"/></cellXfs></styleSheet>')
    kind = "application/vnd.openxmlformats-officedocument.spreadsheetml."
    return _package({
        "xl/workbook.xml": (kind + "sheet.main+xml", f'<workbook {ns} xmlns:r="{_NS}officeDocument/2006/relationships"><sheets>'
                            f'<sheet name="{escape(sheet)}" sheetId="1" r:id="r1"/></sheets></workbook>'),
        "xl/sheet1.xml": (kind + "worksheet+xml", f'<worksheet {ns}><cols>{cols}</cols><sheetData>{"".join(lines)}</sheetData></worksheet>'),
        "xl/styles.xml": (kind + "styles+xml", styles)}, "xl/workbook.xml", title, author)


def _pdf(title: str, author: str, lines: list[str]) -> bytes:
    """One page. ``|`` starts a second column."""
    def put(font: str, size: int, x: int, y: int, text: str) -> str:
        safe = text.replace("\\", r"\\").replace("(", r"\(").replace(")", r"\)")
        return f"BT /{font} {size} Tf {x} {y} Td ({safe}) Tj ET\n"

    page, y = put("F1", 10, 60, 780, author) + put("F2", 17, 60, 750, title), 715
    for line in lines:
        page += "".join(put("F1", 11, 60 + 230 * i, y, part.strip()) for i, part in enumerate(line.split("|")))
        y -= 20
    font = "<</Type/Font/Subtype/Type1/BaseFont/Helvetica{}>>"
    objects = ["<</Type/Catalog/Pages 2 0 R>>", "<</Type/Pages/Kids[3 0 R]/Count 1>>",
               "<</Type/Page/Parent 2 0 R/MediaBox[0 0 595 842]/Contents 4 0 R/Resources<</Font<</F1 5 0 R/F2 6 0 R>>>>>>",
               f"<</Length {len(page)}>>stream\n{page}endstream", font.format(""), font.format("-Bold"),
               f"<</Title({title})/Author({author})/Subject(Made up for a LabForge lab)>>"]
    out, at = "%PDF-1.4\n", []
    for i, o in enumerate(objects, 1):
        at.append(len(out))
        out += f"{i} 0 obj\n{o}\nendobj\n"
    table = f"xref\n0 {len(objects) + 1}\n0000000000 65535 f \n" + "".join(f"{a:010d} 00000 n \n" for a in at)
    return (out + table + f"trailer<</Size {len(objects) + 1}/Root 1 0 R/Info 7 0 R>>\nstartxref\n{len(out)}\n%%EOF\n").encode("ascii")


_BOB, _DANIEL, _PRIYA = "Bob Tanaka", "Daniel Osei", "Priya Nair"
_ROOM = "~" * 12  # with a mark of five letters that makes 17, as long as "30 September 2026"


def files() -> dict[str, tuple[int, bytes]]:
    """Name of each file, how many days old it has to look, and its content."""
    return {
        "Budget @Y0@ draft 3.xlsx": (2, _xlsx("Budget @Y0@, draft 3", _BOB, "Budget", [24, 15, 15, 40], [
            ["Department", "@Y1@ actual", "@Y0@ plan", "Note"],
            ["Harbour operations", 4180000, 4350000, "Two more pilots"],
            ["Dredging", 2260000, 2900000, "North channel, see tender LPA-014"],
            ["Security and access", 740000, 810000, "New gates at Berth 4"],
            ["IT", 395000, 460000, "Replace the file server"],
            ["Buildings", 612000, 540000, "Roof of Shed 2 is done"],
            ["Training", 88000, 95000, ""]], "BC")),
        "Supplier payments @M1@.xlsx": (4, _xlsx("Supplier payments, @M1@", _BOB, "Payments", [28, 14, 13, 30], [
            ["Supplier", "Invoice", "Amount", "Status"],
            ["Varley Marine Services", "VM-20418", 186400, "Paid"],
            ["Osprey Crane Hire", "OC-7731", 42950, "Paid"],
            ["Tidewell Electrical", "TE-1190", 18275, "Waiting for Daniel"],
            ["Hollins Security", "HS-0562", 27600, "Paid"],
            ["Merrow Fuel", "MF-9004", 61120, "Question about the quantity"]], "C")),
        "Overtime pilots.xlsx": (9, _xlsx("Overtime of the pilots, in hours", _BOB, "Hours", [18, 11, 11, 11], [
            ["Pilot", "@M3@", "@M2@", "@M1@"], ["E. Falk", 14, 22, 19], ["R. Adeyemi", 9, 17, 25],
            ["J. Lindqvist", 21, 12, 16], ["S. Moretti", 11, 15, 20]], "BCD")),
        "Tender LPA-014 evaluation.docx": (3, _docx("Tender LPA-014: dredging of the north channel", _PRIYA, [
            "Evaluation, @D3@. Confidential until the board has decided.",
            "# Offers", "Three companies sent an offer before the deadline.",
            [["Company", "Price", "Time", "Score"], ["Varley Marine Services", "2,780,000", "14 weeks", "86"],
             ["Brackwater Dredging", "2,615,000", "21 weeks", "79"], ["Castellan Ports", "3,240,000", "12 weeks", "74"]],
            "# Advice", "Brackwater is the cheapest, but 21 weeks means working through the ferry season. We advise the board to choose Varley.",
            "# Open question", "Varley wants 30 percent up front. Daniel would like to offer 15.", "Priya Nair, procurement"])),
        "Minutes finance meeting @I4@.docx": (4, _docx("Finance meeting", _BOB, [
            "@D4@, room 2.11. Present: Daniel Osei, Priya Nair, Bob Tanaka. Absent: Ruth Calder.",
            "# 1. Budget", "Draft 3 goes to the board. The plan for dredging went up after the offers came in. Bob adds a line that explains it.",
            "# 2. Merrow Fuel", "The last invoice has 4,000 litres more than the harbour log. Priya calls them.",
            "# 3. File server", "IT wants to replace it soon. Until then the finance files stay on Bob's computer, and Alice from IT keeps her access for the backup.",
            [["Who", "What", "When"], ["Bob", "Send draft 3 to the board", "Friday"], ["Priya", "Call Merrow Fuel", "This week"],
             ["Daniel", "Answer Varley about the first payment", "Before the board meets"]]])),
        "Memo first payment Varley.docx": (1, _docx("First payment to Varley Marine Services", _DANIEL, [
            "To: the board. From: Daniel Osei, head of finance. @D1@.",
            "Varley asks for 30 percent when we sign. That is 834,000, and more than our rules allow without a bank guarantee.",
            "I suggest 15 percent when we sign, 15 percent when the dredger arrives, and the rest per month of work.",
            "Please do not discuss this with the other two companies before the board has decided."])),
        "Invoice VM-20418 Varley.pdf": (12, _pdf("Invoice VM-20418", "Varley Marine Services", [
            "From: Varley Marine Services | To: Larkmoor Port Authority", f"Date: @D12@{_ROOM} | Pay before: @F24@{_ROOM}", "",
            "Survey of the north channel | 148,000", "Two days of extra soundings | 26,400", "Report and drawings | 12,000", "Total | 186,400", "",
            "Reference: LPA-014"])),
        "Invoice MF-9004 Merrow Fuel.pdf": (11, _pdf("Invoice MF-9004", "Merrow Fuel", [
            "From: Merrow Fuel | To: Larkmoor Port Authority", f"Date: @D11@{_ROOM} | Pay before: @F24@{_ROOM}", "",
            "Marine diesel, 47,000 litres | 61,120", "Total | 61,120", "", "Delivered to Berth 2"])),
        "to do.txt": (1, b"- explain the dredging line in the budget\r\n- chase Daniel about Tidewell\r\n- Merrow: 47,000 or 43,000 litres?\r\n"
                         b"- ask Alice if the backup ran on Friday\r\n- cake for Ruth, Thursday\r\n"),
        # Two old files, so that a search by date has something to leave behind.
        "Budget @Y1@ final.xlsx": (330, _xlsx("Budget @Y1@, final", _BOB, "Budget", [24, 15], [
            ["Department", "@Y1@ plan"], ["Harbour operations", 4150000], ["Dredging", 2200000], ["Security and access", 760000],
            ["IT", 380000], ["Buildings", 650000], ["Training", 90000]], "B")),
        "Travel rules @Z540@.docx": (540, _docx("Travel rules", "Ruth Calder", [
            "Book trains in second class.", "Keep every receipt and hand it in within two weeks.", "Ask Daniel before you book anything above 400."])),
    }


@lru_cache(maxsize=1)
def payload() -> str:
    """The zip as base64. ``ages.txt`` in it has one line per file: days old, a bar, and the name."""
    all_files = files()
    ages = "\r\n".join(f"{ago}|{name}" for name, (ago, _) in all_files.items())
    return base64.b64encode(_zip({"ages.txt": ages, **{n: data for n, (_, data) in all_files.items()}})).decode("ascii")
