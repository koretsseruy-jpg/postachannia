"""Які значення поля «Виробник» є в KeyCRM (зібрано з локальної копії угод) і як вони відповідають назвам у звіті."""
import collections
import io
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
from obratky.deals import DealIndex  # noqa: E402
from obratky.recognize import load_suppliers  # noqa: E402

idx = DealIndex()
cnt = collections.Counter()
for d in idx.deals.values():
    for v in (d["fields"] or {}).get("maker") or []:
        cnt[v] += 1
out = io.open(os.path.join(HERE, "crm_makers.txt"), "w", encoding="utf-8")
out.write(f"Значень «Виробник» у CRM: {len(cnt)}\n")
for v, n in cnt.most_common():
    out.write(f"{n:5d}  {v}\n")
out.write("\nПостачальники зі звіту → значення CRM:\n")
for s in load_suppliers():
    out.write(f"  {s['name']} → {s.get('crm')}\n")
out.close()
json.dump(sorted(cnt), io.open(os.path.join(HERE, "crm_makers.json"), "w", encoding="utf-8"), ensure_ascii=False)
print(len(cnt))
