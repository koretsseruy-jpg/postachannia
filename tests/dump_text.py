"""Зберігає текст, який програма бачить у файлі (з OCR), у tests\\text\\<файл>.txt — для налаштування правил."""
import io
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
from obratky.reader import read_document  # noqa: E402

out = os.path.join(HERE, "text")
os.makedirs(out, exist_ok=True)
for path in sys.argv[1:]:
    d = read_document(path)
    io.open(os.path.join(out, os.path.basename(path) + ".txt"), "w", encoding="utf-8").write(
        f"kind={d.kind} ocr={d.ocr_used} errors={d.errors}\n{d.text}")
print("ok")
