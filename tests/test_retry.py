"""Повтор запису в CRM для запису журналу (лише тестова угода 46492)."""
import io
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
from obratky.config import Settings  # noqa: E402
from obratky.crm import KeyCRM  # noqa: E402
from obratky.deals import DealIndex  # noqa: E402
from obratky.journal import Journal  # noqa: E402
from obratky.recognize import load_suppliers  # noqa: E402
from obratky import service  # noqa: E402

s = Settings()
s["user"] = "Тест (Claude)"
ctx = service.Context(s, Journal(s["journal_dir"]), DealIndex(), KeyCRM(s.api_key()), load_suppliers())
out = io.open(os.path.join(HERE, "test_retry.txt"), "w", encoding="utf-8")
for rec in ctx.journal.all():
    if rec.get("deal_key") != "card:46492" or (rec.get("crm") or {}).get("ok"):
        continue
    rec = service.push_to_crm(ctx, rec, progress=lambda m: out.write("  " + m + "\n"))
    out.write(f"{rec['id']}: {rec['crm']}\n")
d = ctx.deals.refresh_one(ctx.crm, "card:46492")
out.write(f"поля: {d['fields']}\n")
out.close()
print("done")
