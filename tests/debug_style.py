import os, shutil, sys
out = sys.argv[1]
appdata = os.path.join(out, "appdata")
os.makedirs(os.path.join(appdata, "Obratky"), exist_ok=True)
os.environ["APPDATA"] = appdata
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
from obratky.config import Settings
s = Settings(); s["user"] = "Тест"; s.save()
from obratky.ui import app as m
m.App.sync = lambda self: None
m.App._startup = lambda self: None
a = m.App()
a.root.update()
import tkinter.ttk as ttk
st = ttk.Style(a.root)
with open(os.path.join(out, "style.txt"), "w", encoding="utf-8") as f:
    f.write(f"theme {st.theme_use()}\n")
    for name in ("Title.TLabel", "Brand.TLabel", "Sidebar.TLabel", "Nav.Toolbutton", "TLabel"):
        f.write(f"{name}: font={st.lookup(name, 'font')} bg={st.lookup(name, 'background')} layout={'ok' if st.layout(name) else '-'}\n")
    f.write(f"p_title style={a.p_title.cget('style')} font_actual={a.p_title.cget('font')}\n")
a.root.destroy()
