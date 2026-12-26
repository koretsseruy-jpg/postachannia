"""Читання файлу обратки в єдиний текстовий вигляд.

PDF — текст сторінок (PyMuPDF). Excel — кожен рядок аркуша стає рядком тексту,
клітинки розділені « | », тож правила на кшталт «Разом: | 1707» працюють однаково.
Старий .xls конвертується в .xlsx через встановлений Excel (поки немає xlrd).
Зображення й PDF без тексту позначаються як такі, що потребують OCR.
"""
import datetime
import hashlib
import os
import re
import shutil
import subprocess
import tempfile
from dataclasses import dataclass, field
from typing import List, Optional

PDF_EXT = {".pdf"}
XLSX_EXT = {".xlsx", ".xlsm"}
XLS_EXT = {".xls"}
IMAGE_EXT = {".jpg", ".jpeg", ".png", ".bmp", ".tif", ".tiff", ".webp"}
WORD_EXT = {".docx"}


@dataclass
class Document:
    path: str
    kind: str                      # pdf | excel | image | word | unknown
    text: str = ""                 # текст як є (з переносами рядків)
    flat: str = ""                 # текст в один рядок, пробіли стиснуті
    pages: int = 0
    sha256: str = ""
    needs_ocr: bool = False        # текст можна отримати лише OCR
    ocr_used: bool = False         # текст отримано OCR — перевіряти уважніше
    errors: List[str] = field(default_factory=list)

    @property
    def name(self) -> str:
        return os.path.basename(self.path)


def _sha256(path: str) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def _flatten(text: str) -> str:
    return re.sub(r"[ \t\r\n  ]+", " ", text).strip()


def _cell_str(v) -> str:
    if v is None:
        return ""
    if isinstance(v, datetime.datetime):
        return v.strftime("%d.%m.%Y")
    if isinstance(v, float):
        return repr(round(v, 6)).rstrip("0").rstrip(".") if v != int(v) else str(int(v))
    return str(v).replace("\n", " ").replace(" ", " ").strip()


def _read_pdf(doc: Document) -> None:
    import fitz  # PyMuPDF
    with fitz.open(doc.path) as pdf:
        doc.pages = pdf.page_count
        parts = [page.get_text("text") for page in pdf]
    doc.text = "\n".join(parts)
    if len(doc.text.strip()) < 40:
        doc.needs_ocr = True


def _read_xlsx(doc: Document, path: Optional[str] = None) -> None:
    import openpyxl
    wb = openpyxl.load_workbook(path or doc.path, data_only=True, read_only=True)
    lines = []
    try:
        for ws in wb.worksheets:
            lines.append(f"### {ws.title}")
            for row in ws.iter_rows(values_only=True):
                vals = [_cell_str(v) for v in row]
                vals = [v for v in vals if v]
                if vals:
                    lines.append(" | ".join(vals))
    finally:
        wb.close()
    doc.pages = len(wb.sheetnames)
    doc.text = "\n".join(lines)


_XLS_PS = (
    "$ErrorActionPreference='Stop';"
    "$x=New-Object -ComObject Excel.Application;$x.Visible=$false;$x.DisplayAlerts=$false;"
    "try{$w=$x.Workbooks.Open($env:OBR_SRC,0,$true);$w.SaveAs($env:OBR_DST,51);$w.Close($false)}"
    "finally{$x.Quit();[void][Runtime.InteropServices.Marshal]::ReleaseComObject($x)}"
)


def xls_to_xlsx(src: str) -> str:
    """Конвертує .xls у тимчасовий .xlsx через Excel. Повертає шлях до копії."""
    tmpdir = tempfile.mkdtemp(prefix="obratky_")
    dst = os.path.join(tmpdir, "converted.xlsx")
    env = dict(os.environ, OBR_SRC=os.path.abspath(src), OBR_DST=dst)
    subprocess.run(
        ["powershell", "-NoProfile", "-NonInteractive", "-Command", _XLS_PS],
        env=env, check=True, capture_output=True, timeout=180,
    )
    return dst


def _read_xls(doc: Document) -> None:
    try:
        import xlrd  # noqa: F401  — якщо з'явиться, читаємо без Excel
        _read_xls_xlrd(doc)
        return
    except ImportError:
        pass
    tmp = xls_to_xlsx(doc.path)
    try:
        _read_xlsx(doc, tmp)
    finally:
        shutil.rmtree(os.path.dirname(tmp), ignore_errors=True)


def _read_xls_xlrd(doc: Document) -> None:
    import xlrd
    book = xlrd.open_workbook(doc.path)
    lines = []
    for sh in book.sheets():
        lines.append(f"### {sh.name}")
        for r in range(sh.nrows):
            vals = [_cell_str(v) for v in sh.row_values(r)]
            vals = [v for v in vals if v]
            if vals:
                lines.append(" | ".join(vals))
    doc.pages = book.nsheets
    doc.text = "\n".join(lines)


def _read_docx(doc: Document) -> None:
    import zipfile
    with zipfile.ZipFile(doc.path) as z:
        xml = z.read("word/document.xml").decode("utf-8", "ignore")
    xml = re.sub(r"</w:p>", "\n", xml)
    xml = re.sub(r"</w:tc>", " | ", xml)
    doc.text = re.sub(r"<[^>]+>", "", xml)


def _apply_ocr(doc: Document, ext: str) -> None:
    from . import ocr
    if not ocr.available():
        doc.errors.append("Модуль розпізнавання тексту (Tesseract) не знайдено — введіть дані вручну.")
        return
    try:
        doc.text = ocr.fix_ocr_text(ocr.ocr_pdf(doc.path) if ext in PDF_EXT else ocr.ocr_image(doc.path))
        doc.ocr_used = True
        doc.needs_ocr = not doc.text.strip()
    except Exception as e:
        doc.errors.append(f"Розпізнати текст з картинки не вдалося: {e}")


def read_document(path: str, use_ocr: bool = True) -> Document:
    ext = os.path.splitext(path)[1].lower()
    kind = ("pdf" if ext in PDF_EXT else "excel" if ext in XLSX_EXT | XLS_EXT
            else "image" if ext in IMAGE_EXT else "word" if ext in WORD_EXT else "unknown")
    doc = Document(path=path, kind=kind, sha256=_sha256(path))
    try:
        if ext in PDF_EXT:
            _read_pdf(doc)
        elif ext in XLSX_EXT:
            _read_xlsx(doc)
        elif ext in XLS_EXT:
            _read_xls(doc)
        elif ext in WORD_EXT:
            _read_docx(doc)
        elif ext in IMAGE_EXT:
            doc.needs_ocr = True
        else:
            doc.errors.append(f"Невідомий формат файлу: {ext}")
    except Exception as e:  # файл пошкоджений, Excel недоступний тощо
        doc.errors.append(f"Не вдалося прочитати файл: {e}")
    if doc.needs_ocr and use_ocr:
        _apply_ocr(doc, ext)
    doc.flat = _flatten(doc.text)
    return doc
