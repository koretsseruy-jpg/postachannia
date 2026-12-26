"""Розпізнавання тексту з картинок і сканів — Tesseract локально, без інтернету.

Шукає tesseract.exe: поруч із програмою (vendor\\tesseract), змінна OBRATKY_TESSERACT,
встановлений у користувача або в Program Files, PATH.
"""
import os
import shutil
import subprocess
import sys
import tempfile
from typing import List, Optional

LANGS = "ukr+eng"


def _candidates() -> List[str]:
    base = getattr(sys, "_MEIPASS", None) or os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    exe_dir = os.path.dirname(sys.executable) if getattr(sys, "frozen", False) else base
    out = [
        os.environ.get("OBRATKY_TESSERACT", ""),
        os.path.join(exe_dir, "tesseract", "tesseract.exe"),
        os.path.join(base, "vendor", "tesseract", "tesseract.exe"),
        os.path.join(os.environ.get("LOCALAPPDATA", ""), "Programs", "Tesseract-OCR", "tesseract.exe"),
        r"C:\Program Files\Tesseract-OCR\tesseract.exe",
        shutil.which("tesseract") or "",
    ]
    return [p for p in out if p]


def find_tesseract() -> Optional[str]:
    for p in _candidates():
        if os.path.isfile(p):
            return p
    return None


def available() -> bool:
    return find_tesseract() is not None


def _prepare(image_path: str, out_png: str) -> None:
    """Сірий, контраст, збільшення дрібних скріншотів — так Tesseract читає краще."""
    from PIL import Image, ImageOps
    img = Image.open(image_path)
    img = ImageOps.exif_transpose(img)
    img = img.convert("L")
    w, h = img.size
    if max(w, h) < 2400:
        k = 2400 / max(w, h)
        img = img.resize((int(w * k), int(h * k)), Image.LANCZOS)
    img = ImageOps.autocontrast(img, cutoff=1)
    img.save(out_png)


def _run(exe: str, png: str, psm: int) -> str:
    args = [exe, png, "stdout", "-l", LANGS, "--psm", str(psm)]
    tessdata = os.path.join(os.path.dirname(exe), "tessdata")
    if os.path.isdir(tessdata):
        args += ["--tessdata-dir", tessdata]
    flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    res = subprocess.run(args, capture_output=True, timeout=180, creationflags=flags)
    if res.returncode != 0:
        raise RuntimeError(res.stderr.decode("utf-8", "ignore")[:300])
    return res.stdout.decode("utf-8", "ignore")


def ocr_image(image_path: str, modes=(3, 6)) -> str:
    """Два проходи: 3 — автоматична розмітка сторінки, 6 — сторінка як один блок
    (краще тримає «підпис — число» в одному рядку в таблицях). Тексти склеюються."""
    exe = find_tesseract()
    if not exe:
        raise RuntimeError("Модуль розпізнавання тексту (Tesseract) не знайдено.")
    tmpdir = tempfile.mkdtemp(prefix="obratky_ocr_")
    try:
        png = os.path.join(tmpdir, "page.png")
        _prepare(image_path, png)
        return "\n\n".join(_run(exe, png, m) for m in modes)
    finally:
        shutil.rmtree(tmpdir, ignore_errors=True)


def fix_ocr_text(text: str) -> str:
    """Типові помилки OCR у документах: знак № читається як «Мо», «Ме», «Ne», «No»."""
    import re
    return re.sub(r"(?<![\wА-Яа-яІіЇїЄє])(?:Мо|Ме|Ne|No|N°|Nº)(?=\s*[0-9A-Za-zА-Яа-яІіЇїЄє:])", "№", text)


def ocr_pdf(pdf_path: str, max_pages: int = 5, dpi: int = 300) -> str:
    import fitz
    tmpdir = tempfile.mkdtemp(prefix="obratky_pdf_")
    try:
        parts = []
        with fitz.open(pdf_path) as pdf:
            for i, page in enumerate(pdf):
                if i >= max_pages:
                    break
                png = os.path.join(tmpdir, f"p{i}.png")
                page.get_pixmap(dpi=dpi).save(png)
                parts.append(ocr_image(png))
        return "\n".join(parts)
    finally:
        shutil.rmtree(tmpdir, ignore_errors=True)
