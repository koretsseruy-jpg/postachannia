# Pack dist\Postachannia into release zips under 30 MiB: part 1 = runnable program, parts 2.. = Tesseract OCR.
# Usage: python tools\pack_release.py release\<version>   (set VER below first)
"""Pack dist\\Obratky as: part 1 = runnable program (no Tesseract), parts 2.. = Tesseract OCR add-on.
Every zip has the root folder "Obratky" so all of them merge into one folder."""
import os
import shutil
import sys
import zipfile

SRC = r"C:\Users\007\Documents\ai\obratky\app\dist\Postachannia"
outdir = sys.argv[1]
LIMIT = 29.0 * 2**20
VER = "0.4.1"


def skip(rel):
    r = rel.replace("\\", "/").lower()
    parts = r.split("/")
    if parts[0] == "tesseract" and len(parts) == 2 and r.endswith(".exe") and parts[1] != "tesseract.exe":
        return True  # Tesseract training utilities
    if r.startswith("_internal/pil/_avif."):
        return True  # AVIF codec, not used (Pillow falls back gracefully)
    if r.startswith("_internal/tkinterdnd2/tkdnd/win-arm64/") or r.startswith("_internal/tkinterdnd2/tkdnd/win-x86/"):
        return True  # drag-and-drop libs for other CPUs
    if r.startswith("_internal/_tcl_data/tzdata/"):
        return True  # Tcl time zones: the app formats dates in Python, not with Tcl's clock
    if r.startswith("_internal/_tcl_data/encoding/") and r.endswith(".enc"):
        keep = {"ascii", "cp1250", "cp1251", "cp1252", "cp866", "koi8-u", "koi8-r", "iso8859-1", "iso8859-5",
                "iso8859-15", "cp437", "cp850"}
        return r.rsplit("/", 1)[1][:-4] not in keep   # only Latin/Cyrillic code pages
    return False


files = []
for root, _, fs in os.walk(SRC):
    for f in fs:
        rel = os.path.relpath(os.path.join(root, f), SRC)
        if not skip(rel):
            files.append(rel)

prog = [r for r in files if not r.lower().startswith("tesseract" + os.sep)]
ocr = [r for r in files if r.lower().startswith("tesseract" + os.sep)]

README = (
    "ПОСТАЧАННЯ {ver} — як встановити\r\n\r\n"
    "Частина 1 (Postachannia-{ver}-1-program.zip) — сама програма. Частини 2–{n} (…-ocr.zip) —\r\n"
    "розпізнавання фото і сканів; без них працюють PDF і Excel, а фото — ні.\r\n\r\n"
    "1. Розпакуйте частину 1 туди, де має лежати програма (наприклад, на Робочий стіл):\r\n"
    "   правою кнопкою по архіву -> «Видобути все…» -> вкажіть Робочий стіл.\r\n"
    "   З'явиться папка Postachannia.\r\n"
    "2. Частини 2–{n} розпакуйте В ТЕ САМЕ МІСЦЕ (той самий Робочий стіл, не всередину Postachannia).\r\n"
    "   Якщо Windows спитає про злиття папки Postachannia — «Так».\r\n"
    "   Перевірка: має з'явитися папка Postachannia\\tesseract з файлом tesseract.exe.\r\n"
    "3. Запускайте Postachannia\\Postachannia.exe. Якщо Windows покаже «Windows захистив ваш ПК» —\r\n"
    "   «Докладніше» -> «Виконати все одно».\r\n"
    "4. При першому запуску — Налаштування: ваше ім'я і ключ KeyCRM.\r\n"
)


def write(path, rels, extra=None):
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED, compresslevel=9) as z:
        if extra:
            for name, data in extra.items():
                z.writestr(name, data)
        for rel in rels:
            z.write(os.path.join(SRC, rel), "Postachannia/" + rel.replace(os.sep, "/"))
    return os.path.getsize(path)


if os.path.isdir(outdir):
    shutil.rmtree(outdir)
os.makedirs(outdir)

# Tesseract: first-fit decreasing by compressed size
tmp = os.path.join(outdir, "_probe.zip")
with zipfile.ZipFile(tmp, "w", zipfile.ZIP_DEFLATED, compresslevel=9) as z:
    for rel in ocr:
        z.write(os.path.join(SRC, rel), rel)
    sizes = {i.filename.replace("/", os.sep): i.compress_size + 300 for i in z.infolist()}
os.remove(tmp)
bins = []
for rel in sorted(ocr, key=lambda r: -sizes[r]):
    for b in bins:
        if b[0] + sizes[rel] <= LIMIT:
            b[0] += sizes[rel]
            b[1].append(rel)
            break
    else:
        bins.append([sizes[rel], [rel]])
n = 1 + len(bins)

size = write(os.path.join(outdir, f"Postachannia-{VER}-1-program.zip"), prog,
             {"ЯК ВСТАНОВИТИ.txt": README.format(ver=VER, n=n).encode("utf-8-sig")})
print(f"1-program: {len(prog)} files, {size / 2**20:.2f} MiB")
for k, (_, rels) in enumerate(bins, 2):
    size = write(os.path.join(outdir, f"Postachannia-{VER}-{k}-ocr.zip"), rels)
    print(f"{k}-ocr: {len(rels)} files, {size / 2**20:.2f} MiB, tesseract.exe here: {any(r.lower().endswith('tesseract.exe') for r in rels)}")
