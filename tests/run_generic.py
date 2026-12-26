"""Перевірка загальних правил: розпізнавання без довідника постачальників (як для нового заводу)."""
import io
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
from obratky.recognize import recognize_file  # noqa: E402

SAMPLES = os.path.join(os.path.dirname(os.path.dirname(HERE)), "приклади")
expected = json.load(io.open(os.path.join(HERE, "expected.json"), encoding="utf-8"))["files"]
lines, n_num, n_sum, total = [], 0, 0, 0
for name, exp in expected.items():
    if exp.get("ocr"):
        continue
    total += 1
    r = recognize_file(os.path.join(SAMPLES, name), suppliers=[])
    ok_n = r.number.value == exp["number"]
    ok_s = r.sum_uah.value is not None and abs(r.sum_uah.value - exp["sum_uah"]) < 0.01
    n_num += ok_n
    n_sum += ok_s
    lines.append(f"{'+' if ok_n else '-'}{'+' if ok_s else '-'} {name}: № {r.number.value} ({r.number.how}); "
                 f"сума {r.sum_uah.value} ({r.sum_uah.how})")
lines.insert(0, f"Без довідника: № {n_num}/{total}, сума {n_sum}/{total}")
io.open(os.path.join(HERE, "results_generic.txt"), "w", encoding="utf-8").write("\n".join(lines) + "\n")
print(lines[0].encode("ascii", "replace").decode())
