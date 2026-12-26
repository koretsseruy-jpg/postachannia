"""Знімок форми перевірки обратки (без збереження)."""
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
from obratky.config import Settings  # noqa: E402

s = Settings()
s["user"] = "Тест (Claude)"
s.save()
from obratky.recognize import recognize_file  # noqa: E402
from obratky.ui import app as appmod  # noqa: E402
from obratky.ui.forms import ObratkaForm  # noqa: E402

appmod.App.sync = lambda self: None
a = appmod.App()
errors = []
a.root.report_callback_exception = lambda e, v, tb: errors.append(f"{e.__name__}: {v}")


def pump(sec):
    end = time.time() + sec
    while time.time() < end:
        a.root.update()
        time.sleep(0.03)


pump(1.0)
for w in a.root.winfo_children():
    if w.winfo_class() == "Toplevel":
        w.destroy()
deal = a.ctx.deals.get("card:46492")
samples = os.path.join(os.path.dirname(os.path.dirname(HERE)), "приклади")
for i, name in enumerate(["Замовлення покупця № НФ-5641 Солодюк.pdf", "скрін Роллотекс Д-00001534.jpg"]):
    path = os.path.join(samples, name)
    f = ObratkaForm(a, deal, path, recognize_file(path, a.ctx.suppliers))
    f.attributes("-topmost", True)   # щоб на знімок не потрапили інші вікна
    f.lift()
    pump(1.5)
    x, y, w, h = f.winfo_rootx(), f.winfo_rooty(), f.winfo_width(), f.winfo_height()
    ImageGrab.grab(bbox=(x, y, x + w, y + h)).save(os.path.join(out, f"form{i}.png"))
    f.grab_release()
    f.destroy()
with open(os.path.join(out, "errors.txt"), "w", encoding="utf-8") as fh:
    fh.write("\n".join(errors) or "no errors")
a.root.destroy()
print("ok")
