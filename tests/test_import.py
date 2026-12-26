"""Перенесення звіту постачання в ТЕСТОВИЙ журнал + замір швидкості читання журналу."""
import io
import os
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
from obratky import excel  # noqa: E402
from obratky.config import Settings  # noqa: E402
from obratky.deals import DealIndex  # noqa: E402
from obratky.journal import Journal, record_color  # noqa: E402
from obratky.recognize import load_suppliers  # noqa: E402

s = Settings()
j = Journal(s["journal_dir"])
report = os.path.join(os.path.dirname(os.path.dirname(HERE)), "приклади", "Звіт постачання 2026-11-16.xlsx")
out = io.open(os.path.join(HERE, "test_import.txt"), "w", encoding="utf-8")
t0 = time.time()
st = excel.import_report(report, j, DealIndex(), [x["name"] for x in load_suppliers()], "перенесення (тест)",
                         progress=lambda m: out.write("  " + m + "\n"))
out.write(f"stats {st} за {time.time() - t0:.0f} с\n")
t0 = time.time()
recs = Journal(s["journal_dir"]).all()
out.write(f"читання журналу: {len(recs)} записів за {time.time() - t0:.1f} с\n")
from collections import Counter  # noqa: E402
out.write(f"кольори: {Counter(record_color(r) for r in recs)}\n")
out.write(f"постачальники поза довідником: {sorted({r['supplier'] for r in recs} - {x['name'] for x in load_suppliers()})}\n")
out.write(f"без №: {sum(1 for r in recs if not r.get('number'))}, без суми: {sum(1 for r in recs if r.get('sum_uah') is None)}\n")
t0 = time.time()
excel.export_journal(recs, DealIndex(), os.path.join(os.environ.get("TEMP", "."), "obratky_export_test.xlsx"))
out.write(f"експорт в Excel: {time.time() - t0:.1f} с\n")
out.close()
print("done")
