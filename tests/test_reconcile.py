"""Звірка на штучному акті Термінуса (як 1С-акт: «Продаж (№ …)» і суми). Звіт: tests\\test_reconcile.txt"""
import io
import os
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
import openpyxl  # noqa: E402
from obratky import excel  # noqa: E402
from obratky.config import Settings  # noqa: E402
from obratky.journal import Journal  # noqa: E402

recs = [r for r in Journal(Settings()["journal_dir"]).all() if r.get("supplier") == "Термінус"
        and (r.get("launch_date") or "") >= "2026-10-01" and r.get("number")]
wb = openpyxl.Workbook()
ws = wb.active
ws.append(["Акт звірки взаєморозрахунків (зразок для тесту)"])
ws.append(["Дата", "Документ", "Дебет", "Кредит"])
for i, r in enumerate(recs):
    amount = r["sum_uah"] + (100 if i == 0 else 0)          # перший — з розбіжністю
    if i == 1:
        continue                                            # другого «немає в акті»
    ws.append([r["launch_date"], f"Продаж (ТІ-{r['number']} від {r['launch_date']})", amount, ""])
ws.append(["2026-11-14", "Продаж (ТІ-99999 від 14.11.2026)", 555.0, ""])   # немає в журналі
path = os.path.join(tempfile.gettempdir(), "obratky_test_act.xlsx")
wb.save(path)
res = excel.reconcile(path, "Термінус", recs, "2026-10-01", None)
with io.open(os.path.join(HERE, "test_reconcile.txt"), "w", encoding="utf-8") as f:
    f.write(f"записів Термінус з 01.10: {len(recs)}\n")
    f.write(f"збіг {len(res['ok'])}, розбіжність {len(res['diff'])}, немає в акті {len(res['missing'])}, "
            f"немає в журналі {len(res['extra'])}\n")
    f.write(f"розбіжність: {[(x['record']['number'], x['act_amounts']) for x in res['diff']]}\n")
    f.write(f"немає в акті: {[r['number'] for r in res['missing']]}\nнемає в журналі: {[x['number'] for x in res['extra']]}\n")
print("done")
