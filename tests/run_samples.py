"""Проганяє розпізнавання на всіх прикладах і звіряє зі звітом постачання.

python tests\\run_samples.py            — усі приклади з ..\\приклади
python tests\\run_samples.py <файл>     — один файл
Результат: tests\\results.md (таблиця) і tests\\results.json.
"""
import io
import json
import os
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
APP = os.path.dirname(HERE)
sys.path.insert(0, APP)

from obratky.recognize import load_suppliers, recognize_file  # noqa: E402

SAMPLES = os.path.join(os.path.dirname(APP), "приклади")


def fmt_money(v):
    return "—" if v is None else f"{v:,.2f}".replace(",", " ").replace(".", ",")


def main(argv):
    with open(os.path.join(HERE, "expected.json"), encoding="utf-8") as f:
        expected = json.load(f)["files"]
    files = argv[1:] or [os.path.join(SAMPLES, n) for n in sorted(os.listdir(SAMPLES))
                         if not n.startswith("Звіт постачання")]
    suppliers = load_suppliers()
    rows, results = [], []
    seen_hash, seen_key = {}, {}
    ok_all = ok_ocr_total = 0
    for path in files:
        name = os.path.basename(path)
        t0 = time.time()
        r = recognize_file(path, suppliers)
        dt = time.time() - t0
        exp = expected.get(name, {})
        # дублікати: той самий файл або той самий постачальник + №
        dup = ""
        if r.sha256 in seen_hash:
            dup = f"той самий файл, що «{seen_hash[r.sha256]}»"
        key = (r.supplier.value, r.number.value)
        if not dup and all(key) and key in seen_key:
            dup = f"той самий постачальник і №, що «{seen_key[key]}»"
        seen_hash.setdefault(r.sha256, name)
        if all(key):
            seen_key.setdefault(key, name)

        checks = {}
        for k in ("supplier", "number", "sum_uah"):
            if k in exp:
                got = getattr(r, k).value
                checks[k] = (abs((got or 0) - exp[k]) < 0.01) if k == "sum_uah" and got is not None else got == exp[k]
        all_ok = bool(checks) and all(checks.values())
        if exp.get("ocr"):
            ok_ocr_total += all_ok
        elif all_ok:
            ok_all += 1
        mark = lambda k: ("✅" if checks.get(k) else "❌") if k in checks else ""
        cur = f"{fmt_money(r.sum_foreign)} {r.currency} × {r.rate}" if r.sum_foreign else (f"курс {r.rate}" if r.rate else "")
        rows.append(
            f"| {name} | {r.kind}{' (OCR)' if r.needs_ocr else ''} | {r.supplier.value or '—'} {mark('supplier')} | "
            f"{r.doc_type.value or '—'} | {r.number.value or '—'} {mark('number')} | "
            f"{fmt_money(r.sum_uah.value)} {mark('sum_uah')} | {cur} | "
            f"{r.date.value.strftime('%d.%m.%Y') if r.date.value else '—'} | "
            f"{'; '.join(([dup] if dup else []) + r.warnings)} | {dt:.1f} с |")
        d = r.to_dict()
        d["duplicate"] = dup
        d["checks"] = checks
        results.append(d)

    text_files = sum(1 for n in files if not expected.get(os.path.basename(n), {}).get("ocr"))
    image_files = len(files) - text_files
    head = [
        "# Розпізнавання прикладів обраток",
        "",
        f"Текстові файли (PDF, Excel): **{ok_all} з {text_files}** — постачальник, № і сума збіглися зі звітом постачання.",
        f"Скріншоти й фото (OCR): **{ok_ocr_total} з {image_files}**.",
        "",
        "✅ — збігається зі звітом, ❌ — ні. «Звідки взято» для кожного поля — у results.json.",
        "",
        "| Файл | Формат | Постачальник | Документ | № | Сума, грн | Валюта | Дата | Примітки | Час |",
        "|---|---|---|---|---|---|---|---|---|---|",
    ]
    with io.open(os.path.join(HERE, "results.md"), "w", encoding="utf-8") as f:
        f.write("\n".join(head + rows) + "\n")
    with io.open(os.path.join(HERE, "results.json"), "w", encoding="utf-8") as f:
        json.dump(results, f, ensure_ascii=False, indent=1, default=str)
    print(f"text OK {ok_all}/{text_files}; images OK {ok_ocr_total}/{image_files}; see tests/results.md")


if __name__ == "__main__":
    main(sys.argv)
