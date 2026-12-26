"""Фірмова зелена плоска тема Aneta (у стилі KeyCRM) на основі стандартної теми Tk «clam».

Раніше була тема Sun Valley (вигляд Windows 11): вона малює кожну кнопку, поле й рядок таблиці
напівпрозорими картинками, і на ПК з масштабом 150% кожне перемикання сторінки коштувало 0,4–0,6 с.
Плоска тема малює ті самі елементи лініями й заливками — у 5–8 разів швидше. Заокруглені блоки
(картки угод і обраток) малюються окремо на полотні — див. cards.py.
"""
import tkinter as tk
import tkinter.font as tkfont
from tkinter import ttk

from . import common as c

WHITE = "#ffffff"
HOVER = "#f1f5ec"
PRESSED = "#e3ecd9"
DISABLED_FG = "#a3ab9c"


def apply(root: tk.Tk) -> bool:
    st = ttk.Style(root)
    st.theme_use("clam")
    px = c.px
    _fonts(root)
    st.configure(".", background=WHITE, foreground=c.C_TEXT, font=c.FONT, bordercolor=c.C_LINE,
                 lightcolor=WHITE, darkcolor=WHITE, troughcolor=c.C_PAGE, focuscolor=c.C_ACCENT,
                 selectbackground=c.C_SELECT, selectforeground=c.C_TEXT, fieldbackground=WHITE,
                 insertcolor=c.C_TEXT, arrowcolor=c.C_MUTED, relief="flat")
    st.map(".", foreground=[("disabled", DISABLED_FG)])

    # ---- кнопки ----
    st.configure("TButton", background=WHITE, bordercolor="#cfd9c5", lightcolor=WHITE, darkcolor=WHITE,
                 padding=(px(12), px(5)), anchor="center", focusthickness=0, focuscolor=WHITE)
    st.map("TButton", background=[("disabled", WHITE), ("pressed", PRESSED), ("active", HOVER)],
           bordercolor=[("disabled", c.C_LINE), ("active", c.C_ACCENT)],
           lightcolor=[("pressed", PRESSED), ("active", HOVER)], darkcolor=[("pressed", PRESSED), ("active", HOVER)])
    st.configure("Accent.TButton", background=c.C_ACCENT, foreground=WHITE, bordercolor=c.C_ACCENT,
                 lightcolor=c.C_ACCENT, darkcolor=c.C_ACCENT, font=c.FONT_B, focuscolor=c.C_ACCENT)
    st.map("Accent.TButton", background=[("disabled", "#c3d2b3"), ("pressed", "#2f5213"), ("active", c.C_ACCENT_DARK)],
           foreground=[("disabled", WHITE)],
           bordercolor=[("disabled", "#c3d2b3"), ("active", c.C_ACCENT_DARK)],
           lightcolor=[("disabled", "#c3d2b3"), ("active", c.C_ACCENT_DARK)],
           darkcolor=[("disabled", "#c3d2b3"), ("active", c.C_ACCENT_DARK)])

    # ---- поля ----
    for name in ("TEntry", "TCombobox", "TSpinbox"):
        st.configure(name, fieldbackground=WHITE, bordercolor="#cfd9c5", lightcolor=WHITE, darkcolor=WHITE,
                     padding=(px(7), px(4)), arrowsize=px(13))
        st.map(name, bordercolor=[("focus", c.C_ACCENT)], lightcolor=[("focus", c.C_ACCENT)],
               fieldbackground=[("readonly", WHITE), ("disabled", c.C_PAGE)])
    st.map("TCombobox", selectbackground=[("readonly", WHITE)], selectforeground=[("readonly", c.C_TEXT)],
           background=[("active", HOVER), ("pressed", PRESSED)], arrowcolor=[("active", c.C_ACCENT)])
    root.option_add("*TCombobox*Listbox.font", c.FONT)
    root.option_add("*TCombobox*Listbox.selectBackground", c.C_SELECT)
    root.option_add("*TCombobox*Listbox.selectForeground", c.C_TEXT)

    # ---- прапорці: справжня галочка (clam малює хрестик, який читається як «ні») ----
    _check_images(root, st)
    # ---- перемикач-кнопки («Вносимо: запуск / перезамовлення / дозамовлення») ----
    st.configure("Seg.Toolbutton", background=WHITE, foreground=c.C_TEXT, bordercolor="#cfd9c5", lightcolor=WHITE,
                 darkcolor=WHITE, padding=(px(12), px(5)), font=c.FONT, anchor="center", relief="solid", borderwidth=1)
    st.map("Seg.Toolbutton", background=[("selected", c.C_ACCENT), ("active", HOVER)],
           foreground=[("selected", WHITE)], bordercolor=[("selected", c.C_ACCENT), ("active", c.C_ACCENT)],
           lightcolor=[("selected", c.C_ACCENT), ("active", HOVER)], darkcolor=[("selected", c.C_ACCENT), ("active", HOVER)])
    for name in ("TCheckbutton", "TRadiobutton"):
        st.configure(name, background=WHITE, indicatorbackground=WHITE, indicatorforeground=WHITE,
                     upperbordercolor="#b9c4b0", lowerbordercolor="#b9c4b0", indicatorsize=px(15),
                     indicatormargin=(0, 0, px(6), 0), focuscolor=WHITE)
        st.map(name, indicatorbackground=[("selected", c.C_ACCENT), ("active", HOVER)],
               upperbordercolor=[("selected", c.C_ACCENT), ("active", c.C_ACCENT)],
               lowerbordercolor=[("selected", c.C_ACCENT), ("active", c.C_ACCENT)],
               background=[("active", WHITE)])

    # ---- таблиці ----
    st.configure("Treeview", background=WHITE, fieldbackground=WHITE, foreground=c.C_TEXT, rowheight=px(26),
                 bordercolor=c.C_LINE, lightcolor=WHITE, darkcolor=WHITE, font=c.FONT)
    st.map("Treeview", background=[("selected", c.C_SELECT)], foreground=[("selected", c.C_TEXT)])
    st.configure("Treeview.Heading", background=c.C_HEAD_BG, foreground="#3d4a35", font=c.FONT_HEAD,
                 bordercolor=c.C_LINE, lightcolor=c.C_HEAD_BG, darkcolor=c.C_LINE, padding=(px(8), px(6)), relief="flat")
    st.map("Treeview.Heading", background=[("active", "#e6eedd")], lightcolor=[("active", "#e6eedd")])

    # ---- прокрутка ----
    for name in ("Vertical.TScrollbar", "Horizontal.TScrollbar"):
        st.configure(name, background="#d3dccb", troughcolor=WHITE, bordercolor=WHITE, lightcolor="#d3dccb",
                     darkcolor="#d3dccb", arrowcolor=c.C_MUTED, arrowsize=px(12), gripcount=0)
        st.map(name, background=[("active", "#b9c6ad")], lightcolor=[("active", "#b9c6ad")],
               darkcolor=[("active", "#b9c6ad")])

    # ---- вкладки ----
    st.configure("TNotebook", background=WHITE, bordercolor=c.C_LINE, lightcolor=WHITE, darkcolor=WHITE,
                 tabmargins=(0, 0, 0, 0))
    st.configure("TNotebook.Tab", background=c.C_PAGE, foreground=c.C_MUTED, bordercolor=c.C_LINE,
                 lightcolor=c.C_PAGE, darkcolor=c.C_PAGE, padding=(px(14), px(6)), font=c.FONT)
    st.map("TNotebook.Tab", background=[("selected", WHITE)], foreground=[("selected", c.C_TEXT)],
           lightcolor=[("selected", c.C_ACCENT)], expand=[("selected", (0, 0, 0, 0))])
    st.configure("TSeparator", background=c.C_LINE)

    # ---- сторінка, шапка, картки, підписи ----
    st.configure("TFrame", background=WHITE)
    st.configure("Card.TFrame", background=WHITE)
    st.configure("TLabel", background=WHITE, foreground=c.C_TEXT)
    st.configure("Page.TFrame", background=c.C_PAGE)
    st.configure("Page.TLabel", background=c.C_PAGE, foreground=c.C_MUTED, font=c.FONT_S)
    st.configure("PageB.TLabel", background=c.C_PAGE, foreground=c.C_TEXT, font=c.FONT_B)
    st.configure("Page.TCheckbutton", background=c.C_PAGE)
    st.map("Page.TCheckbutton", background=[("active", c.C_PAGE)])
    st.configure("Top.TFrame", background=WHITE)
    st.configure("Top.TLabel", background=WHITE)
    st.configure("Title.TLabel", background=WHITE, foreground=c.C_TEXT, font=c.FONT_T)
    st.configure("Sub.TLabel", background=WHITE, foreground=c.C_MUTED, font=c.FONT_S)
    st.configure("Muted.TLabel", foreground=c.C_MUTED, font=c.FONT_S)
    st.configure("Section.TLabel", foreground=c.C_TEXT, font=c.FONT_H)
    root.configure(background=c.C_PAGE)
    root.option_add("*Toplevel.background", WHITE)   # форми й діалоги — біле тло, а не сіре системне
    return True


def _check_images(root: tk.Tk, st: ttk.Style):
    """Квадратик із заокругленими кутами; увімкнено — зелений із білою галочкою."""
    try:
        from PIL import Image, ImageDraw, ImageTk
    except ImportError:
        return
    size, k = c.px(17), 4
    S = size * k

    def make(fill, border, tick):
        im = Image.new("RGBA", (S, S), (0, 0, 0, 0))
        d = ImageDraw.Draw(im)
        d.rounded_rectangle((k, k, S - k - 1, S - k - 1), radius=4 * k, fill=fill, outline=border, width=max(1, int(1.3 * k)))
        if tick:
            d.line([(0.26 * S, 0.53 * S), (0.43 * S, 0.70 * S), (0.75 * S, 0.33 * S)], fill=WHITE, width=int(0.12 * S),
                   joint="curve")
        return ImageTk.PhotoImage(im.resize((size, size), Image.LANCZOS), master=root)

    imgs = {"off": make(WHITE, "#aab6a0", False), "hover": make(HOVER, c.C_ACCENT, False),
            "on": make(c.C_ACCENT, c.C_ACCENT, True), "on_hover": make(c.C_ACCENT_DARK, c.C_ACCENT_DARK, True),
            "dis": make(c.C_PAGE, c.C_LINE, False)}
    root._aneta_checks = imgs   # не дати збирачу сміття видалити картинки
    try:
        st.element_create("Aneta.check", "image", imgs["off"], ("disabled", imgs["dis"]),
                          ("selected", "active", imgs["on_hover"]), ("selected", imgs["on"]), ("active", imgs["hover"]),
                          padding=(0, 0, c.px(7), 0), sticky="")
    except tk.TclError:
        return   # уже створено (повторний виклик)
    st.layout("TCheckbutton", [("Checkbutton.padding", {"sticky": "nswe", "children": [
        ("Aneta.check", {"side": "left", "sticky": ""}),
        ("Checkbutton.focus", {"side": "left", "sticky": "w", "children": [("Checkbutton.label", {"sticky": "nswe"})]})]})])


def _fonts(root: tk.Tk):
    """Більший і жирніший шрифт усюди."""
    for fname, spec in (("TkDefaultFont", c.FONT), ("TkTextFont", c.FONT), ("TkMenuFont", c.FONT),
                        ("TkHeadingFont", c.FONT_HEAD)):
        try:
            tkfont.nametofont(fname).configure(family=spec[0], size=spec[1], weight=spec[2] if len(spec) > 2 else "normal")
        except tk.TclError:
            pass
