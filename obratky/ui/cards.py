"""Список блоків (карток) на полотні: заокруглені, з наведенням, виділенням і розгортанням.

Малюється лініями й текстом на одному tk.Canvas — сотня блоків перемальовується за кілька мілісекунд
(на відміну від таблиць і віджетів теми). Блок:
    {"id", "title", "sub", "right", "right_sub", "stripe" (колір смужки або None),
     "details": [(підпис, значення), …], "actions": [(напис, функція), …]}
Клік — виділити (і розгорнути, якщо expand_on_click); подвійний клік — on_double(id).
"""
import tkinter as tk
from typing import Callable, Dict, List, Optional

from . import common as c

BG = c.C_PAGE
CARD = "#ffffff"
CARD_HOVER = "#f7faf3"
CARD_SEL = "#f1f7ea"
BORDER = c.C_LINE
BORDER_SEL = c.C_ACCENT


class CardList(tk.Frame):
    def __init__(self, master, on_select: Optional[Callable[[str], None]] = None,
                 on_double: Optional[Callable[[str], None]] = None, expand_on_click: bool = False,
                 empty_text: str = "", bg: str = BG):
        super().__init__(master, bg=bg, highlightthickness=0, bd=0)
        self.on_select, self.on_double, self.expand_on_click = on_select, on_double, expand_on_click
        self.empty_text = empty_text
        self.cv = tk.Canvas(self, bg=bg, highlightthickness=0, bd=0)
        self.sb = tk.Scrollbar(self, orient="vertical", command=self.cv.yview, width=c.px(12))
        self.cv.configure(yscrollcommand=self._on_scroll)
        self.cv.pack(side="left", fill="both", expand=True)
        self.items: List[dict] = []
        self.selected: Optional[str] = None
        self.expanded = set()
        self._bg: Dict[str, int] = {}
        self._width = 0
        self._pending = None
        self.cv.bind("<Configure>", self._on_configure)
        self.cv.bind("<Enter>", lambda e: self.cv.bind_all("<MouseWheel>", self._wheel))
        self.cv.bind("<Leave>", lambda e: self.cv.unbind_all("<MouseWheel>"))

    # ---------- дані ----------
    def set_items(self, items: List[dict], keep_scroll: bool = False):
        top = self.cv.yview()[0] if keep_scroll else 0.0
        self.items = items
        ids = {it["id"] for it in items}
        self.expanded &= ids
        if self.selected not in ids:
            self.selected = None
        self.redraw()
        self.cv.yview_moveto(top)

    def select(self, item_id: Optional[str], notify: bool = False):
        self.selected = item_id
        self._paint_all()
        if item_id:
            self.see(item_id)
        if notify and item_id and self.on_select:
            self.on_select(item_id)

    def see(self, item_id: str):
        bb = self.cv.bbox(f"c{self._index(item_id)}")
        total = self.cv.bbox("all")
        if not bb or not total:
            return
        h = max(1, total[3])
        top, bottom = self.cv.canvasy(0), self.cv.canvasy(self.cv.winfo_height())
        if bb[1] < top or bb[3] > bottom:
            self.cv.yview_moveto(max(0.0, (bb[1] - c.px(8)) / h))

    def _index(self, item_id: str) -> int:
        for i, it in enumerate(self.items):
            if it["id"] == item_id:
                return i
        return -1

    # ---------- малювання ----------
    def _on_configure(self, e):
        if abs(e.width - self._width) > 2:
            self._width = e.width
            if self._pending:
                self.after_cancel(self._pending)
            self._pending = self.after(40, self.redraw)

    def redraw(self):
        self._pending = None
        cv, px = self.cv, c.px
        cv.delete("all")
        self._bg.clear()
        w = max(self.cv.winfo_width(), px(200))
        pad, gap = px(4), px(8)
        x0, x1 = pad, w - pad
        y = pad
        if not self.items and self.empty_text:
            cv.create_text(w / 2, px(40), text=self.empty_text, fill=c.C_MUTED, font=c.FONT_S, width=w - px(40),
                           justify="center")
        for i, it in enumerate(self.items):
            y = self._draw_card(i, it, x0, x1, y) + gap
        cv.configure(scrollregion=(0, 0, w, y + pad))
        self._update_scrollbar()

    def _draw_card(self, i: int, it: dict, x0: int, x1: int, y0: int) -> int:
        cv, px = self.cv, c.px
        tag = f"c{i}"
        if it.get("header"):   # заголовок групи: «Прострочено (3)»
            t = cv.create_text(x0 + px(4), y0 + px(8), text=it["header"], anchor="nw", font=c.FONT_B,
                               fill=it.get("color") or c.C_TEXT)
            return cv.bbox(t)[3] - px(2)
        inner_l = x0 + px(18 if it.get("stripe") else 14)
        right_w = 0
        ids = []
        if it.get("right"):
            t = cv.create_text(x1 - px(14), y0 + px(11), text=it["right"], anchor="ne", font=c.FONT_B, fill=c.C_TEXT,
                               tags=(tag,))
            ids.append(t)
            right_w = cv.bbox(t)[2] - cv.bbox(t)[0]
        if it.get("right_sub"):
            t = cv.create_text(x1 - px(14), y0 + px(36), text=it["right_sub"], anchor="ne", font=c.FONT_S,
                               fill=c.C_MUTED, tags=(tag,))
            right_w = max(right_w, cv.bbox(t)[2] - cv.bbox(t)[0])
        text_w = max(px(80), x1 - px(14) - right_w - px(16) - inner_l)
        t = cv.create_text(inner_l, y0 + px(10), text=it.get("title") or "—", anchor="nw", font=c.FONT_B,
                           fill=c.C_TEXT, width=text_w, tags=(tag,))
        bottom = cv.bbox(t)[3]
        if it.get("sub"):
            t = cv.create_text(inner_l, bottom + px(2), text=it["sub"], anchor="nw", font=c.FONT_S, fill=c.C_MUTED,
                               width=text_w, tags=(tag,))
            bottom = cv.bbox(t)[3]
        if it.get("right_sub"):
            bottom = max(bottom, y0 + px(36) + px(18))
        if it["id"] in self.expanded and (it.get("details") or it.get("actions")):
            bottom = self._draw_details(i, it, inner_l, x1, bottom + px(8))
        y1 = bottom + px(10)
        bg = cv.create_polygon(c._round_pts(x0, y0, x1, y1, px(10)), smooth=True, fill=CARD, outline=BORDER,
                               width=1, tags=(tag,))
        cv.tag_lower(bg)
        self._bg[it["id"]] = bg
        if it.get("stripe"):
            s = cv.create_polygon(c._round_pts(x0 + px(7), y0 + px(10), x0 + px(11), y1 - px(10), px(2)), smooth=True,
                                  fill=it["stripe"], outline="", tags=(tag,))
            cv.tag_raise(s, bg)
        self._paint(it["id"])
        cv.tag_bind(tag, "<Button-1>", lambda e, k=it["id"]: self._click(k))
        cv.tag_bind(tag, "<Double-Button-1>", lambda e, k=it["id"]: self.on_double and self.on_double(k))
        cv.tag_bind(tag, "<Enter>", lambda e, k=it["id"]: self._paint(k, hover=True))
        cv.tag_bind(tag, "<Leave>", lambda e, k=it["id"]: self._paint(k))
        return y1

    def _draw_details(self, i: int, it: dict, xl: int, x1: int, y: int) -> int:
        cv, px = self.cv, c.px
        tag = f"c{i}"
        cv.create_line(xl, y, x1 - px(14), y, fill=BORDER, tags=(tag,))
        y += px(8)
        label_w = px(150)
        for label, value in it.get("details") or []:
            a = cv.create_text(xl, y, text=label, anchor="nw", font=c.FONT_S, fill=c.C_MUTED, width=label_w, tags=(tag,))
            b = cv.create_text(xl + label_w + px(8), y, text=str(value) if value not in (None, "") else "—", anchor="nw",
                               font=c.FONT_S, fill=c.C_TEXT, width=max(px(80), x1 - px(14) - xl - label_w - px(8)),
                               tags=(tag,))
            y = max(cv.bbox(a)[3], cv.bbox(b)[3]) + px(3)
        x = xl
        if it.get("actions"):
            y += px(6)
            for k, (label, fn) in enumerate(it["actions"]):
                atag = f"a{i}_{k}"
                t = cv.create_text(x + px(12), y + px(6), text=label, anchor="nw", font=c.FONT_S, fill=c.C_ACCENT_DARK,
                                   tags=(atag,))
                bb = cv.bbox(t)
                r = cv.create_polygon(c._round_pts(x, y, bb[2] + px(12), bb[3] + px(6), px(7)), smooth=True,
                                      fill=c.C_HEAD_BG, outline="#cfd9c5", tags=(atag,))
                cv.tag_lower(r, t)
                cv.tag_bind(atag, "<Button-1>", lambda e, f=fn: (f(), "break")[1])
                cv.tag_bind(atag, "<Enter>", lambda e, rr=r: (cv.itemconfigure(rr, fill="#dbe8cc"),
                                                               cv.configure(cursor="hand2")))
                cv.tag_bind(atag, "<Leave>", lambda e, rr=r: (cv.itemconfigure(rr, fill=c.C_HEAD_BG),
                                                               cv.configure(cursor="")))
                x = bb[2] + px(22)
            y = bb[3] + px(6)
        return y

    def _paint(self, item_id: str, hover: bool = False):
        bg = self._bg.get(item_id)
        if bg is None:
            return
        sel = item_id == self.selected
        self.cv.itemconfigure(bg, fill=CARD_SEL if sel else (CARD_HOVER if hover else CARD),
                              outline=BORDER_SEL if sel else BORDER, width=2 if sel else 1)

    def _paint_all(self):
        for k in self._bg:
            self._paint(k)

    # ---------- події ----------
    def _click(self, item_id: str):
        if self.expand_on_click:
            if item_id in self.expanded:
                self.expanded.discard(item_id)
            else:
                self.expanded.add(item_id)
            self.selected = item_id
            top = self.cv.yview()[0]
            self.redraw()
            self.cv.yview_moveto(top)
        else:
            self.selected = item_id
            self._paint_all()
        if self.on_select:
            self.on_select(item_id)

    def _wheel(self, e):
        if self.cv.yview() != (0.0, 1.0):
            self.cv.yview_scroll(int(-e.delta / 120) * 3, "units")

    def _on_scroll(self, first, last):
        self.sb.set(first, last)
        self._update_scrollbar()

    def _update_scrollbar(self):
        need = self.cv.yview() != (0.0, 1.0)
        if need and not self.sb.winfo_ismapped():
            self.sb.pack(side="right", fill="y")
        elif not need and self.sb.winfo_ismapped():
            self.sb.pack_forget()
