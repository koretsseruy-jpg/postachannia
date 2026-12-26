"""Наскрізна перевірка «Зберегти» на ТЕСТОВІЙ угоді 46492 (лише вона!).
Журнал і файли — у тестовій папці. Пише звіт у tests\\test_service.txt."""
import io
import os
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
from obratky.config import Settings  # noqa: E402
from obratky.crm import KeyCRM  # noqa: E402
from obratky.deals import DealIndex  # noqa: E402
from obratky.journal import Journal  # noqa: E402
from obratky.recognize import load_suppliers, recognize_file  # noqa: E402
from obratky import service  # noqa: E402

TEST_DEAL = "card:46492"
log = io.open(os.path.join(HERE, "test_service.txt"), "w", encoding="utf-8")


def p(*a):
    log.write(" ".join(str(x) for x in a) + "\n")
    log.flush()


s = Settings()
s["user"] = "Тест (Claude)"
crm = KeyCRM(s.api_key())
deals = DealIndex()
t0 = time.time()
n = deals.sync(crm, s["pipelines"], s["sync_days"], progress=lambda m: p("  sync:", m))
p(f"sync: {n} угод за {time.time() - t0:.0f} с; усього в копії {len(deals.deals)}")
p("чекають запуску:", len(deals.waiting_launch()))
p("пошук «Тест Обратки»:", [d["key"] for d in deals.search("тест обратки")][:5])
deal = deals.refresh_one(crm, TEST_DEAL)
p("тестова угода:", deal["title"], "|", deal["status"], "|", deal["fields"])
assert deal["title"].startswith("ТЕСТ"), "не тестова угода!"

journal = Journal(s["journal_dir"])
ctx = service.Context(s, journal, deals, crm, load_suppliers())
sample = os.path.join(os.path.dirname(os.path.dirname(HERE)), "приклади", "Замовлення покупця № ТІ-35860 Солтисюк.xlsx")
r = recognize_file(sample, ctx.suppliers)
p("розпізнано:", r.supplier.value, r.number.value, r.sum_uah.value)
dups = journal.duplicates(r.supplier.value, r.number.value, r.sha256)
p("дублі в журналі:", len(dups))
values = {"supplier": r.supplier.value, "product_type": r.product_type or "", "number": r.number.value,
          "number_full": r.number_full or "", "doc_type": r.doc_type.value or "", "sum_uah": r.sum_uah.value,
          "ready_date": "2026-11-24", "note": "тест програми"}
rec = service.save_obratka(ctx, deal, values, [{"path": sample, "sha256": r.sha256, "name": os.path.basename(sample)}],
                           progress=lambda m: p("  save:", m))
p("запис:", rec["id"], "| crm:", rec["crm"])
p("файл на сервері:", rec["files"][0]["server_path"])
files = crm.card_files(46492)
p("файли картки в CRM:", [f.get("original_file_name") or (f.get("file") or {}).get("original_file_name") for f in files])
deal = deals.refresh_one(crm, TEST_DEAL)
p("поля після:", deal["fields"])
log.close()
print("done")
