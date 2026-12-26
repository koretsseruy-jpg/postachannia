"""Спільне для вікон: фонові задачі, дати, таблиці, кольори."""
import datetime
import os
import queue
import re
import subprocess
import threading
import tkinter as tk
from tkinter import ttk
from typing import Callable, List, Optional

# шрифти: більші й жирніші, щоб усе було добре видно
FONT = ("Segoe UI Semibold", 11)
FONT_B = ("Segoe UI", 11, "bold")
FONT_H = ("Segoe UI", 14, "bold")
FONT_T = ("Segoe UI", 20, "bold")      # заголовок сторінки
FONT_S = ("Segoe UI Semibold", 10)
FONT_HEAD = ("Segoe UI", 10, "bold")   # шапки таблиць
FONT_NAV = ("Segoe UI Semibold", 12)
FONT_ICON = ("Segoe MDL2 Assets", 14)

# фірмова гама Aneta (з іконки): оливково-зелений
C_ACCENT = "#4b7d22"
C_ACCENT_DARK = "#3a6418"
C_TEXT = "#1d2618"
C_MUTED = "#5d6955"
C_PAGE = "#eef2ea"          # тло сторінки під картками
C_LINE = "#dbe3d3"
C_HEAD_BG = "#f1f5ec"       # шапки таблиць
C_SELECT = "#dcebc9"        # виділений рядок
C_SIDEBAR = "#1d3012"       # бічне меню
C_SIDE_HOVER = "#28401b"
C_SIDE_SEL = "#36552a"
C_SIDE_TEXT = "#dbe6d1"
C_SIDE_MUTED = "#8fa385"
C_SIDE_MARK = "#a8d86e"
C_DROP_BG = "#f6f9f2"
C_DROP_HOVER = "#e7f1da"

C_RED = "#c42b1c"
C_GREEN = "#0f7b0f"
C_BLACK = "#1b1b1b"
C_MOUNTED_BG = "#fbe3d3"   # як коричнево-помаранчева заливка у звіті: змонтовано
C_WARN_BG = "#fff4ce"
C_WARN_FG = "#5c4400"

SCALE = 1.0   # масштаб екрана Windows (1.5 при 150%); розміри в пікселях множимо на нього


def init_scale(root: tk.Misc):
    global SCALE
    try:
        SCALE = max(1.0, root.winfo_fpixels("1i") / 96.0)
    except tk.TclError:
        SCALE = 1.0


def px(v: float) -> int:
    return int(round(v * SCALE))


def autowrap(label: tk.Widget, master: tk.Widget = None, pad: int = 0):
    """Переносити текст мітки по ширині контейнера, а не обрізати."""
    m = master or label.master

    def upd(e):
        w = e.width - pad
        if w > 80:
            label.configure(wraplength=w)
    m.bind("<Configure>", upd, add="+")


# Ctrl+V/C/X/A за будь-якої розкладки. Tk шукає <Control-v> за символом клавіші, а з українською
# розкладкою символ — «м», тож стандартні сполучення мовчать. Тут ловимо їх за фізичною клавішею
# (віртуальний код Windows однаковий для всіх розкладок). З англійською спрацьовує звичайна прив'язка
# Tk (вона точніша за <Control-KeyPress>), і цей обробник не викликається.
_EDIT_KEYCODES = {86: "<<Paste>>", 67: "<<Copy>>", 88: "<<Cut>>", 65: "<<SelectAll>>"}
_EDIT_CLASSES = ("TEntry", "Entry", "TCombobox", "TSpinbox", "Spinbox", "Text")


def _is_readonly(w) -> bool:
    try:
        if hasattr(w, "instate"):
            return bool(w.instate(["disabled"]) or w.instate(["readonly"]))
        return str(w.cget("state")) in ("disabled", "readonly")
    except tk.TclError:
        return False


def _ctrl_key(e):
    ev = _EDIT_KEYCODES.get(e.keycode)
    if not ev or (e.keysym.lower() in ("v", "c", "x") and ev != "<<SelectAll>>"):
        return None
    e.widget.event_generate(ev)
    return "break"


def _context_menu(e):
    w = e.widget
    ro = _is_readonly(w)
    m = tk.Menu(w, tearoff=0)
    m.add_command(label="Вирізати", command=lambda: w.event_generate("<<Cut>>"), state="disabled" if ro else "normal")
    m.add_command(label="Копіювати", command=lambda: w.event_generate("<<Copy>>"))
    m.add_command(label="Вставити", command=lambda: w.event_generate("<<Paste>>"), state="disabled" if ro else "normal")
    m.add_separator()
    m.add_command(label="Виділити все", command=lambda: w.event_generate("<<SelectAll>>"))
    try:
        w.focus_set()
        m.tk_popup(e.x_root, e.y_root)
    finally:
        m.grab_release()
    return "break"


def edit_support(root: tk.Misc):
    """Ctrl+V/C/X/A за будь-якої розкладки і меню «Вирізати/Копіювати/Вставити» на праву кнопку
    в усіх полях програми (прив'язка до класів віджетів — діє й у вікнах форм)."""
    for cls in _EDIT_CLASSES:
        root.bind_class(cls, "<Control-KeyPress>", _ctrl_key, add="+")
        root.bind_class(cls, "<Button-3>", _context_menu, add="+")


DATA_DIR =os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "data")
ICON_ICO = os.path.join(DATA_DIR, "icon.ico")
ICON_PNG = os.path.join(DATA_DIR, "icon.png")


class Worker:
    """Запускає довгі дії у фоні, а результат повертає в головний потік Tk."""

    def __init__(self, root: tk.Misc):
        self.root = root
        self.q: "queue.Queue" = queue.Queue()
        self._poll()

    def _poll(self):
        try:
            while True:
                fn, args = self.q.get_nowait()
                fn(*args)
        except queue.Empty:
            pass
        self.root.after(80, self._poll)

    def ui(self, fn: Callable, *args):
        """Викликати fn у головному потоці."""
        self.q.put((fn, args))

    def run(self, task: Callable, on_done: Optional[Callable] = None, on_error: Optional[Callable] = None,
            progress: Optional[Callable[[str], None]] = None):
        def prog(msg):
            if progress:
                self.ui(progress, msg)

        def body():
            try:
                res = task(prog)
            except Exception as e:  # показуємо людині, а не падаємо
                if on_error:
                    self.ui(on_error, e)
                return
            if on_done:
                self.ui(on_done, res)
        threading.Thread(target=body, daemon=True).start()


# ---------- дати ----------
def fmt_date(iso: Optional[str]) -> str:
    if not iso:
        return ""
    try:
        return datetime.date.fromisoformat(str(iso)[:10]).strftime("%d.%m.%Y")
    except ValueError:
        return str(iso)


BAD_DATE = "bad-date"


def try_date(text: str) -> Optional[str]:
    """Як parse_ui_date, але без винятку: порожньо → None, неправильна дата → BAD_DATE."""
    try:
        return parse_ui_date(text)
    except ValueError:
        return BAD_DATE


def parse_ui_date(text: str) -> Optional[str]:
    """«16.11.2026», «16.11.26», «16,11,2026», «16.11» → ISO. Порожньо → None. Помилка → ValueError."""
    t = (text or "").strip()
    if not t:
        return None
    m = re.fullmatch(r"(\d{1,2})[.,/ -](\d{1,2})(?:[.,/ -](\d{2,4}))?", t)
    if not m:
        m2 = re.fullmatch(r"(\d{4})-(\d{2})-(\d{2})", t)
        if m2:
            return datetime.date(int(m2.group(1)), int(m2.group(2)), int(m2.group(3))).isoformat()
        raise ValueError(f"Не розумію дату «{t}». Формат: 16.11.2026")
    d, mth, y = int(m.group(1)), int(m.group(2)), m.group(3)
    year = datetime.date.today().year if not y else (int(y) + 2000 if len(y) == 2 else int(y))
    return datetime.date(year, mth, d).isoformat()


def fmt_money(v) -> str:
    if v is None or v == "":
        return ""
    try:
        return f"{float(v):,.2f}".replace(",", " ").replace(".", ",")
    except (TypeError, ValueError):
        return str(v)


def days_since(iso: Optional[str]) -> Optional[int]:
    if not iso:
        return None
    try:
        return (datetime.date.today() - datetime.date.fromisoformat(str(iso)[:10])).days
    except ValueError:
        return None


def open_path(path: str):
    if path and os.path.exists(path):
        os.startfile(path)


def show_in_folder(path: str):
    if path and os.path.exists(path):
        subprocess.Popen(["explorer", "/select,", os.path.normpath(path)])


# ---------- таблиця ----------
class Table(ttk.Frame):
    """Treeview зі скролом, сортуванням за кліком на заголовок і кольоровими тегами."""

    def __init__(self, master, columns: List[tuple], height: int = 12, show_tree: bool = False,
                 flex_min: float = 0.55, **kw):
        super().__init__(master, **kw)
        self.columns = columns
        self.flex_min = flex_min   # до якої частки можна стискати довгі тексти, перш ніж з’явиться прокрутка
        ids = [c[0] for c in columns]
        self.tree = ttk.Treeview(self, columns=ids, show=("tree headings" if show_tree else "headings"),
                                 height=height, selectmode="extended")
        ysb = ttk.Scrollbar(self, orient="vertical", command=self.tree.yview)
        xsb = ttk.Scrollbar(self, orient="horizontal", command=self.tree.xview)
        self.tree.configure(yscrollcommand=ysb.set, xscrollcommand=xsb.set)
        self.tree.grid(row=0, column=0, sticky="nsew")
        ysb.grid(row=0, column=1, sticky="ns")
        xsb.grid(row=1, column=0, sticky="ew")
        self.rowconfigure(0, weight=1)
        self.columnconfigure(0, weight=1)
        if show_tree:
            self.tree.column("#0", width=px(28), stretch=False)
        self._base = {}
        for cid, title, width, *rest in columns:
            anchor = rest[0] if rest else "w"
            self._base[cid] = px(width)
            self.tree.heading(cid, text=title, command=lambda c=cid: self.sort_by(c))
            self.tree.column(cid, width=px(width), anchor=anchor)
        self._fit()
        self.tree.tag_configure("red", foreground=C_RED)
        self.tree.tag_configure("green", foreground=C_GREEN)
        self.tree.tag_configure("black", foreground=C_BLACK)
        self.tree.tag_configure("mounted", background=C_MOUNTED_BG)
        self.tree.tag_configure("group", font=FONT_B)
        self._sort = (None, False)

    def _autosize(self):
        """Ширина колонок — за вмістом (заголовок і більшість значень), довгі тексти — не ширші за задане."""
        self._pending = None
        import tkinter.font as tkfont
        if not hasattr(Table, "_fonts"):
            Table._fonts = (tkfont.Font(font=FONT), tkfont.Font(font=FONT_HEAD))
        f, hf = Table._fonts
        if not hasattr(Table, "_wcache"):
            Table._wcache = {}
        cache = Table._wcache

        def width_of(font, text):   # вимірювання тексту в Tk повільне (~0,3 мс) — запам’ятовуємо
            key = (id(font), text)
            if key not in cache:
                if len(cache) > 20000:
                    cache.clear()
                cache[key] = font.measure(text)
            return cache[key]

        items, groups = [], []
        for i in self.tree.get_children("")[:250]:
            (groups if "group" in self.tree.item(i, "tags") else items).append(i)
            items.extend(self.tree.get_children(i)[:20])
        rows = [self.tree.item(i, "values") for i in items]   # один запит на рядок, а не на кожну клітинку
        for k, (cid, title, width, *rest) in enumerate(self.columns):
            head = width_of(hf, title) + px(26)
            texts = sorted((str(r[k]) for r in rows if k < len(r)), key=len)
            if texts:
                # ширина ≈ довжина: міряємо лише кілька текстів біля 92-го перцентиля довжини
                p = min(len(texts) - 1, int(len(texts) * 0.92))
                content = max(width_of(f, t) for t in texts[max(0, p - 2):p + 3]) + px(26)
            else:
                content = 0
            # не вужче за заголовок, не ширше за задану ширину колонки
            self._base[cid] = max(head, min(content, px(width)))
        first = self.columns[0]
        if groups and first[2] < 150:   # підписи груп («Прострочено (12)») — у першій вузькій колонці, не обрізати
            bf = Table._fonts_b if hasattr(Table, "_fonts_b") else tkfont.Font(font=FONT_B)
            Table._fonts_b = bf
            need = max(width_of(bf, str(self.tree.set(g, first[0]))) for g in groups) + px(14)
            self._base[first[0]] = max(self._base[first[0]], need)
        self._fit()

    def _fit(self):
        """Дати, суми, номери, статуси — фіксованої ширини (не обрізаються). Розтягуються й стискаються
        (до 55%) лише довгі тексти (угода, клієнт, примітка); якщо й так не влазить — горизонтальна прокрутка."""
        flex = {c[0] for c in self.columns if c[2] >= 150}
        last = self.columns[-1][0]
        for cid, w in self._base.items():
            if cid in flex:
                self.tree.column(cid, width=w, stretch=True, minwidth=int(w * self.flex_min))
            else:
                self.tree.column(cid, width=w, stretch=(not flex and cid == last), minwidth=w)

    def clear(self):
        self.tree.delete(*self.tree.get_children())

    def add(self, iid: str, values: list, tags=(), parent: str = "", open_: bool = True):
        if not getattr(self, "_pending", None):
            self._pending = self.after_idle(self._autosize)
        return self.tree.insert(parent, "end", iid=iid, values=values, tags=tags, open=open_)

    def selected(self) -> List[str]:
        return list(self.tree.selection())

    def sort_by(self, col: str):
        rev = self._sort == (col, False)
        self._sort = (col, rev)
        for parent in [""] + list(self.tree.get_children("")):
            items = list(self.tree.get_children(parent))
            def key(i):
                v = self.tree.set(i, col)
                m = re.fullmatch(r"(\d{2})\.(\d{2})\.(\d{4})", v)
                if m:
                    return (0, f"{m.group(3)}{m.group(2)}{m.group(1)}")
                try:
                    return (0, float(v.replace(" ", "").replace(",", ".")))
                except ValueError:
                    return (1, v.lower())
            try:
                items.sort(key=key, reverse=rev)
            except TypeError:
                items.sort(key=lambda i: str(self.tree.set(i, col)), reverse=rev)
            for n, i in enumerate(items):
                self.tree.move(i, parent, n)


def _round_pts(x0, y0, x1, y1, r):
    """Точки заокругленого прямокутника для create_polygon(smooth=True)."""
    return [x0 + r, y0, x1 - r, y0, x1, y0, x1, y0 + r, x1, y1 - r, x1, y1, x1 - r, y1,
            x0 + r, y1, x0, y1, x0, y1 - r, x0, y0 + r, x0, y0]


class DropZone(tk.Canvas):
    """Зона для перетягування файлів: пунктирна рамка, підказка, підсвічування під курсором."""

    def __init__(self, master, on_click: Callable, height: int = 120):
        super().__init__(master, height=px(height), highlightthickness=0, bd=0, bg="#ffffff", cursor="hand2")
        self.enabled = False
        self._hover = False
        self.title = None   # інший заголовок (наприклад, для перезамовлення)
        self.bind("<Configure>", lambda e: self.redraw())
        self.bind("<Enter>", lambda e: self._set_hover(True))
        self.bind("<Leave>", lambda e: self._set_hover(False))
        self.bind("<Button-1>", lambda e: on_click())

    def _set_hover(self, on: bool):
        self._hover = on
        self.redraw()

    def set_enabled(self, on: bool):
        self.enabled = on
        self.redraw()

    def redraw(self):
        self.delete("all")
        w, h = self.winfo_width(), self.winfo_height()
        if w < 10:
            return
        active = self.enabled and self._hover
        line = C_ACCENT if self.enabled else "#b9c4b0"
        r, x0, y0, x1, y1 = px(10), 3, 3, w - 3, h - 3
        fill = C_DROP_HOVER if active else C_DROP_BG
        self.create_polygon(_round_pts(x0, y0, x1, y1, r), smooth=True, fill=fill, outline="")
        for args in ((x0, y0, x0 + 2 * r, y0 + 2 * r, 90), (x1 - 2 * r, y0, x1, y0 + 2 * r, 0),
                     (x0, y1 - 2 * r, x0 + 2 * r, y1, 180), (x1 - 2 * r, y1 - 2 * r, x1, y1, 270)):
            self.create_arc(*args[:4], start=args[4], extent=90, style="arc", outline=line, width=2, dash=(6, 4))
        for a in ((x0 + r, y0, x1 - r, y0), (x0 + r, y1, x1 - r, y1), (x0, y0 + r, x0, y1 - r), (x1, y0 + r, x1, y1 - r)):
            self.create_line(*a, fill=line, width=2, dash=(6, 4))
        color = C_ACCENT if self.enabled else "#98a48f"
        if h < px(100):   # низька зона: значок ліворуч від заголовка, два рядки тексту
            t = self.create_text(w / 2 + px(14), h / 2 - px(10), text=self.title or "Перетягніть сюди файли обраток",
                                 font=("Segoe UI", 13, "bold"), fill=color)
            self.create_text(self.bbox(t)[0] - px(16), h / 2 - px(10), text="", font=("Segoe MDL2 Assets", 16), fill=color)
            self.create_text(w / 2, h / 2 + px(13), text="PDF, Excel, фото чи скріншот · або натисніть, щоб обрати",
                             font=FONT_S, fill=C_MUTED)
            return
        self.create_text(w / 2, h / 2 - px(22), text="", font=("Segoe MDL2 Assets", 18), fill=color)
        self.create_text(w / 2, h / 2 + px(4), text="Перетягніть сюди файли обраток", font=("Segoe UI", 13, "bold"), fill=color)
        self.create_text(w / 2, h / 2 + px(24), text="PDF, Excel, фото чи скріншот · або натисніть, щоб обрати",
                         font=FONT_S, fill=C_MUTED)


def card(master, padding=20) -> ttk.Frame:
    return ttk.Frame(master, style="Card.TFrame", padding=padding)


def labeled(master, text: str, row: int, widget: tk.Widget, hint: str = "", col: int = 0):
    ttk.Label(master, text=text).grid(row=row, column=col, sticky="w", padx=(0, 8), pady=3)
    widget.grid(row=row, column=col + 1, sticky="ew", pady=3)
    if hint:
        ttk.Label(master, text=hint, foreground=C_MUTED, font=FONT_S).grid(row=row, column=col + 2, sticky="w", padx=(8, 0))
    return widget


def ask(parent, title: str, text: str, buttons=("Так", "Скасувати")) -> Optional[str]:
    """Простий діалог з кнопками; повертає текст натиснутої кнопки або None."""
    win = tk.Toplevel(parent)
    win.title(title)
    win.transient(parent)
    win.grab_set()
    win.resizable(False, False)
    res = {"v": None}
    ttk.Label(win, text=text, wraplength=px(440), justify="left").pack(padx=px(16), pady=(px(14), px(10)), anchor="w")
    bar = ttk.Frame(win)
    bar.pack(padx=18, pady=(0, 14), anchor="e")
    for i, b in enumerate(buttons):
        def pick(v=b):
            res["v"] = v
            win.destroy()
        ttk.Button(bar, text=b, command=pick, style=("Accent.TButton" if i == 0 else "TButton")).pack(side="left", padx=4)
    win.bind("<Escape>", lambda e: win.destroy())
    win.wait_window()
    return res["v"]


def info(parent, title: str, text: str):
    ask(parent, title, text, buttons=("OK",))
