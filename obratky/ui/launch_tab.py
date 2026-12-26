"""Вкладка «Запуск»: ліворуч — блоки угод, що чекають запуску (замовник, угода, сума);
праворуч — вибрана угода з усіма подробицями і блоки того, що по ній запущено (завод, №, готовність;
клік — розгорнути все). Файли обраток перетягуються в зону праворуч."""
import os
import tkinter as tk
from tkinter import filedialog, ttk
from typing import List, Optional

from .. import directions, service
from ..journal import FAULTS, ORDER_TYPES, order_label, record_color, what_label
from ..recognize import recognize_file
from ..tracker import Tracker
from .cards import CardList
from .common import (C_ACCENT, C_BLACK, C_DROP_BG, C_MUTED, C_RED, FONT_B, FONT_H, FONT_S, DropZone, ask, autowrap,
                     card, days_since, fmt_date, fmt_money, info, px, show_in_folder)
from .forms import ItemForm, ObratkaForm, fault_values

try:
    from tkinterdnd2 import DND_FILES
except ImportError:  # без перетягування працює клік по зоні
    DND_FILES = None

FILETYPES = [("Обратки", "*.pdf *.xls *.xlsx *.jpg *.jpeg *.png *.docx"), ("Усі файли", "*.*")]
STRIPE = {"red": C_RED, "green": C_ACCENT, "black": C_BLACK}


def _money(v) -> str:
    return f"{fmt_money(v)} грн" if v else ""


class LaunchTab(ttk.Frame):
    def __init__(self, master, app):
        super().__init__(master, padding=0, style="Page.TFrame")
        self.app = app
        self.deal: Optional[dict] = None
        self.warehouse = False
        self.queue: List[str] = []
        self._recs = {}
        self._build()

    # ---------- побудова ----------
    def _build(self):
        self.columnconfigure(0, weight=5, uniform="c")
        self.columnconfigure(1, weight=7, uniform="c")
        self.rowconfigure(0, weight=1)

        # ---- ліворуч: пошук і блоки угод (на тлі сторінки) ----
        left = ttk.Frame(self, style="Page.TFrame")
        left.grid(row=0, column=0, sticky="nsew", padx=(0, px(14)))
        left.rowconfigure(3, weight=1)
        left.columnconfigure(0, weight=1)
        sf = ttk.Frame(left, style="Page.TFrame")
        sf.grid(row=0, column=0, sticky="ew")
        self.v_q = tk.StringVar()
        e = ttk.Entry(sf, textvariable=self.v_q, font=("Segoe UI Semibold", 12))
        e.pack(side="left", fill="x", expand=True)
        e.bind("<Return>", lambda ev: self.refresh_list())
        self.v_q.trace_add("write", lambda *a: self._debounce())
        ttk.Button(sf, text="Знайти", command=self.refresh_list).pack(side="left", padx=(8, 0))
        hint = ttk.Label(left, text="Прізвище, назва угоди, телефон або № замовлення заводу. "
                                    "Порожньо — угоди, що чекають запуску.", style="Page.TLabel")
        hint.grid(row=1, column=0, sticky="w", pady=(6, 0))
        autowrap(hint, left, px(8))
        lh = ttk.Frame(left, style="Page.TFrame")
        lh.grid(row=2, column=0, sticky="ew", pady=(12, 6))
        self.list_title = ttk.Label(lh, text="", style="PageB.TLabel")
        self.list_title.pack(side="left")
        self.v_mine = tk.BooleanVar(value=True)
        self.cb_mine = ttk.Checkbutton(lh, text="Лише мої воронки", variable=self.v_mine, command=self.refresh_list,
                                       style="Page.TCheckbutton")
        self.deals_list = CardList(left, on_select=self._pick, empty_text="Немає угод, що чекають запуску.")
        self.deals_list.grid(row=3, column=0, sticky="nsew")
        ttk.Button(left, text="Закупівля на склад (без угоди)", command=self._warehouse).grid(
            row=4, column=0, sticky="w", pady=(10, 0))

        # ---- праворуч: угода і що по ній запущено ----
        right = card(self, padding=px(14))
        right.grid(row=0, column=1, sticky="nsew")
        right.columnconfigure(0, weight=1)
        right.rowconfigure(8, weight=1, minsize=px(140))
        wrap_pad = px(32)
        self.h_title = ttk.Label(right, text="Оберіть угоду ліворуч", font=FONT_H, wraplength=640)
        self.h_title.grid(row=0, column=0, sticky="w", padx=(0, px(96)))
        self.btn_crm = ttk.Button(right, text="в CRM ↗", command=lambda: self.deal and self.app.open_in_crm(self.deal["key"]))
        self.btn_crm.place_forget()
        self.h_sub = ttk.Label(right, text="Тут з’явиться угода з усіма подробицями і все, що по ній запущено.",
                               foreground=C_MUTED, wraplength=640, justify="left")
        self.h_sub.grid(row=1, column=0, sticky="w", pady=(2, 0))
        self.dir_row = ttk.Frame(right)
        self.dir_row.grid(row=2, column=0, sticky="ew", pady=(10, 8))
        # воронка визначається автоматично; змінити — лише за потреби (наприклад, «Замовлення» — це Р Вікна)
        ttk.Label(self.dir_row, text="Воронка:", foreground=C_MUTED).pack(side="left")
        self.dir_value = ttk.Label(self.dir_row, text="", font=FONT_B)
        self.dir_value.pack(side="left", padx=(6, 10))
        self.btn_dir = ttk.Button(self.dir_row, text="змінити", command=self._edit_direction)
        self.btn_dir.pack(side="left")
        self.v_dir = tk.StringVar()
        self.cb_dir = ttk.Combobox(self.dir_row, textvariable=self.v_dir, values=directions.DIRECTIONS,
                                   state="readonly", width=24)
        self.cb_dir.bind("<<ComboboxSelected>>", lambda e: self._set_direction())
        self.dir_hint = ttk.Label(self.dir_row, text="", foreground=C_MUTED, font=FONT_S)
        for lbl in (self.h_title, self.h_sub):
            autowrap(lbl, right, wrap_pad)
        # що вносимо: звичайний запуск, перезамовлення (чиясь помилка) чи дозамовлення
        self.order_row = ttk.Frame(right)
        self.order_row.grid(row=3, column=0, sticky="ew", pady=(0, 8))
        line = ttk.Frame(self.order_row)
        line.pack(fill="x")
        ttk.Label(line, text="Вносимо:", font=FONT_B).pack(side="left", padx=(0, 8))
        self.v_otype = tk.StringVar(value="запуск")
        for t in ORDER_TYPES:
            ttk.Radiobutton(line, text=t, value=t, variable=self.v_otype, style="Seg.Toolbutton",
                            command=self._order_changed).pack(side="left", padx=(0, 4))
        self.fault_line = ttk.Frame(self.order_row)
        ttk.Label(self.fault_line, text="За чий рахунок:", font=FONT_B).pack(side="left", padx=(0, 8))
        self.v_fault = tk.StringVar()
        self.cb_fault = ttk.Combobox(self.fault_line, textvariable=self.v_fault, values=FAULTS, width=30)
        self.cb_fault.pack(side="left")
        self.fault_hint = ttk.Label(self.fault_line, text="оберіть або впишіть", foreground=C_MUTED, font=FONT_S)
        self.fault_hint.pack(side="left", padx=(8, 0))
        self.glass_row = ttk.Frame(right)
        self.glass_row.grid(row=4, column=0, sticky="ew", pady=(0, 8))
        ttk.Button(self.glass_row, text="+ Креслення", command=lambda: self._track("drawings")).pack(side="left")
        ttk.Button(self.glass_row, text="+ Шаблон", command=lambda: self._track("templates")).pack(side="left", padx=8)
        self.glass_text = ttk.Label(self.glass_row, text="", font=FONT_S)
        self.glass_text.pack(side="left", padx=(4, 0))
        self.glass_row.grid_remove()

        self.drop = DropZone(right, on_click=self._choose_files, height=72)
        self.drop.grid(row=5, column=0, sticky="ew")
        if DND_FILES:
            self.drop.drop_target_register(DND_FILES)
            self.drop.dnd_bind("<<Drop>>", self._on_drop)
        bar = ttk.Frame(right)
        bar.grid(row=6, column=0, sticky="ew", pady=(10, 0))
        self.btn_nodoc = ttk.Button(bar, text="Без обратки", command=lambda: self._item("no_doc"))
        self.btn_nodoc.pack(side="left")
        self.btn_stock = ttk.Button(bar, text="Зі складу", command=lambda: self._item("stock"))
        self.btn_stock.pack(side="left", padx=6)
        self.btn_paint = ttk.Button(bar, text="Фарбування", command=self._paint)
        self.btn_paint.pack(side="left")
        self.btn_complete = ttk.Button(bar, text="По угоді запущено все", style="Accent.TButton", command=self._complete)
        self.btn_complete.pack(side="right")

        rh = ttk.Frame(right)
        rh.grid(row=7, column=0, sticky="ew", pady=(14, 6))
        self.recs_title = ttk.Label(rh, text="Що запущено по угоді", font=FONT_B)
        self.recs_title.pack(side="left")
        self.recs_hint = ttk.Label(rh, text="", foreground=C_RED, font=FONT_S)
        self.recs_hint.pack(side="left", padx=(10, 0))
        self.recs_list = CardList(right, expand_on_click=True, on_double=self._edit_id, bg=C_DROP_BG,
                                  empty_text="Ще нічого не внесено. Перетягніть файл обратки вище "
                                             "або натисніть «Без обратки».")
        self.recs_list.grid(row=8, column=0, sticky="nsew")
        self._set_enabled(False)

    def _set_enabled(self, on: bool):
        self.btn_complete.configure(state="normal" if on and self.deal else "disabled")
        self.btn_nodoc.configure(state="normal" if on else "disabled")
        self.btn_stock.configure(state="normal" if on and self.deal else "disabled")
        self.btn_paint.configure(state="normal" if on and self.deal else "disabled")
        self.drop.set_enabled(on)
        if on and self.deal:
            self.dir_row.grid()
            self.order_row.grid()
        else:
            self.dir_row.grid_remove()
            self.order_row.grid_remove()

    # ---------- перезамовлення / дозамовлення ----------
    def _order_changed(self):
        special = self.v_otype.get() != "запуск"
        if special:
            self.cb_fault.configure(values=fault_values(self.app))
            self.fault_line.pack(fill="x", pady=(6, 0))
        else:
            self.fault_line.pack_forget()
        self.drop.title = {"перезамовлення": "Перетягніть сюди обратку перезамовлення",
                           "дозамовлення": "Перетягніть сюди обратку дозамовлення"}.get(self.v_otype.get())
        self.drop.redraw()

    def _reset_order(self):
        self.v_otype.set("запуск")
        self.v_fault.set("")
        self._order_changed()

    def _order(self) -> dict:
        t = self.v_otype.get()
        return {} if t == "запуск" else {"order_type": t, "fault": self.v_fault.get().strip()}

    # ---------- блоки угод ----------
    def _debounce(self):
        if getattr(self, "_db", None):
            self.after_cancel(self._db)
        self._db = self.after(300, self.refresh_list)

    def refresh_list(self):
        q = self.v_q.get().strip()
        deals = self.app.ctx.deals.search(q)
        states = {s.get("deal_key"): s for s in self.app.ctx.journal.all_deal_states()}
        by_deal = {}
        for r in self.app.journal_cache():
            if r.get("deal_key"):
                by_deal.setdefault(r["deal_key"], []).append(r)
        my = self.app.my_dirs
        if my is None:
            self.cb_mine.pack_forget()
        else:
            self.cb_mine.pack(side="right")
        mine_only = my is not None and self.v_mine.get() and not q
        items = []
        for d in deals:
            st = states.get(d["key"], {})
            if not q and st.get("all_launched"):
                continue
            if mine_only:
                direction, _, _ = directions.of_deal(d, st, by_deal.get(d["key"], []))
                if not directions.visible(direction, my):
                    continue
            client, title = d.get("client") or "", d.get("title") or ""
            items.append({"id": d["key"], "title": client or title or "—",
                          "sub": title if client else d.get("pipeline", ""),
                          "right": _money(d.get("sum")) or "—", "right_sub": (d.get("status") or "").lower()})
        self.list_title.configure(text=(f"Знайдено: {len(items)}" if q else f"Чекають запуску: {len(items)}"))
        self.deals_list.empty_text = "Нічого не знайдено." if q else "Немає угод, що чекають запуску."
        self.deals_list.set_items(items, keep_scroll=True)
        if self.deal:
            self.deals_list.select(self.deal["key"]) if any(i["id"] == self.deal["key"] for i in items) else None

    def _pick(self, key: str):
        d = self.app.ctx.deals.get(key)
        if d and (not self.deal or d["key"] != self.deal["key"]):
            self.show_deal(d)

    def _warehouse(self):
        self.deal = None
        self.warehouse = True
        self.btn_crm.place_forget()
        self.deals_list.select(None)
        self.h_title.configure(text="Закупівля на склад (без угоди)")
        self.h_sub.configure(text="Обратки й покупки без угоди — у журнал і в папку на сервері, у CRM — ні.")
        self.glass_row.grid_remove()
        self._render_records([r for r in self.app.journal_cache() if not r.get("deal_key")][-30:])
        self._set_enabled(True)

    def show_deal(self, d: dict):
        if not self.deal or self.deal["key"] != d["key"]:
            self._reset_order()   # інша угода — знову звичайний запуск
        self.deal, self.warehouse = d, False
        self.btn_crm.place(relx=1.0, x=-px(4), y=px(2), anchor="ne")
        f = d.get("fields") or {}
        recs = [r for r in self.app.journal_cache() if r.get("deal_key") == d["key"]]
        st = self.app.ctx.journal.known_state(d["key"])
        self.h_title.configure(text=d["title"] or d["client"] or "—")
        parts = []
        if d.get("client") and d["client"].lower() not in (d["title"] or "").lower():
            parts.append(d["client"])
        parts += [d["pipeline"], d.get("manager"), _money(d.get("sum")), (d.get("status") or "").lower()]
        days = days_since(d.get("status_changed_at"))
        if days is not None and "запуск" in (d.get("status") or "").lower():
            parts.append(f"чекає {days} дн.")
        self.h_sub.configure(text=" · ".join(p for p in parts if p))
        self.dir_hint.configure(text=self._show_direction(d, st, recs))
        direction, _, _ = directions.of_deal(d, st, recs)
        if directions.is_glass(direction):
            gp = []
            for kind, name in (("drawings", "Креслення"), ("templates", "Шаблон")):
                items = Tracker(self.app.ctx.journal.folder, kind).for_deal(d["key"])
                gp.append(f"{name}: " + (", ".join(it["stage"].lower() for it in items) if items else "немає"))
            self.glass_text.configure(text=" · ".join(gp))
            self.glass_row.grid()
        else:
            self.glass_row.grid_remove()
        self._render_records(recs)
        self._set_enabled(True)
        self.btn_complete.configure(text="Запущено все ✓" if st.get("all_launched") else "По угоді запущено все")
        if self.deals_list.selected != d["key"]:
            self.deals_list.select(d["key"])

    def _show_direction(self, d: dict, st: dict, recs: List[dict]) -> str:
        """Показує воронку текстом (список вибору — лише після «змінити»)."""
        self.cb_dir.configure(values=directions.choices_for(d))
        direction, _, _ = directions.of_deal(d, st, recs)
        self.v_dir.set(direction or "")
        self.dir_value.configure(text=direction or "не визначено")
        self.cb_dir.pack_forget()
        self.dir_value.pack(side="left", padx=(6, 10), before=self.btn_dir)
        self.btn_dir.pack(side="left")
        return ""

    def _edit_direction(self):
        self.dir_value.pack_forget()
        self.btn_dir.pack_forget()
        self.cb_dir.pack(side="left", padx=(6, 10))
        self.cb_dir.focus_set()
        self.cb_dir.event_generate("<Button-1>")

    def _set_direction(self):
        if not self.deal:
            return
        try:
            service.set_direction(self.app.ctx, self.deal, self.v_dir.get())
        except OSError as e:
            info(self.app.root, "Не вдалося зберегти", str(e))
            return
        self.show_deal(self.deal)
        self.refresh_list()

    # ---------- блоки того, що запущено ----------
    def _record_card(self, r: dict) -> dict:
        kind = r.get("kind") or "obratka"
        what = what_label(r)
        if kind == "paint":
            from .paint_tab import paint_sub
            title = r.get("supplier") or "Фарбування"
            sub = "фарбування · " + " · ".join(x for x in (paint_sub(r), r.get("paint_stage")) if x)
        elif kind == "stock":
            title, sub = "Склад", "зі складу" + (f" · {what}" if what else "")
        elif kind == "no_doc":
            title, sub = r.get("supplier") or "Без обратки", "без обратки" + (f" · {what}" if what else "")
        else:
            title = r.get("supplier") or "—"
            sub = (f"№ {r['number']}" if r.get("number") else "№ —") + (f" · {r['product_type']}" if r.get("product_type") else "")
        if order_label(r):
            sub = f"{order_label(r)}  ·  {sub}"
        crm = r.get("crm") or {}
        crm_text = ("✓ записано" if crm.get("ok") else
                    ("! " + "; ".join(crm.get("errors") or ["є зауваження"]) if crm.get("ok") is False else "—"))
        money = _money(r.get("sum_uah"))
        if r.get("sum_foreign"):
            money += f" ({fmt_money(r['sum_foreign'])} {r.get('currency') or ''} × {r.get('rate') or '—'})"
        details = [("Що", what), ("Сума", money), ("Дата запуску", fmt_date(r.get("launch_date"))),
                   ("Готовність", fmt_date(r.get("ready_date"))), ("Прихід", fmt_date(r.get("arrival_date"))),
                   ("Статус", r.get("status"))]
        if kind != "obratka":
            details.append(("Звідки ціна", r.get("price_source")))
        details += [("Примітка", r.get("note")), ("Доставка / монтаж", r.get("delivery")),
                    ("Хто вніс", f"{r.get('launched_by') or '—'}, {fmt_date((r.get('created_at') or '')[:10])}")]
        if kind == "obratka" and r.get("deal_key"):
            details.append(("CRM", crm_text))
        if r.get("files"):
            details.append(("Файл", r["files"][0].get("name")))
        actions = [("Змінити", lambda i=r["id"]: self._edit_id(i))]
        if r.get("files"):
            actions.append(("Показати файл", lambda i=r["id"]: self._show_file(i)))
        if kind == "obratka" and r.get("deal_key") and crm.get("ok") is False:
            actions.append(("Дописати в CRM", lambda i=r["id"]: self._retry([i])))
        ready = fmt_date(r.get("ready_date"))
        return {"id": r["id"], "title": title, "sub": sub, "right": ready or "—",
                "right_sub": "готовність" if kind != "stock" else "", "stripe": STRIPE.get(record_color(r)),
                "details": details, "actions": actions}

    def _render_records(self, recs: List[dict]):
        self._recs = {r["id"]: r for r in recs}
        self.recs_list.set_items([self._record_card(r) for r in recs], keep_scroll=True)
        failed = sum(1 for r in recs if (r.get("crm") or {}).get("ok") is False and r.get("deal_key"))
        self.recs_title.configure(text=f"Що запущено по угоді ({len(recs)})" if recs else "Що запущено по угоді")
        self.recs_hint.configure(text=(f"⚠ {failed} не записано в CRM — розгорніть блок і «Дописати в CRM»" if failed
                                       else ""))

    def reload_deal(self):
        if self.deal:
            d = self.app.ctx.deals.get(self.deal["key"]) or self.deal
            self.show_deal(d)
        elif self.warehouse:
            self._warehouse()

    # ---------- файли ----------
    def _ready(self) -> bool:
        if not (self.deal or self.warehouse):
            info(self.app.root, "Спершу угода", "Оберіть угоду ліворуч (або «Закупівля на склад»), а потім додайте файли.")
            return False
        return True

    def _on_drop(self, event):
        files = [f for f in self.app.root.tk.splitlist(event.data) if os.path.isfile(f)]
        if files and self._ready():
            self._enqueue(files)

    def _choose_files(self):
        if not self._ready():
            return
        files = filedialog.askopenfilenames(parent=self.app.root, title="Файли обраток", filetypes=FILETYPES)
        if files:
            self._enqueue(list(files))

    def _enqueue(self, files: List[str]):
        self.queue.extend(files)
        if not getattr(self, "_busy", False):
            self._next()

    def _next(self):
        if not self.queue:
            self._busy = False
            self.app.set_status("")
            return
        self._busy = True
        path = self.queue.pop(0)
        deal = self.deal
        self.app.set_status(f"Читаю «{os.path.basename(path)}»… (фото й скріншоти — до 15 с)")
        self.app.worker.run(lambda p: recognize_file(path, self.app.ctx.suppliers),
                            on_done=lambda rec: self._open_form(deal, path, rec),
                            on_error=lambda e: (info(self.app.root, "Не вдалося прочитати файл", str(e)), self._next()))

    def _open_form(self, deal, path, rec):
        self.app.set_status("")
        ObratkaForm(self.app, deal, path, rec, on_done=lambda r: self._after_form(r), order=self._order())

    def _after_form(self, rec):
        if rec:
            self.app.journal_changed()
            self.reload_deal()
        self._next()

    def _item(self, kind: str):
        if not self._ready():
            return
        ItemForm(self.app, self.deal, kind, on_done=self._item_done, order=self._order())

    def _paint(self):
        if not self.deal:
            return
        from .paint_tab import PaintForm
        PaintForm(self.app, self.deal, on_done=self._item_done)

    def _track(self, kind: str):
        if not self.deal:
            return
        from .tracker_tab import TrackerForm
        TrackerForm(self.app, kind, deal=self.deal, on_done=lambda it: self.reload_deal())

    def _item_done(self, rec):
        if rec:
            self.app.journal_changed()
            self.reload_deal()

    # ---------- дії з позиціями ----------
    def _edit_id(self, rec_id: str):
        r = self.app.ctx.journal.get(rec_id)
        if not r:
            return
        if r.get("kind") == "paint":
            from .paint_tab import PaintForm
            PaintForm(self.app, self.deal, record=r, on_done=self._item_done)
            return
        if r.get("kind") in ("no_doc", "stock"):
            ItemForm(self.app, self.deal, r["kind"], record=r, on_done=self._item_done)
            return
        ObratkaForm(self.app, self.deal, None, record=r, on_done=lambda x: (self.app.journal_changed(), self.reload_deal()))

    def _show_file(self, rec_id: str):
        r = self.app.ctx.journal.get(rec_id)
        if r and r.get("files"):
            show_in_folder(r["files"][0]["server_path"])

    def _retry(self, rec_ids: List[str]):
        recs = [self.app.ctx.journal.get(i) for i in rec_ids]
        recs = [r for r in recs if r and r.get("deal_key") and (r.get("kind") or "obratka") == "obratka"]
        if not recs:
            return

        def task(progress):
            return [service.push_to_crm(self.app.ctx, r, progress) for r in recs]
        self.app.worker.run(task, on_done=lambda res: (self.app.journal_changed(), self.reload_deal(),
                                                       self.app.set_status(f"Дописано в CRM: {len(res)}")),
                            on_error=lambda e: info(self.app.root, "Помилка", str(e)), progress=self.app.set_status)

    def _complete(self):
        d = self.deal
        if not d:
            return
        recs = [r for r in self.app.journal_cache() if r.get("deal_key") == d["key"]]
        red = [r for r in recs if record_color(r) == "red"]
        text = (f"Угода «{d['title'] or d['client']}»: позицій у журналі — {len(recs)}.\n\n"
                "Програма поставить статус «В роботі» в KeyCRM і передасть угоду в реєстр для бухгалтерії.")
        if not recs:
            text = "По цій угоді ще нічого не внесено.\n\n" + text
        if red:
            text += f"\n\nУвага: {len(red)} позиції ще червоні (не запущено)."
        if ask(self.app.root, "По угоді запущено все?", text, ("Так, запущено все", "Скасувати")) != "Так, запущено все":
            return

        def task(progress):
            return service.complete_deal(self.app.ctx, d, progress)

        def done(errors):
            self.app.journal_changed()
            self.reload_deal()
            if errors:
                info(self.app.root, "Зауваження", "\n".join("• " + e for e in errors))
            else:
                self.app.set_status("Статус «В роботі» встановлено, угода — у реєстрі для бухгалтерії.")
        self.app.worker.run(task, on_done=done, on_error=lambda e: info(self.app.root, "Помилка", str(e)),
                            progress=self.app.set_status)
