"""Builders for the two DOCX sample documents (python-docx).

* ``02_atadas_atveteli_jegyzokonyv.docx`` - műszaki átadás-átvételi jegyzőkönyv
* ``04_levelezes.docx`` - e-mail levelezés exportja

The output is byte-reproducible: core properties use fixed dates, ``docProps/app.xml``
is replaced by a minimal honest version, the template thumbnail (if any) is dropped and
every ZIP entry gets a fixed timestamp (see :func:`normalize_docx`).
"""

from __future__ import annotations

import zipfile
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC, date, datetime, time
from pathlib import Path

import case_facts as f
from docx import Document
from docx.document import Document as DocxDocument
from docx.enum.table import WD_TABLE_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Cm, Mm, Pt, RGBColor
from docx.styles.style import BaseStyle
from docx.table import Table, _Cell
from docx.text.paragraph import Paragraph

NAVY = RGBColor(0x1B, 0x2A, 0x4A)
BODY_FONT_PROTOCOL = "Times New Roman"
BODY_FONT_EMAIL = "Calibri"

_APP_XML = (
    '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'
    '<Properties xmlns="http://schemas.openxmlformats.org/officeDocument/2006/extended-properties" '
    'xmlns:vt="http://schemas.openxmlformats.org/officeDocument/2006/docPropsVTypes">'
    "<Application>Verdictum sample generator (python-docx)</Application>"
    "<DocSecurity>0</DocSecurity><ScaleCrop>false</ScaleCrop>"
    "<LinksUpToDate>false</LinksUpToDate><SharedDoc>false</SharedDoc>"
    "<HyperlinksChanged>false</HyperlinksChanged><AppVersion>1.0000</AppVersion>"
    "</Properties>"
)


# --------------------------------------------------------------------------------------
# Low-level helpers
# --------------------------------------------------------------------------------------
def _set_style_font(
    style: BaseStyle,
    name: str,
    size_pt: float | None = None,
    *,
    bold: bool | None = None,
    color: RGBColor | None = None,
) -> None:
    """Set an explicit font on a style, removing theme-font indirection.

    python-docx only writes ``w:ascii``/``w:hAnsi``; the default template's heading
    styles also carry ``w:asciiTheme`` etc., which Word gives precedence to.  We drop
    those so the document renders identically everywhere.
    """
    font = style.font  # type: ignore[attr-defined]
    font.name = name
    if size_pt is not None:
        font.size = Pt(size_pt)
    if bold is not None:
        font.bold = bold
    if color is not None:
        font.color.rgb = color
    rpr = style.element.get_or_add_rPr()
    rfonts = rpr.find(qn("w:rFonts"))
    if rfonts is None:
        rfonts = OxmlElement("w:rFonts")
        rpr.insert(0, rfonts)
    for attr in ("w:asciiTheme", "w:hAnsiTheme", "w:eastAsiaTheme", "w:cstheme"):
        if rfonts.get(qn(attr)) is not None:
            del rfonts.attrib[qn(attr)]
    for attr in ("w:ascii", "w:hAnsi", "w:cs", "w:eastAsia"):
        rfonts.set(qn(attr), name)


def _set_language(style: BaseStyle, lang: str = "hu-HU") -> None:
    rpr = style.element.get_or_add_rPr()
    el = rpr.find(qn("w:lang"))
    if el is None:
        el = OxmlElement("w:lang")
        rpr.append(el)
    el.set(qn("w:val"), lang)
    el.set(qn("w:eastAsia"), lang)


def _new_document(
    *, body_font: str, title: str, subject: str, author: str, keywords: str, when: datetime
) -> DocxDocument:
    doc = Document()
    section = doc.sections[0]
    section.page_width, section.page_height = Mm(210), Mm(297)
    section.top_margin, section.bottom_margin = Cm(2.2), Cm(2.2)
    section.left_margin, section.right_margin = Cm(2.4), Cm(2.2)
    section.header_distance = section.footer_distance = Cm(1.0)

    styles = doc.styles
    normal = styles["Normal"]
    _set_style_font(normal, body_font, 11)
    _set_language(normal)
    normal.paragraph_format.space_after = Pt(4)  # type: ignore[attr-defined]
    normal.paragraph_format.line_spacing = 1.15  # type: ignore[attr-defined]
    _set_style_font(styles["Title"], body_font, 16, bold=True, color=NAVY)
    _set_style_font(styles["Subtitle"], body_font, 11.5, color=NAVY)
    _set_style_font(styles["Heading 1"], body_font, 12.5, bold=True, color=NAVY)
    _set_style_font(styles["Heading 2"], body_font, 11.5, bold=True, color=NAVY)
    for name in ("Title", "Subtitle", "Heading 1", "Heading 2", "List Bullet", "Table Grid"):
        _set_language(styles[name])
    styles["Heading 1"].paragraph_format.space_before = Pt(12)  # type: ignore[attr-defined]
    styles["Heading 1"].paragraph_format.space_after = Pt(4)  # type: ignore[attr-defined]

    core = doc.core_properties
    core.title = title
    core.subject = subject
    core.author = author
    core.last_modified_by = author
    core.keywords = keywords
    core.comments = f.FICTION_NOTICE_HU
    core.category = "Fiktív mintadokumentum"
    core.language = "hu-HU"
    core.created = when
    core.modified = when
    core.revision = 1
    return doc


def _label_value(doc: DocxDocument, label: str, value: str) -> Paragraph:
    """``Label: value`` paragraph with a bold label; ``paragraph.text`` stays plain."""
    p = doc.add_paragraph()
    p.add_run(f"{label}: ").bold = True
    p.add_run(value)
    return p


def _bottom_border(paragraph: Paragraph) -> None:
    ppr = paragraph._p.get_or_add_pPr()
    bdr = OxmlElement("w:pBdr")
    bottom = OxmlElement("w:bottom")
    for key, val in (("w:val", "single"), ("w:sz", "6"), ("w:space", "4"), ("w:color", "1B2A4A")):
        bottom.set(qn(key), val)
    bdr.append(bottom)
    ppr.append(bdr)


def _shade(cell: _Cell, fill_hex: str) -> None:
    tcpr = cell._tc.get_or_add_tcPr()
    shd = OxmlElement("w:shd")
    shd.set(qn("w:val"), "clear")
    shd.set(qn("w:color"), "auto")
    shd.set(qn("w:fill"), fill_hex)
    tcpr.append(shd)


def _add_page_field(paragraph: Paragraph, size_pt: float = 8.5) -> None:
    """Append a PAGE field (rendered by Word as the current page number)."""
    run = paragraph.add_run()
    run.font.size = Pt(size_pt)
    run.font.color.rgb = RGBColor(0x55, 0x55, 0x55)
    begin = OxmlElement("w:fldChar")
    begin.set(qn("w:fldCharType"), "begin")
    instr = OxmlElement("w:instrText")
    instr.set(qn("xml:space"), "preserve")
    instr.text = " PAGE "
    sep = OxmlElement("w:fldChar")
    sep.set(qn("w:fldCharType"), "separate")
    num = OxmlElement("w:t")
    num.text = "1"
    end = OxmlElement("w:fldChar")
    end.set(qn("w:fldCharType"), "end")
    for el in (begin, instr, sep, num, end):
        run._r.append(el)


def _header_footer(doc: DocxDocument, header_text: str, footer_text: str) -> None:
    section = doc.sections[0]
    hp = section.header.paragraphs[0]
    hp.text = header_text
    hp.alignment = WD_ALIGN_PARAGRAPH.RIGHT
    for run in hp.runs:
        run.font.size = Pt(8.5)
        run.font.color.rgb = RGBColor(0x55, 0x55, 0x55)
    fp = section.footer.paragraphs[0]
    fp.alignment = WD_ALIGN_PARAGRAPH.CENTER
    run = fp.add_run(f"{footer_text} | ")
    run.font.size = Pt(8.5)
    run.font.color.rgb = RGBColor(0x55, 0x55, 0x55)
    _add_page_field(fp)
    tail = fp.add_run(". oldal")
    tail.font.size = Pt(8.5)
    tail.font.color.rgb = RGBColor(0x55, 0x55, 0x55)


def _keep_table_together(table: Table) -> None:
    """Keep a short table on one page: rows never split, every row stays with the next,
    and the first row repeats as a header if Word ever has to break it anyway."""
    rows = list(table.rows)
    for idx, row in enumerate(rows):
        trpr = row._tr.get_or_add_trPr()
        trpr.append(OxmlElement("w:cantSplit"))
        if idx == 0:
            trpr.append(OxmlElement("w:tblHeader"))
        if idx < len(rows) - 1:
            for cell in row.cells:
                for par in cell.paragraphs:
                    par.paragraph_format.keep_with_next = True


def _set_col_widths(table_cells: Sequence[Sequence[_Cell]], widths_cm: Sequence[float]) -> None:
    for row in table_cells:
        for cell, width in zip(row, widths_cm, strict=True):
            cell.width = Cm(width)


def normalize_docx(path: Path, stamp: datetime) -> None:
    """Rewrite the DOCX ZIP deterministically.

    * fixed entry timestamps, stable entry order, DEFLATE compression
    * honest minimal ``docProps/app.xml``
    * drop ``docProps/thumbnail.*`` and its package relationship (template leftovers)
    """
    with zipfile.ZipFile(path) as zin:
        entries = [(info.filename, zin.read(info.filename)) for info in zin.infolist()]
    date_time = (stamp.year, stamp.month, stamp.day, stamp.hour, stamp.minute, stamp.second)
    tmp = path.with_suffix(".tmp")
    with zipfile.ZipFile(tmp, "w", compression=zipfile.ZIP_DEFLATED) as zout:
        for name, data in entries:
            if name.startswith("docProps/thumbnail"):
                continue
            if name == "docProps/app.xml":
                data = _APP_XML.encode("utf-8")
            if name == "_rels/.rels":
                data = _strip_thumbnail_rel(data)
            if name == "[Content_Types].xml":
                data = data.replace(b'<Default Extension="jpeg" ContentType="image/jpeg"/>', b"")
            info = zipfile.ZipInfo(name, date_time=date_time)
            info.compress_type = zipfile.ZIP_DEFLATED
            info.external_attr = 0o644 << 16
            zout.writestr(info, data)
    tmp.replace(path)


def _strip_thumbnail_rel(rels_xml: bytes) -> bytes:
    import re

    return re.sub(rb"<Relationship [^>]*Target=\"docProps/thumbnail\.[a-z]+\"[^>]*/>", b"", rels_xml)


# --------------------------------------------------------------------------------------
# 02 - Műszaki átadás-átvételi jegyzőkönyv
# --------------------------------------------------------------------------------------
@dataclass(frozen=True)
class Defect:
    description: str
    location: str


DEFECTS: tuple[Defect, ...] = (
    Defect(
        "Fészkesedés a födém alsó síkján, kb. 0,8 m² felületen; a betonfelület javítása szükséges.",
        "2. emeleti födém, A lépcsőház, 2.03. számú lakás",
    ),
    Defect(
        "Két lépcsőfok élsérülése; a lépcsőfokok élének javítása szükséges.",
        "A lépcsőház, a földszint és az 1. emelet közötti lépcsőkar",
    ),
    Defect(
        "Az attikafal áttöréseinek ideiglenes lezárása hiányos; "
        "a csapadékvíz elleni ideiglenes védelem kiegészítése szükséges.",
        "Tetőfödém, északi homlokzat",
    ),
)


def build_handover_protocol(out: Path) -> None:
    """Create ``02_atadas_atveteli_jegyzokonyv.docx``."""
    p = f.PEOPLE
    when = datetime.combine(f.HANDOVER_DATE, time(12, 30), tzinfo=UTC)
    doc = _new_document(
        body_font=BODY_FONT_PROTOCOL,
        title="Műszaki átadás-átvételi jegyzőkönyv",
        subject=f"{f.PROJECT['name']} – {f.PROJECT['building']}, szerkezetkész állapot",
        author=f.VALLALKOZO.name,
        keywords=f"átadás-átvétel; hiánypótlási lista; {f.CONTRACT_NO}",
        when=when,
    )
    _header_footer(
        doc,
        f"{f.MEGRENDELO.name} – {f.VALLALKOZO.name} | {f.PROJECT['name']}",
        f"{f.CONTRACT_NO} | {f.FICTION_NOTICE_HU}",
    )

    title = doc.add_paragraph("MŰSZAKI ÁTADÁS-ÁTVÉTELI JEGYZŐKÖNYV", style="Title")
    title.alignment = WD_ALIGN_PARAGRAPH.CENTER
    sub = doc.add_paragraph(f"{f.PROJECT['name']} – {f.PROJECT['building']}, szerkezetkész állapot", style="Subtitle")
    sub.alignment = WD_ALIGN_PARAGRAPH.CENTER

    doc.add_paragraph("1. Általános adatok", style="Heading 1")
    _label_value(
        doc,
        "Az eljárás helye",
        f"{f.PROJECT['address']} (hrsz. {f.PROJECT['hrsz']}), építési terület, felvonulási iroda",
    )
    _label_value(doc, "Az eljárás időpontja", f"{f.hu_date(f.HANDOVER_DATE)}, 10:00 óra")
    _label_value(
        doc,
        "Az alapul szolgáló szerződés",
        f"{f.CONTRACT_NO} számú vállalkozási szerződés (kelt: Budapest, {f.hu_date(f.CONTRACT_DATE)})",
    )
    _label_value(doc, "Megrendelő", f"{f.MEGRENDELO.name} ({f.MEGRENDELO.seat})")
    _label_value(doc, "Vállalkozó", f"{f.VALLALKOZO.name} ({f.VALLALKOZO.seat})")
    _label_value(doc, "Építési engedély", f"{f.PROJECT['permit']} számú, véglegessé vált építési engedély")
    _label_value(doc, "A készre jelentés időpontja", f"{f.hu_date(f.COMPLETION_REPORTED)} (elektronikus építési napló)")

    doc.add_paragraph("2. Jelen vannak", style="Heading 1")
    for line in (
        f"Megrendelő részéről: {p['megrendelo_tech']['name']} {p['megrendelo_tech']['title']} "
        "(a Megrendelő képviseletében, meghatalmazás alapján)",
        f"Megrendelő részéről: {p['megrendelo_pm']['name']} {p['megrendelo_pm']['title']}",
        f"Megrendelő megbízásából: {p['inspector']['name']} {p['inspector']['title']} "
        f"({p['inspector']['firm']}, névjegyzéki szám: {p['inspector']['reg_no']})",
        f"Vállalkozó részéről: {p['vallalkozo_md']['name']} {p['vallalkozo_md']['title']}",
        f"Vállalkozó részéről: {p['vallalkozo_site']['name']} {p['vallalkozo_site']['title']}, "
        f"felelős műszaki vezető (névjegyzéki szám: {p['vallalkozo_site']['reg_no']})",
    ):
        doc.add_paragraph(line, style="List Bullet")

    doc.add_paragraph("3. Az átadás-átvétel tárgya", style="Heading 1")
    doc.add_paragraph(
        "A Vállalkozó a vállalkozási szerződés 1. pontjában meghatározott Munkát, a "
        f"{f.PROJECT['building']} szerkezetkész állapotának kivitelezését készre jelentette és "
        "átadásra felajánlotta."
    )
    doc.add_paragraph(
        "A Felek a helyszíni bejárás során megtekintették az alapozást, a pinceszinti és felmenő "
        "teherhordó szerkezeteket, a födémeket, a lépcsőszerkezeteket, a tetőszerkezetet, valamint a "
        "csapadékvíz elleni ideiglenes védelmet."
    )
    doc.add_paragraph(
        "A műszaki ellenőr megállapította, hogy a Munka a véglegessé vált építési engedélynek és a "
        "kiviteli terveknek megfelelően, rendeltetésszerű használatra alkalmas módon készült el."
    )

    doc.add_paragraph("4. Átadott dokumentáció", style="Heading 1")
    for line in (
        "megvalósulási tervdokumentáció (szerkezetkész állapot), 2 példányban",
        "a beépített anyagok és termékek teljesítménynyilatkozatai",
        "betonvizsgálati (próbatest-szilárdsági) jegyzőkönyvek",
        "a felelős műszaki vezető nyilatkozata",
        "az elektronikus építési napló vonatkozó részeinek kivonata",
    ):
        doc.add_paragraph(line, style="List Bullet")

    doc.add_paragraph("5. Hiánypótlási lista", style="Heading 1")
    intro = doc.add_paragraph(
        "A bejárás során a Felek az alábbi, a rendeltetésszerű használatot nem akadályozó hiányosságokat rögzítették:"
    )
    intro.paragraph_format.keep_with_next = True
    headers = ("Ssz.", "Hiányosság leírása", "Helye", "Javítási határidő", "Felelős")
    table = doc.add_table(rows=1, cols=len(headers))
    table.style = doc.styles["Table Grid"]
    table.alignment = WD_TABLE_ALIGNMENT.CENTER
    for cell, text in zip(table.rows[0].cells, headers, strict=True):
        cell.text = ""
        cell.paragraphs[0].add_run(text).bold = True
        _shade(cell, "E8EBF1")
    for idx, defect in enumerate(DEFECTS, start=1):
        row = table.add_row().cells
        row[0].text = f"{idx}."
        row[1].text = defect.description
        row[2].text = defect.location
        row[3].text = f.hu_date(f.DEFECTS_DEADLINE)
        row[4].text = "Vállalkozó"
    _set_col_widths([r.cells for r in table.rows], (1.1, 6.6, 4.4, 2.6, 2.0))
    for row in table.rows:
        for cell in row.cells:
            for par in cell.paragraphs:
                par.paragraph_format.space_after = Pt(0)
                for run in par.runs:
                    run.font.size = Pt(10)
    _keep_table_together(table)

    doc.add_paragraph()
    doc.add_paragraph("A Vállalkozó vállalja, hogy a fenti hiányosságokat legkésőbb 2026. július 31-ig kijavítja.")
    doc.add_paragraph(
        "A hiánypótlás elvégzését a Felek a vállalkozási szerződés 7.5. pontja szerint közös helyszíni "
        "bejárás alapján, külön jegyzőkönyvben rögzítik."
    )

    doc.add_paragraph("6. Nyilatkozatok", style="Heading 1")
    for line in (
        "A Megrendelő képviselője a Munkát a hiánypótlási listában foglaltak teljesítésének feltételével átveszi.",
        "A műszaki ellenőr az átvételt javasolja.",
        "A Vállalkozó a hiánypótlási listában foglaltakat tudomásul veszi, és azok kijavítását vállalja.",
        "A munkaterület őrzésének és állagmegóvásának kötelezettsége a jegyzőkönyv aláírásával a "
        "Megrendelőre száll át.",
        f"A jótállási idő kezdő napja: {f.hu_date(f.HANDOVER_DATE)}",
        "A Felek egyéb észrevételt nem tettek.",
        "A jegyzőkönyv 4 eredeti példányban készült, amelyet a jelenlévők elolvasás után jóváhagyólag aláírtak.",
    ):
        doc.add_paragraph(line)

    doc.add_paragraph("7. Aláírások", style="Heading 1")
    doc.add_paragraph(f"Budapest, {f.hu_date(f.HANDOVER_DATE)}")
    sig = doc.add_table(rows=2, cols=2)
    sig.alignment = WD_TABLE_ALIGNMENT.CENTER
    blocks = (
        ("Megrendelő képviseletében:", p["megrendelo_tech"]["name"], p["megrendelo_tech"]["title"]),
        ("Vállalkozó képviseletében:", p["vallalkozo_md"]["name"], p["vallalkozo_md"]["title"]),
        ("Megrendelő megbízásából:", p["inspector"]["name"], p["inspector"]["title"]),
        ("Vállalkozó részéről:", p["vallalkozo_site"]["name"], "felelős műszaki vezető"),
    )
    for cell, (role, name, title_text) in zip((c for r in sig.rows for c in r.cells), blocks, strict=True):
        cell.text = ""
        first = cell.paragraphs[0]
        first.add_run(role).italic = True
        cell.add_paragraph(f"{name} s.k.").runs[0].bold = True
        cell.add_paragraph(title_text)
        for par in cell.paragraphs:
            par.alignment = WD_ALIGN_PARAGRAPH.CENTER
            par.paragraph_format.space_after = Pt(0)
        cell.paragraphs[-1].paragraph_format.space_after = Pt(14)

    doc.save(str(out))
    normalize_docx(out, when)


# --------------------------------------------------------------------------------------
# 04 - E-mail levelezés (export)
# --------------------------------------------------------------------------------------
@dataclass(frozen=True)
class Email:
    sender: str
    to: str
    cc: str
    sent: datetime
    subject: str
    body: tuple[str, ...]
    signature: tuple[str, ...]
    attachments: str = "nincs"


def _addr(person_key: str) -> str:
    person = f.PEOPLE[person_key]
    return f"{person['name']} <{person['email']}>"


def _sent(d: date, hh: int, mm: int) -> datetime:
    return datetime.combine(d, time(hh, mm))


SUBJECT = f"{f.INVOICE_NO} számú végszámla – késedelmi kötbér, beszámítás"

EMAILS: tuple[Email, ...] = (
    Email(
        sender=_addr("megrendelo_tech"),
        to=_addr("vallalkozo_md"),
        cc=f"{_addr('megrendelo_ceo')}; {_addr('megrendelo_pm')}",
        sent=_sent(f.EMAIL_A_DATE, 14, 32),
        subject=SUBJECT,
        body=(
            "Tisztelt Mester Úr!",
            "Hivatkozással a társaságaink között 2026. február 10-én létrejött, "
            f"{f.CONTRACT_NO} számú vállalkozási szerződésre (a továbbiakban: Szerződés), valamint az Önök "
            f"által 2026. július 15-én kiállított, {f.INVOICE_NO} számú végszámlára, az alábbiakról tájékoztatom.",
            "A Szerződés 2.1. pontja szerint a teljesítési határidő 2026. június 30. volt. A műszaki "
            "átadás-átvételre ezzel szemben csak 2026. július 14-én került sor, így Önök 14 napos "
            "késedelemmel teljesítettek.",
            "A Szerződés 6.2. pontja alapján a késedelmi kötbér mértéke a nettó vállalkozói díj 0,5%-a minden "
            "késedelmes naptári nap után. A kötbér összege ennek megfelelően: "
            f"0,5% × {f.hu_ft(f.PRICE_NET)} × {f.PENALTY_CLAIMED_DAYS} nap = {f.hu_ft(f.PENALTY_CLAIMED)}.",
            f"Ezúton közlöm, hogy a {f.MEGRENDELO.name} a {f.hu_ft(f.PENALTY_CLAIMED)} összegű késedelmi "
            f"kötbérkövetelését az {f.INVOICE_NO} számú végszámla összegébe beszámítja.",
            "Tájékoztatom továbbá, hogy a műszaki átadás-átvételi jegyzőkönyv hiánypótlási listájában "
            "rögzített hiányosságok kijavítását Önök a mai napig nem igazolták, álláspontunk szerint azok nem "
            "kerültek kijavításra. Erre tekintettel a végszámla fennmaradó összegének kifizetését a "
            "hiányosságok kijavításának igazolásáig visszatartjuk.",
            "A fentiekre tekintettel a végszámla teljes összegének megfizetését megtagadjuk.",
        ),
        signature=("Üdvözlettel:", "Fehér Tamás", "műszaki igazgató", f.MEGRENDELO.name),
    ),
    Email(
        sender=_addr("vallalkozo_md"),
        to=_addr("megrendelo_tech"),
        cc=f"{_addr('megrendelo_ceo')}; {_addr('vallalkozo_site')}",
        sent=_sent(f.EMAIL_B_DATE, 9, 17),
        subject=f"VÁ: {SUBJECT}",
        body=(
            "Tisztelt Fehér Úr!",
            "Köszönöm 2026. augusztus 20-án kelt levelét. Az abban foglaltakat az alábbi okokból nem fogadjuk el.",
            "1. A Szerződés 3.1. pontja szerint Önök a jóváhagyott kiviteli terveket legkésőbb 2026. március "
            "1-jéig kötelesek lettek volna átadni. A jóváhagyott kiviteli tervek azonban csak 2026. március "
            "18-án érkeztek meg hozzánk, vagyis 17 napos késéssel.",
            "2. A Szerződés 3.3. pontja alapján a teljesítési határidő a tervátadás késedelmével azonos számú "
            "nappal, azaz 17 nappal meghosszabbodott, így az irányadó teljesítési határidő 2026. július 17. "
            "volt. A 2026. július 14-i műszaki átadás-átvétel tehát határidőben történt, késedelmi kötbér "
            "fizetésére nem vagyunk kötelesek, ezért a beszámítás alapjául szolgáló követelés nem áll fenn.",
            "3. A hiánypótlási listában szereplő három hiányosságot 2026. július 29-ig, a jegyzőkönyvben "
            "megállapított határidőn belül kijavítottuk. Erről Kiss Bence építésvezető kollégánk telefonon "
            "tájékoztatta Bodnár Zoltán műszaki ellenőr urat.",
            "4. A munkák során a talajmechanikai viszonyok miatt szükségessé vált az alaplemez kiegészítő "
            "megerősítése (többletvasalás és a pinceszinti sávalapok megerősítése). Ezt a pótmunkát a "
            f"helyszínen szóban egyeztetve, nettó {f.hu_ft(f.EXTRA_WORK_NET)} értékben elvégeztük; "
            "ellenértékéről külön számlát állítunk ki.",
            f"5. Kérem, hogy az {f.INVOICE_NO} számú végszámla teljes, bruttó {f.hu_ft(f.FINAL_GROSS)} "
            "összegét haladéktalanul fizessék meg, tekintettel arra, hogy a fizetési határidő 2026. augusztus "
            "14-én lejárt.",
        ),
        signature=("Üdvözlettel:", "Mester Gábor", "ügyvezető", f.VALLALKOZO.name),
    ),
    Email(
        sender=_addr("megrendelo_tech"),
        to=_addr("vallalkozo_md"),
        cc=_addr("megrendelo_ceo"),
        sent=_sent(f.EMAIL_C_DATE, 16, 5),
        subject=f"VÁ: VÁ: {SUBJECT}",
        body=(
            "Tisztelt Mester Úr!",
            "A kiviteli tervek átadásának időpontjára vonatkozó állítását vitatjuk. A jóváhagyott kiviteli "
            "terveket 2026. február 26-án személyesen átadtuk Kiss Bence építésvezető úrnak, így a teljesítési "
            "határidő nem hosszabbodott meg.",
            "A pótmunkára vonatkozó igényüket nem ismerjük el, mivel arra a Szerződés 5.2. pontja szerinti "
            "írásbeli megrendelést nem adtunk.",
            "Kötbérigényünket és a beszámításra vonatkozó nyilatkozatunkat fenntartjuk.",
        ),
        signature=("Üdvözlettel:", "Fehér Tamás", "műszaki igazgató", f.MEGRENDELO.name),
    ),
)


def _format_sent(dt: datetime) -> str:
    return f"{f.hu_date(dt.date())[:-1]}., {f.hu_weekday(dt.date())} {dt:%H:%M}"


def build_email_export(out: Path) -> None:
    """Create ``04_levelezes.docx``."""
    when = datetime.combine(f.EXPORT_DATE, time(11, 5), tzinfo=UTC)
    md = f.PEOPLE["vallalkozo_md"]
    doc = _new_document(
        body_font=BODY_FONT_EMAIL,
        title="E-mail levelezés – export",
        subject=f"{f.PROJECT['name']} – {f.INVOICE_NO} számú végszámla",
        author=md["name"],
        keywords=f"levelezés; kötbér; beszámítás; pótmunka; {f.INVOICE_NO}",
        when=when,
    )
    _header_footer(
        doc,
        f"{f.VALLALKOZO.name} | levelezés exportja",
        f"{f.INVOICE_NO} | {f.FICTION_NOTICE_HU}",
    )

    doc.add_paragraph("E-mail levelezés – export", style="Title")
    _label_value(doc, "Tárgykör", f"{f.PROJECT['name']} – {f.INVOICE_NO} számú végszámla, késedelmi kötbér, pótmunka")
    _label_value(doc, "Postafiók", f"{md['email']} ({f.VALLALKOZO.name})")
    _label_value(doc, "Exportálva", f"{f.hu_date(f.EXPORT_DATE)[:-1]}., 11:05")
    _label_value(doc, "Üzenetek száma", f"{len(EMAILS)} (időrendi sorrendben)")

    for idx, mail in enumerate(EMAILS, start=1):
        doc.add_paragraph(f"{idx}. üzenet", style="Heading 1")
        for label, value in (
            ("Feladó", mail.sender),
            ("Címzett", mail.to),
            ("Másolatot kap", mail.cc),
            ("Elküldve", _format_sent(mail.sent)),
            ("Tárgy", mail.subject),
        ):
            # keep the whole message header block (and the first body line) on one page
            _label_value(doc, label, value).paragraph_format.keep_with_next = True
        last = _label_value(doc, "Mellékletek", mail.attachments)
        last.paragraph_format.keep_with_next = True
        _bottom_border(last)
        last.paragraph_format.space_after = Pt(10)
        for para in mail.body:
            doc.add_paragraph(para)
        for line_no, line in enumerate(mail.signature):
            sp = doc.add_paragraph(line)
            sp.paragraph_format.space_after = Pt(0)
            if line_no == 0:
                sp.paragraph_format.space_before = Pt(6)

    doc.save(str(out))
    normalize_docx(out, when)
