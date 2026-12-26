"""«Запущено все» → реєстр бухгалтерії → «Прийшло» на ТЕСТОВІЙ угоді 46492. Звіт: tests\\test_flow2.txt"""
import io
import os
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
from obratky import excel, service  # noqa: E402
from obratky.config import Settings  # noqa: E402
from obratky.crm import KeyCRM  # noqa: E402
from obratky.deals import DealIndex  # noqa: E402
from obratky.journal import Journal, today  # noqa: E402
from obratky.recognize import load_suppliers  # noqa: E402

out = io.open(os.path.join(HERE, "test_flow2.txt"), "w", encoding="utf-8")
p = lambda *a: (out.write(" ".join(str(x) for x in a) + "\n"), out.flush())
s = Settings()
s["user"] = "Тест (Claude)"
ctx = service.Context(s, Journal(s["journal_dir"]), DealIndex(), KeyCRM(s.api_key()), load_suppliers())
deal = ctx.deals.refresh_one(ctx.crm, "card:46492")
assert deal["title"].startswith("ТЕСТ")
p("1. запущено все:", service.complete_deal(ctx, deal, progress=lambda m: p("   ", m)) or "без зауважень")
st = ctx.journal.deal_state("card:46492")
p("   стан:", {k: st.get(k) for k in ("all_launched", "all_launched_at", "all_launched_by")})
items = [{"state": st, "records": ctx.journal.for_deal("card:46492")}]
os.makedirs(s["accounting_dir"], exist_ok=True)
path = excel.export_accounting(items, ctx.deals, os.path.join(s["accounting_dir"], "ТЕСТ реєстр.xlsx"))
p("2. реєстр:", path)
rec = ctx.journal.for_deal("card:46492")[0]
p("3. прийшло:", service.mark_arrived(ctx, rec, today()) or "без зауважень")
time.sleep(6)
d = ctx.deals.refresh_one(ctx.crm, "card:46492")
p("   CRM:", d["status"], "| Дата приходу:", d["fields"].get("arrival_date"))
out.close()
print("done")
