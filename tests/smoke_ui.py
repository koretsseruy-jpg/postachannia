"""Перевірка вікна без участі людини: відкриває кожну сторінку, показує тестову угоду, нові форми,
робить знімки екрана в папку, вказану першим аргументом.

Налаштування — в окремій тестовій папці APPDATA, журнал — КОПІЯ тестового журналу в тій самій папці
(тест записує напрямок, позиції без обратки, креслення — у копію, справжній журнал не змінюється).
Змінні: SMOKE_GEOMETRY (типово 1900x1000+0+0), SMOKE_USER (типово «Тест (Claude)»)."""
import os
import shutil
import sys
import time

out = sys.argv[1]
appdata = os.path.join(out, "appdata")
os.makedirs(os.path.join(appdata, "Obratky"), exist_ok=True)
real = os.path.join(os.environ["APPDATA"], "Obratky")
for n in ("deals.json", "crm_meta.json"):
    if os.path.isfile(os.path.join(real, n)):
        shutil.copy2(os.path.join(real, n), os.path.join(appdata, "Obratky", n))
os.environ["APPDATA"] = appdata

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
from PIL import ImageGrab  # noqa: E402
from obratky.config import DEFAULTS, Settings  # noqa: E402

journal_copy = os.path.join(out, "journal")
if not os.path.isdir(journal_copy) and os.path.isdir(DEFAULTS["journal_dir"]):
    shutil.copytree(DEFAULTS["journal_dir"], journal_copy)
s = Settings()
s["user"] = os.environ.get("SMOKE_USER", "Тест (Claude)")
s["journal_dir"] = journal_copy
s["files_root"] = os.path.join(out, "files")
s["accounting_dir"] = os.path.join(out, "acc")
s.save()

from obratky import service  # noqa: E402
from obratky.tracker import Tracker  # noqa: E402
from obratky.ui import app as appmod  # noqa: E402
from obratky.ui.forms import ItemForm  # noqa: E402
from obratky.ui.tracker_tab import TrackerForm  # noqa: E402

appmod.App.sync = lambda self: self.set_status("(синхронізацію вимкнено в тесті)")
a = appmod.App()
a.root.state("normal")
a.root.geometry(os.environ.get("SMOKE_GEOMETRY", "1900x1000+0+0"))
a.root.attributes("-topmost", True)   # щоб на знімок не потрапили інші вікна
a.root.lift()
errors = []
a.root.report_callback_exception = lambda e, v, tb: errors.append(f"{e.__name__}: {v}")


def pump(sec=0.6):
    end = time.time() + sec
    while time.time() < end:
        a.root.update()
        time.sleep(0.03)


def grab(w, name):
    pump(0.8)
    x, y = w.winfo_rootx(), w.winfo_rooty()
    ImageGrab.grab(bbox=(x, y, x + w.winfo_width(), y + w.winfo_height())).save(os.path.join(out, name + ".png"))


def shot(name):
    grab(a.root, name)


def close_toplevels():
    for w in a.root.winfo_children():
        if w.winfo_class() == "Toplevel":
            try:
                w.grab_release()
            except Exception:
                pass
            w.destroy()


pump(1.2)
close_toplevels()
shot("0_waiting")
d = a.ctx.deals.get("card:46492")
if d:
    ctx = a.ctx
    if not os.environ.get("SMOKE_NO_WRITE"):
        service.set_direction(ctx, d, os.environ.get("SMOKE_DIRECTION", "Скло"))
        service.save_item(ctx, d, {"kind": "no_doc", "supplier": "Епіцентр", "product_type": "Відлив", "qty": "2 шт",
                                   "sum_uah": 1250.0, "price_source": "ціна з сайту — орієнтовно", "doc_type": "без обратки",
                                   "arrival_date": "2026-11-18", "status": "прийнято", "number": ""})
        service.save_item(ctx, d, {"kind": "stock", "supplier": "Склад", "product_type": "Підвіконня", "qty": "1 шт",
                                   "sum_uah": None, "price_source": "зі складу", "doc_type": "зі складу",
                                   "arrival_date": "2026-11-18", "status": "прийнято", "number": ""})
        t = Tracker(ctx.journal.folder, "drawings")
        t.save(t.new(ctx.user, deal_key=d["key"], deal_title=d["title"], what="Душова 3 скла", who="Валерія",
                     where="Свій кресляр"), ctx.user, "тест")
        t2 = Tracker(ctx.journal.folder, "templates")
        it = t2.new(ctx.user, deal_key=d["key"], deal_title=d["title"], what="Сходи на 2 поверх", who="Монтажник Петро",
                    visit_date="2026-11-10")
        t2.save(it, ctx.user, "тест")
    a.journal_changed()
    a.launch.v_q.set("тест обратки")
    pump(1.0)
    a.launch.show_deal(d)
shot("1_launch")
if d and a.launch.recs_list.items:
    a.launch.recs_list._click(a.launch.recs_list.items[0]["id"])
    shot("1b_expanded")
if d:
    a.launch.v_otype.set("перезамовлення")
    a.launch.v_fault.set("монтажники")
    a.launch._order_changed()
    shot("1c_reorder")
    a.launch._reset_order()
for key, name in [("journal", "2_journal"), ("arrivals", "3_arrivals"), ("notlaunched", "4_notlaunched"),
                  ("reorders", "4b_reorders"),
                  ("drawings", "5_drawings"), ("templates", "6_templates"), ("accounting", "7_accounting"),
                  ("reconcile", "8_reconcile"), ("settings", "9_settings")]:
    a.show(key)
    pump(1.0)
    shot(name)
nb = [w for w in a.settings_tab.winfo_children() if w.winfo_class() == "TNotebook"][0]
nb.select(1)
shot("9b_settings_team")
nb.select(2)
shot("9c_settings_misc")
a.show("launch")
pump(0.5)
f = ItemForm(a, d, "no_doc")
f.attributes("-topmost", True)
grab(f, "f1_nodoc")
close_toplevels()
f = ItemForm(a, d, "stock")
f.attributes("-topmost", True)
grab(f, "f2_stock")
close_toplevels()
f = TrackerForm(a, "templates", deal=d)
f.attributes("-topmost", True)
grab(f, "f3_template")
close_toplevels()
with open(os.path.join(out, "errors.txt"), "w", encoding="utf-8") as fh:
    fh.write("\n".join(errors) or "no errors")
a.root.destroy()
print("ok", len(errors), errors[:5])
