"""Вкладки: Журнал, Приходи, Не запущено, Бухгалтерія, Звірка, Налаштування."""
import datetime
import os
import tkinter as tk
from tkinter import filedialog, ttk
from typing import List

from .. import directions, excel, service
from ..journal import STATUSES, doc_label, record_color, today
from .common import (C_MUTED, C_RED, FONT_B, FONT_H, FONT_S, Table, ask, days_since, fmt_date, fmt_money, info,
                     open_path, parse_ui_date, px, show_in_folder)
from .forms import ObratkaForm


def deal_label(r: dict) -> str:
    """«Клієнт · угода», але без повтору, якщо назва угоди вже містить клієнта."""
    title, client = (r.get("deal_title") or "").strip(), (r.get("client") or "").strip()
    if not client or client.lower() in title.lower() or all(w.lower() in title.lower() for w in client.split()):
        return title or client
    return f"{client} · {title}"


def _stamp() -> str:
    return datetime.datetime.now().strftime("%Y-%m-%d %H%M")


def _save_dialog(app, name: str) -> str:
    return filedialog.asksaveasfilename(parent=app.root, title="Зберегти Excel", defaultextension=".xlsx",
                                        initialfile=name, filetypes=[("Excel", "*.xlsx")])


# =====================================================================
class JournalTab(ttk.Frame):
    # на екрані — головне; повний набір колонок, як у звіті, — в «Експорт в Excel»
    COLS = [("deal", "Угода / замовник", 280), ("supplier", "Постачальник", 120), ("type", "Тип товару", 110),
            ("num", "№", 100), ("sum", "Сума закупки", 105, "e"), ("launch", "Запуск", 102), ("ready", "Готовність", 102),
            ("arr", "Прихід", 102), ("status", "Статус", 110), ("manager", "Менеджер", 120), ("note", "Примітка", 240),
            ("crm", "CRM", 50, "center")]

    def __init__(self, master, app):
        super().__init__(master, padding=18, style="Card.TFrame")
        self.app = app
        top = ttk.Frame(self)
        top.pack(fill="x")
        self.v_q = tk.StringVar()
        self.v_sup = tk.StringVar(value="Усі постачальники")
        self.v_st = tk.StringVar(value="Усі статуси")
        self.v_from, self.v_to = tk.StringVar(), tk.StringVar()
        ttk.Label(top, text="Пошук").pack(side="left")
        e = ttk.Entry(top, textvariable=self.v_q, width=20)
        e.pack(side="left", padx=(4, 10))
        e.bind("<Return>", lambda ev: self.refresh())
        self.cb_sup = ttk.Combobox(top, textvariable=self.v_sup, width=16, state="readonly")
        self.cb_sup.pack(side="left", padx=(0, 6))
        ttk.Combobox(top, textvariable=self.v_st, width=18, state="readonly",
                     values=["Усі статуси", "Червоні (не запущено)", "Зелені (у роботі)", "Чорні (приїхало)",
                             "Проблеми з CRM"] + STATUSES).pack(side="left", padx=(0, 10))
        ttk.Label(top, text="Запуск з").pack(side="left")
        ttk.Entry(top, textvariable=self.v_from, width=11).pack(side="left", padx=4)
        ttk.Label(top, text="по").pack(side="left")
        ttk.Entry(top, textvariable=self.v_to, width=11).pack(side="left", padx=4)
        ttk.Button(top, text="Показати", command=self.refresh).pack(side="left", padx=(8, 0))
        ttk.Button(top, text="Експорт в Excel", command=self.export).pack(side="right")
        for v in (self.v_sup, self.v_st):
            v.trace_add("write", lambda *a: self.refresh())
        self.count = ttk.Label(self, text="", foreground=C_MUTED)
        self.count.pack(anchor="w", pady=(6, 2))
        self.tbl = Table(self, self.COLS, height=24)
        self.tbl.pack(fill="both", expand=True)
        self.tbl.tree.bind("<Double-1>", lambda e: self.edit())
        bar = ttk.Frame(self)
        bar.pack(fill="x", pady=(6, 0))
        ttk.Button(bar, text="Змінити…", command=self.edit).pack(side="left")
        ttk.Button(bar, text="Показати файл у папці", command=self.show_file).pack(side="left", padx=6)
        ttk.Button(bar, text="Позначити як замінену (перерахунок)", command=self.mark_replaced).pack(side="left")
        ttk.Label(bar, text="Заливка — змонтовано; червона назва — не запущено; зелена — у роботі; чорна — приїхало.",
                  foreground=C_MUTED, font=FONT_S).pack(side="right")
        self._rows = []

    def _filtered(self):
        """Записи журналу за фільтрами вгорі; None — дата введена неправильно."""
        recs = self.app.journal_cache()
        names = sorted({r.get("supplier") for r in recs if r.get("supplier")})
        self.cb_sup.configure(values=["Усі постачальники"] + names)
        q = self.v_q.get().strip().lower()
        sup, st = self.v_sup.get(), self.v_st.get()
        try:
            dfrom, dto = parse_ui_date(self.v_from.get()), parse_ui_date(self.v_to.get())
        except ValueError as e:
            info(self.app.root, "Дата", str(e))
            return recs, None
        out = []
        for r in recs:
            color = record_color(r)
            if sup != "Усі постачальники" and r.get("supplier") != sup:
                continue
            if st == "Червоні (не запущено)" and color != "red" or st == "Зелені (у роботі)" and color != "green" or \
                    st == "Чорні (приїхало)" and color != "black":
                continue
            if st == "Проблеми з CRM" and (r.get("crm") or {}).get("ok") is not False:
                continue
            if st in STATUSES and r.get("status") != st:
                continue
            if dfrom and (r.get("launch_date") or "") < dfrom or dto and (r.get("launch_date") or "") > dto:
                continue
            if q and q not in " ".join(str(r.get(k) or "") for k in
                                       ("deal_title", "client", "supplier", "number", "note", "manager", "product_type")).lower():
                continue
            out.append(r)
        return recs, out

    def refresh(self):
        recs, out = self._filtered()
        if out is None:
            return
        self._rows = out
        self.tbl.clear()
        for r in out[-3000:][::-1]:
            crm = (r.get("crm") or {}).get("ok")
            tags = [record_color(r)] + (["mounted"] if excel.is_mounted(r, self.app.ctx.deals) else [])
            deal = deal_label(r)
            self.tbl.add(r["id"], [deal, r.get("supplier"), r.get("product_type"), r.get("number"),
                                   fmt_money(r.get("sum_uah")), fmt_date(r.get("launch_date")), fmt_date(r.get("ready_date")),
                                   fmt_date(r.get("arrival_date")), r.get("status"), r.get("manager"),
                                   ("❗ " if r.get("important") else "") + (r.get("note") or ""),
                                   "✓" if crm else ("!" if crm is False else "")], tags=tags)
        total = sum(r.get("sum_uah") or 0 for r in out)
        self.count.configure(text=f"Показано {min(len(out), 3000)} з {len(out)} (усього в журналі {len(recs)}); "
                                  f"сума закупки за вибіркою: {fmt_money(total)} грн")

    def _sel(self):
        sel = self.tbl.selected()
        return self.app.ctx.journal.get(sel[0]) if sel else None

    def edit(self):
        r = self._sel()
        if r:
            from .forms import edit_record
            edit_record(self.app, r)

    def show_file(self):
        r = self._sel()
        if r and r.get("files"):
            show_in_folder(r["files"][0]["server_path"])
        elif r:
            info(self.app.root, "Файлу немає", "У цієї обратки немає файлу (внесена вручну або перенесена зі звіту).")

    def mark_replaced(self):
        r = self._sel()
        if not r:
            return
        if ask(self.app.root, "Замінена обратка", f"Позначити {r.get('supplier')} № {r.get('number')} як замінену "
                                                   "новою версією? Вона зникне з журналу й звітів, але лишиться в історії.",
               ("Позначити", "Скасувати")) == "Позначити":
            r["replaced"] = True
            self.app.ctx.journal.save(r, self.app.ctx.user, "позначено як замінену")
            self.app.journal_changed()

    def export(self):
        path = _save_dialog(self.app, f"Журнал постачання {_stamp()}.xlsx")
        if path:
            self.app.worker.run(lambda p: excel.export_journal(self._rows, self.app.ctx.deals, path),
                                on_done=lambda p: open_path(p), on_error=lambda e: info(self.app.root, "Помилка", str(e)))


# =====================================================================
class ArrivalsTab(ttk.Frame):
    def __init__(self, master, app):
        super().__init__(master, padding=18, style="Card.TFrame")
        self.app = app
        top = ttk.Frame(self)
        top.pack(fill="x")
        self.v_q = tk.StringVar()
        ttk.Button(top, text="Знайти", command=self.refresh).pack(side="right")
        e = ttk.Entry(top, textvariable=self.v_q, width=24)
        e.pack(side="right", padx=6)
        e.bind("<Return>", lambda ev: self.refresh())
        ttk.Label(top, text="№ замовлення заводу або замовник").pack(side="right")
        self.tbl = Table(self, [("ready", "Готовність", 90), ("supplier", "Постачальник", 120), ("num", "№", 100),
                                ("deal", "Угода / замовник", 280), ("manager", "Менеджер", 120), ("launch", "Запуск", 85),
                                ("note", "Примітка", 300)], height=24, show_tree=True)
        self.tbl.pack(fill="both", expand=True, pady=(8, 0))
        bar = ttk.Frame(self)
        bar.pack(fill="x", pady=(6, 0))
        ttk.Button(bar, text="Прийшло сьогодні", style="Accent.TButton", command=lambda: self.arrived(today())).pack(side="left")
        ttk.Button(bar, text="Прийшло іншою датою…", command=self.arrived_date).pack(side="left", padx=6)
        ttk.Button(bar, text="Недовіз", command=lambda: self.arrived(today(), short=True)).pack(side="left")
        ttk.Button(bar, text="Змінити дату готовності…", command=self.change_ready).pack(side="left", padx=6)
        ttk.Label(bar, text="Тут обратки, які вже запущені й ще не приїхали.", foreground=C_MUTED, font=FONT_S).pack(side="right")

    def refresh(self):
        q = self.v_q.get().strip().lower()
        recs = [r for r in self.app.journal_cache() if not r.get("arrival_date") and record_color(r) == "green"]
        if q:
            recs = [r for r in recs if q in " ".join(str(r.get(k) or "") for k in ("number", "number_full", "deal_title", "client", "supplier")).lower()]
        t = today()
        week = (datetime.date.today() + datetime.timedelta(days=7)).isoformat()
        groups = [("Прострочено", lambda r: r.get("ready_date") and r["ready_date"] < t),
                  ("Сьогодні", lambda r: r.get("ready_date") == t),
                  ("Найближчі 7 днів", lambda r: r.get("ready_date") and t < r["ready_date"] <= week),
                  ("Пізніше", lambda r: r.get("ready_date") and r["ready_date"] > week),
                  ("Без дати готовності", lambda r: not r.get("ready_date"))]
        self.tbl.clear()
        for gi, (title, cond) in enumerate(groups):
            items = sorted([r for r in recs if cond(r)], key=lambda r: r.get("ready_date") or "")
            g = self.tbl.add(f"g{gi}", [f"{title} ({len(items)})", "", "", "", "", "", ""], tags=("group",),
                             open_=gi < 3)
            for r in items:
                deal = deal_label(r)
                self.tbl.add(r["id"], [fmt_date(r.get("ready_date")), r.get("supplier"), r.get("number"), deal,
                                       r.get("manager"), fmt_date(r.get("launch_date")),
                                       ("❗ " if r.get("important") else "") + (r.get("note") or "")],
                             tags=(("red",) if gi == 0 else ()), parent=g)

    def _selected(self) -> List[dict]:
        out = []
        for i in self.tbl.selected():
            if not i.startswith("g"):
                r = self.app.ctx.journal.get(i)
                if r:
                    out.append(r)
        if not out:
            info(self.app.root, "Оберіть обратку", "Виділіть одну або кілька обраток у списку.")
        return out

    def arrived(self, date: str, short: bool = False):
        recs = self._selected()
        if not recs:
            return

        def task(progress):
            errs = []
            for r in recs:
                errs += service.mark_arrived(self.app.ctx, r, date, short)
            return errs
        self.app.worker.run(task, on_done=lambda errs: (self.app.journal_changed(),
                                                        errs and info(self.app.root, "Зауваження KeyCRM", "\n".join(errs))),
                            on_error=lambda e: info(self.app.root, "Помилка", str(e)), progress=self.app.set_status)

    def _ask_date(self, title: str):
        win = tk.Toplevel(self.app.root)
        win.title(title)
        win.transient(self.app.root)
        win.grab_set()
        v = tk.StringVar(value=fmt_date(today()))
        res = {}
        ttk.Label(win, text="Дата (16.11.2026)").pack(padx=16, pady=(14, 4), anchor="w")
        e = ttk.Entry(win, textvariable=v, width=16)
        e.pack(padx=16, anchor="w")
        e.focus_set()

        def ok(*_):
            try:
                res["d"] = parse_ui_date(v.get())
                win.destroy()
            except ValueError as ex:
                info(win, "Дата", str(ex))
        ttk.Button(win, text="OK", command=ok).pack(padx=16, pady=12, anchor="e")
        e.bind("<Return>", ok)
        win.wait_window()
        return res.get("d")

    def arrived_date(self):
        d = self._ask_date("Дата приходу")
        if d:
            self.arrived(d)

    def change_ready(self):
        recs = self._selected()
        if not recs:
            return
        d = self._ask_date("Нова дата готовності")
        if not d:
            return
        for r in recs:
            r["ready_date"] = d
            self.app.ctx.journal.save(r, self.app.ctx.user, f"нова дата готовності {d}")
        self.app.journal_changed()


# =====================================================================
class NotLaunchedTab(ttk.Frame):
    COLS = [("deal", "Угода", 220), ("client", "Клієнт", 150), ("dir", "Воронка", 140), ("manager", "Менеджер", 120),
            ("pipeline", "Воронка CRM", 130), ("status", "Статус", 140), ("days", "Днів чекає", 80, "e"),
            ("n", "Внесено", 70, "e"), ("red", "Червоних", 70, "e")]

    def __init__(self, master, app):
        super().__init__(master, padding=18, style="Card.TFrame")
        self.app = app
        top = ttk.Frame(self)
        top.pack(fill="x")
        ttk.Button(top, text="Експорт в Excel", command=self.export).pack(side="right")
        self.v_mine = tk.BooleanVar(value=True)
        self.cb_mine = ttk.Checkbutton(top, text="Лише мої воронки", variable=self.v_mine, command=self.refresh)
        self.summary = ttk.Label(self, text="", foreground=C_MUTED)
        self.summary.pack(anchor="w", pady=(4, 6))
        from .cards import CardList
        from .common import C_DROP_BG
        self.list = CardList(self, on_select=self.open, bg=C_DROP_BG, empty_text="Усі угоди в запуску вже мають обратки.")
        self.list.pack(fill="both", expand=True)
        self._rows = []

    def refresh(self):
        recs = self.app.journal_cache()
        by_deal = {}
        for r in recs:
            if r.get("deal_key"):
                by_deal.setdefault(r["deal_key"], []).append(r)
        from .. import directions
        my = self.app.my_dirs
        if my is None:
            self.cb_mine.pack_forget()
        else:
            self.cb_mine.pack(side="left")
        states = {s.get("deal_key"): s for s in self.app.ctx.journal.all_deal_states()}
        rows = []
        for d in self.app.ctx.deals.waiting_launch():
            st = states.get(d["key"], {})
            if st.get("all_launched"):
                continue
            rs = by_deal.get(d["key"], [])
            red = sum(1 for r in rs if record_color(r) == "red")
            if rs and not red:
                continue
            direction, confirmed, _ = directions.of_deal(d, st, rs)
            if my is not None and self.v_mine.get() and not directions.visible(direction, my):
                continue
            rows.append((d, len(rs), red, directions.label(direction, confirmed)))
        rows.sort(key=lambda x: -(days_since(x[0].get("status_changed_at")) or 0))
        self._rows = rows
        items = []
        for d, n, red, dl in rows:
            days = days_since(d.get("status_changed_at"))
            client, title = d.get("client") or "", d.get("title") or ""
            sub = " · ".join(x for x in (title if client else "", dl if dl != "—" else "", d.get("manager")) if x)
            state = "нічого не внесено" if n == 0 else f"внесено {n}, з них не запущено {red}"
            items.append({"id": d["key"], "title": client or title or "—", "sub": sub + f"\n{state}",
                          "right": f"чекає {days} дн." if days is not None else "—",
                          "right_sub": (d.get("status") or "").lower(),
                          "stripe": C_RED if n == 0 else "#c27c0e"})
        self.list.set_items(items, keep_scroll=True)
        self.summary.configure(text=f"Угоди в статусі запуску, по яких нічого не внесено або є незапущене: {len(rows)}. "
                                    "Клік — відкрити угоду на «Запуску».")

    def open(self, key=None):
        if key:
            self.app.open_deal(key)

    def export(self):
        path = _save_dialog(self.app, f"Не запущено {_stamp()}.xlsx")
        if path:
            rows = [[d["title"], d["client"], dl, d["manager"], d["pipeline"], d["status"],
                     days_since(d.get("status_changed_at")), n, red] for d, n, red, dl in self._rows]
            excel.export_rows([(c[1], 18) for c in self.COLS], rows, path, "Не запущено")
            open_path(path)


# =====================================================================
class AccountingTab(ttk.Frame):
    def __init__(self, master, app):
        super().__init__(master, padding=18, style="Card.TFrame")
        self.app = app
        top = ttk.Frame(self)
        top.pack(fill="x")
        self.v_all = tk.BooleanVar(value=False)
        ttk.Checkbutton(top, text="Показати вже передані", variable=self.v_all, command=self.refresh).pack(side="right")
        ttk.Label(self, text="Угоди, по яких запущено все. «Сформувати реєстр» створює Excel у папці бухгалтерії "
                             "(закупка по кожній обратці + продаж і монтаж з CRM) і позначає угоди переданими. "
                             "Замінює папірці.", foreground=C_MUTED, wraplength=1100).pack(anchor="w", pady=(4, 6))
        self.tbl = Table(self, [("a", "Угода / замовник", 320), ("b", "Менеджер / постачальник", 160),
                                ("c", "Воронка / №", 160), ("d", "Сума закупки", 110, "e"), ("e", "Запущено все", 100),
                                ("f", "Передано", 100)], height=24, show_tree=True)
        self.tbl.pack(fill="both", expand=True)
        bar = ttk.Frame(self)
        bar.pack(fill="x", pady=(6, 0))
        ttk.Button(bar, text="Сформувати реєстр і передати", style="Accent.TButton", command=self.make).pack(side="left")
        ttk.Button(bar, text="Відкрити папку бухгалтерії", command=lambda: open_path(self.app.ctx.settings["accounting_dir"])).pack(side="left", padx=6)
        self.total = ttk.Label(bar, text="", font=FONT_B)
        self.total.pack(side="right")
        self._items = []

    def _collect(self, include_passed: bool):
        recs = self.app.journal_cache()
        items = []
        for st in self.app.ctx.journal.all_deal_states():
            if not st.get("all_launched") or (st.get("passed_at") and not include_passed):
                continue
            items.append({"state": st, "records": [r for r in recs if r.get("deal_key") == st["deal_key"]]})
        items.sort(key=lambda it: it["state"].get("all_launched_at") or "")
        return items

    def refresh(self):
        self._items = self._collect(self.v_all.get())
        self.tbl.clear()
        grand = 0.0
        for k, it in enumerate(self._items):
            st, recs = it["state"], it["records"]
            s = sum(r.get("sum_uah") or 0 for r in recs)
            grand += s if not st.get("passed_at") else 0
            p = self.tbl.add(f"d{k}", [f"{st.get('client') or ''} · {st.get('deal_title') or ''}".strip(" ·"), st.get("manager"),
                                       directions.of_state(st),
                                       fmt_money(s), fmt_date(st.get("all_launched_at")),
                                       fmt_date(st.get("passed_at"))], tags=("group",), open_=False)
            for r in recs:
                self.tbl.add(f"r{k}_{r['id']}", ["", r.get("supplier"), doc_label(r), fmt_money(r.get("sum_uah")), "", ""],
                             parent=p)
        self.total.configure(text=f"До передачі: {sum(1 for it in self._items if not it['state'].get('passed_at'))} угод, "
                                  f"закупка {fmt_money(grand)} грн")

    def make(self):
        items = [it for it in self._items if not it["state"].get("passed_at")]
        if not items:
            info(self.app.root, "Немає що передавати", "Немає угод, по яких запущено все й ще не передано.")
            return
        folder = self.app.ctx.settings["accounting_dir"]

        def task(progress):
            os.makedirs(folder, exist_ok=True)
            path = os.path.join(folder, f"Реєстр постачання {_stamp()}.xlsx")
            excel.export_accounting(items, self.app.ctx.deals, path)
            for it in items:
                st = it["state"]
                st["passed_at"] = today()
                st["passed_file"] = os.path.basename(path)
                self.app.ctx.journal.save_deal_state(st, self.app.ctx.user, f"передано в бухгалтерію ({os.path.basename(path)})")
            return path
        self.app.worker.run(task, on_done=lambda p: (self.refresh(), show_in_folder(p)),
                            on_error=lambda e: info(self.app.root, "Помилка", str(e)))


# =====================================================================
class ReconcileTab(ttk.Frame):
    def __init__(self, master, app):
        super().__init__(master, padding=18, style="Card.TFrame")
        self.app = app
        ttk.Label(self, text="Завантажте акт звірки заводу (Excel або PDF з 1С). Програма знайде в ньому номери наших "
                             "обраток і порівняє суми.", foreground=C_MUTED).pack(anchor="w", pady=(2, 8))
        f = ttk.Frame(self)
        f.pack(fill="x")
        self.v_sup, self.v_from, self.v_to, self.v_file = tk.StringVar(), tk.StringVar(), tk.StringVar(), tk.StringVar()
        self.cb = ttk.Combobox(f, textvariable=self.v_sup, width=24)
        ttk.Label(f, text="Постачальник").grid(row=0, column=0, sticky="w")
        self.cb.grid(row=0, column=1, sticky="w", padx=6)
        ttk.Label(f, text="Період: з").grid(row=0, column=2, padx=(12, 0))
        ttk.Entry(f, textvariable=self.v_from, width=11).grid(row=0, column=3, padx=4)
        ttk.Label(f, text="по").grid(row=0, column=4)
        ttk.Entry(f, textvariable=self.v_to, width=11).grid(row=0, column=5, padx=4)
        ttk.Button(f, text="Обрати акт…", command=self.pick).grid(row=0, column=6, padx=(12, 0))
        ttk.Button(f, text="Звірити", style="Accent.TButton", command=self.run).grid(row=0, column=7, padx=6)
        ttk.Label(f, textvariable=self.v_file, foreground=C_MUTED).grid(row=1, column=1, columnspan=7, sticky="w", pady=(4, 0))
        self.summary = ttk.Label(self, text="", font=FONT_B)
        self.summary.pack(anchor="w", pady=(10, 4))
        self.tbl = Table(self, [("a", "Результат", 220), ("b", "№", 110), ("c", "Сума в журналі", 110, "e"),
                                ("d", "Суми в акті", 160), ("e", "Угода / рядок акту", 520)], height=20, show_tree=True)
        self.tbl.pack(fill="both", expand=True)
        ttk.Button(self, text="Експорт в Excel", command=self.export).pack(anchor="e", pady=(6, 0))
        self._res = None

    def refresh(self):
        self.cb.configure(values=sorted({r.get("supplier") for r in self.app.journal_cache() if r.get("supplier")}))

    def pick(self):
        p = filedialog.askopenfilename(parent=self.app.root, title="Акт звірки",
                                       filetypes=[("Акт звірки", "*.xlsx *.xls *.pdf *.jpg *.png"), ("Усі", "*.*")])
        if p:
            self.v_file.set(p)

    def run(self):
        if not self.v_sup.get() or not self.v_file.get():
            info(self.app.root, "Звірка", "Оберіть постачальника й файл акту.")
            return
        try:
            dfrom, dto = parse_ui_date(self.v_from.get()), parse_ui_date(self.v_to.get())
        except ValueError as e:
            info(self.app.root, "Дата", str(e))
            return
        self.app.worker.run(lambda p: excel.reconcile(self.v_file.get(), self.v_sup.get(), self.app.journal_cache(), dfrom, dto),
                            on_done=self.show, on_error=lambda e: info(self.app.root, "Помилка", str(e)))

    def show(self, res):
        self._res = res
        self.tbl.clear()
        groups = [("Збігається", res["ok"], lambda r: (r["number"], fmt_money(r.get("sum_uah")), "", r.get("deal_title"))),
                  ("Сума відрізняється", res["diff"], lambda x: (x["record"]["number"], fmt_money(x["record"].get("sum_uah")),
                                                                 ", ".join(fmt_money(a) for a in x["act_amounts"]), x["line"])),
                  ("Є в журналі, немає в акті", res["missing"], lambda r: (r["number"], fmt_money(r.get("sum_uah")), "",
                                                                           r.get("deal_title"))),
                  ("Є в акті, немає в журналі", res["extra"], lambda x: (x["number"], "", ", ".join(fmt_money(a) for a in x["amounts"]),
                                                                         x["line"]))]
        for gi, (title, items, fn) in enumerate(groups):
            p = self.tbl.add(f"g{gi}", [f"{title} ({len(items)})", "", "", "", ""], tags=("group",), open_=gi > 0)
            for k, it in enumerate(items):
                self.tbl.add(f"g{gi}_{k}", [""] + list(fn(it)), parent=p, tags=(("red",) if gi else ()))
        self.summary.configure(text=f"Збіг {len(res['ok'])} · розбіжність сум {len(res['diff'])} · немає в акті "
                                    f"{len(res['missing'])} · немає в журналі {len(res['extra'])}" +
                                    (" · акт розпізнано з картинки — перевірте" if res.get("ocr") else ""))

    def export(self):
        if not self._res:
            return
        path = _save_dialog(self.app, f"Звірка {self.v_sup.get()} {_stamp()}.xlsx")
        if not path:
            return
        rows = []
        for title, items in (("Збігається", self._res["ok"]), ("Є в журналі, немає в акті", self._res["missing"])):
            rows += [[title, r["number"], r.get("sum_uah"), "", r.get("deal_title")] for r in items]
        rows += [["Сума відрізняється", x["record"]["number"], x["record"].get("sum_uah"),
                  ", ".join(str(a) for a in x["act_amounts"]), x["line"]] for x in self._res["diff"]]
        rows += [["Є в акті, немає в журналі", x["number"], "", ", ".join(str(a) for a in x["amounts"]), x["line"]]
                 for x in self._res["extra"]]
        excel.export_rows([("Результат", 26), ("№", 14), ("Сума в журналі", 14), ("Суми в акті", 20), ("Угода / рядок", 80)],
                          rows, path, "Звірка")
        open_path(path)


# =====================================================================
class SettingsTab(ttk.Frame):
    def __init__(self, master, app):
        super().__init__(master, padding=22, style="Card.TFrame")
        self.app = app
        s = app.ctx.settings
        self.rowconfigure(0, weight=1)
        self.columnconfigure(0, weight=1)
        nb = ttk.Notebook(self)
        nb.grid(row=0, column=0, sticky="nsew")
        pc_scroll = ScrollArea(nb)   # на ноутбуці всі розділи не вміщаються — прокрутка
        pc = pc_scroll.inner
        pc.configure(padding=(6, 16, 6, 6))
        self.team_page = ttk.Frame(nb, padding=(6, 16, 6, 6))
        misc_scroll = ScrollArea(nb)
        misc = misc_scroll.inner
        misc.configure(padding=(6, 16, 6, 6))
        nb.add(pc_scroll, text="  Цей ПК  ")
        nb.add(self.team_page, text="  Хто що запускає  ")
        nb.add(misc_scroll, text="  Старий звіт і назви в CRM  ")

        # ---- цей ПК ----
        self.v_user = tk.StringVar(value=s.get("user"))
        self.v_journal = tk.StringVar(value=s.get("journal_dir"))
        self.v_files = tk.StringVar(value=s.get("files_root"))
        self.v_acc = tk.StringVar(value=s.get("accounting_dir"))
        self.v_key = tk.StringVar()
        self.v_days = tk.StringVar(value=str(s.get("sync_days", 180)))
        self.cb_user = ttk.Combobox(pc, textvariable=self.v_user, values=self._people(), width=40)
        rows = [
            ("Хто працює на цьому ПК", self.cb_user, None),
            ("Папка журналу (спільна: сервер або Google Диск)", ttk.Entry(pc, textvariable=self.v_journal, width=44), self.v_journal),
            ("Папка обраток (рік\\Обратки з заводу\\…)", ttk.Entry(pc, textvariable=self.v_files, width=44), self.v_files),
            ("Папка для бухгалтерії", ttk.Entry(pc, textvariable=self.v_acc, width=44), self.v_acc),
            ("Ключ KeyCRM (не показується)", ttk.Entry(pc, textvariable=self.v_key, width=44, show="•"), None),
            ("Скільки днів угод тримати в копії", ttk.Entry(pc, textvariable=self.v_days, width=10), None),
        ]
        for i, (label, w, var) in enumerate(rows, start=1):
            ttk.Label(pc, text=label).grid(row=i, column=0, sticky="w", pady=4, padx=(0, 10))
            w.grid(row=i, column=1, sticky="w", pady=4)
            if var is not None:
                ttk.Button(pc, text="Обрати…", command=lambda v=var: self._browse(v)).grid(row=i, column=2, padx=6)
        self.key_state = ttk.Label(pc, text=("Ключ збережено" if s.has_api_key() else "Ключ не вказано"), foreground=C_MUTED)
        self.key_state.grid(row=5, column=2, sticky="w", padx=6)
        ttk.Label(pc, text="Ключ можна вставити Ctrl+V за будь-якої розкладки або правою кнопкою миші → «Вставити».",
                  foreground=C_MUTED, font=FONT_S).grid(row=7, column=1, columnspan=2, sticky="w")
        bar = ttk.Frame(pc)
        bar.grid(row=8, column=0, columnspan=3, sticky="w", pady=(12, 4))
        ttk.Button(bar, text="Зберегти налаштування", style="Accent.TButton", command=self.save).pack(side="left")
        ttk.Button(bar, text="Журнал на Google Диск…", command=self.journal_to_gdrive).pack(side="left", padx=(8, 0))
        ttk.Button(bar, text="Перевірити зв’язок з KeyCRM", command=self.test).pack(side="left", padx=8)
        # звіт постачання (Excel) — перенести в журнал цього ПК (на новому ПК журнал спершу порожній)
        ttk.Separator(pc).grid(row=9, column=0, columnspan=3, sticky="ew", pady=14)
        ttk.Label(pc, text="Звіт постачання (Excel)").grid(row=10, column=0, sticky="w", pady=4, padx=(0, 10))
        self.v_report = tk.StringVar(value=s.get("report_path", ""))
        ttk.Entry(pc, textvariable=self.v_report, width=52).grid(row=10, column=1, sticky="w", pady=4)
        ttk.Button(pc, text="Обрати…", command=self._browse_report).grid(row=10, column=2, padx=6)
        rb = ttk.Frame(pc)
        rb.grid(row=11, column=1, columnspan=2, sticky="w")
        ttk.Button(rb, text="Перенести звіт у журнал", command=lambda: self.import_report(self.v_report.get().strip())
                   ).pack(side="left")
        ttk.Label(rb, text="  рядки аркуша «Запуск виправлено»; повторне перенесення не дублює",
                  foreground=C_MUTED, font=FONT_S).pack(side="left")
        # дубль: усе, що робиться в програмі, — у Excel-звіт (перезаписується з журналу після кожної зміни)
        self.v_mirror_on = tk.BooleanVar(value=bool(s.get("mirror_enabled")))
        ttk.Checkbutton(pc, text="Дублювати все в Excel-звіт", variable=self.v_mirror_on).grid(
            row=12, column=0, sticky="w", pady=(14, 4))
        self.v_mirror = tk.StringVar(value=s.get("mirror_path") or self._default_mirror(s))
        ttk.Entry(pc, textvariable=self.v_mirror, width=52).grid(row=12, column=1, sticky="w", pady=(14, 4))
        ttk.Button(pc, text="Обрати…", command=self._browse_mirror).grid(row=12, column=2, padx=6, pady=(14, 4))
        mb = ttk.Frame(pc)
        mb.grid(row=13, column=1, columnspan=2, sticky="w")
        ttk.Button(mb, text="Оновити звіт зараз", command=self._mirror_now).pack(side="left")
        ttk.Button(mb, text="На Google Диск", command=self._to_gdrive).pack(side="left", padx=(8, 0))
        ttk.Label(mb, text="  файл перезаписується з журналу за кілька секунд після кожної зміни (той самий формат, "
                           "що й звіт). Якщо вказати сам звіт — правки, зроблені в ньому вручну, буде перезаписано.",
                  foreground=C_MUTED, font=FONT_S, wraplength=px(620), justify="left").pack(side="left")

        # оновлення програми: один інсталятор у спільній папці — усі ПК пропонують «Оновити»
        ttk.Separator(pc).grid(row=14, column=0, columnspan=3, sticky="ew", pady=14)
        from .. import __version__
        ttk.Label(pc, text=f"Оновлення (зараз версія {__version__})").grid(row=15, column=0, sticky="w", pady=4, padx=(0, 10))
        self.v_upd = tk.StringVar(value=s.get("update_dir") or "")
        ue = ttk.Entry(pc, textvariable=self.v_upd, width=44)
        ue.grid(row=15, column=1, sticky="w", pady=4)
        ttk.Button(pc, text="Обрати…", command=lambda: self._browse(self.v_upd)).grid(row=15, column=2, padx=6)
        ub = ttk.Frame(pc)
        ub.grid(row=16, column=1, columnspan=2, sticky="w")
        ttk.Button(ub, text="Перевірити оновлення", command=lambda: app.check_update(manual=True)).pack(side="left")
        ttk.Button(ub, text="Опублікувати оновлення…", command=self.publish_update).pack(side="left", padx=8)
        ttk.Label(pc, text="Нові версії приходять самі з GitHub (перевірка при запуску і щогодини). "
                           "Без інтернету — запасна папка (порожньо — «_оновлення» в папці журналу) і «Опублікувати».",
                  foreground=C_MUTED, font=FONT_S, wraplength=px(620), justify="left").grid(
            row=17, column=1, columnspan=2, sticky="w")

        # телефон логіста: обмін через папку на Google Диску
        ttk.Separator(pc).grid(row=18, column=0, columnspan=3, sticky="ew", pady=14)
        ttk.Label(pc, text="Телефон логіста (папка на Google Диску)").grid(row=19, column=0, sticky="w", pady=4, padx=(0, 10))
        self.v_mobile = tk.StringVar(value=s.get("mobile_dir") or "")
        ttk.Entry(pc, textvariable=self.v_mobile, width=44).grid(row=19, column=1, sticky="w", pady=4)
        ttk.Button(pc, text="Обрати…", command=lambda: self._browse(self.v_mobile)).grid(row=19, column=2, padx=6)
        mf = ttk.Frame(pc)
        mf.grid(row=20, column=1, columnspan=2, sticky="w")
        ttk.Button(mf, text="Оновити телефон зараз", command=lambda: app.sync_phone(manual=True)).pack(side="left")
        ttk.Label(pc, text="Лише на одному ПК. Раз на хвилину сюди пишеться logist.json (машини, самовивіз), а "
                           "відмітки логіста з телефону (прийнято, ТТН) вносяться в журнал.",
                  foreground=C_MUTED, font=FONT_S, wraplength=px(620), justify="left").grid(row=21, column=1, columnspan=2, sticky="w")

        # ---- хто що запускає ----
        self._build_team()

        # ---- старий звіт і назви в CRM ----
        ttk.Label(misc, text="Перенести старий звіт постачання", font=FONT_B).grid(row=0, column=0, sticky="w")
        ttk.Label(misc, text="Рядки аркуша «Запуск виправлено» потраплять у журнал (повторне перенесення не дублює). "
                             "Обратки прив’язуються до угод CRM за номером замовлення.", foreground=C_MUTED,
                  wraplength=900).grid(row=1, column=0, sticky="w")
        ttk.Button(misc, text="Обрати Excel звіту і перенести…", command=self.import_report).grid(row=2, column=0, sticky="w", pady=6)
        ttk.Separator(misc).grid(row=3, column=0, sticky="ew", pady=14)
        ttk.Label(misc, text="Назви постачальників у CRM", font=FONT_B).grid(row=4, column=0, sticky="w")
        ttk.Label(misc, text="Якщо завод у полі «Виробник» CRM називається інакше, ніж у журналі, вкажіть назву з CRM. "
                             "Зберігається в папці журналу — для всіх ПК.", foreground=C_MUTED,
                  wraplength=900).grid(row=5, column=0, sticky="w")
        sf = ttk.Frame(misc)
        sf.grid(row=6, column=0, sticky="w", pady=6)
        self.v_s_name, self.v_s_crm = tk.StringVar(), tk.StringVar()
        ttk.Combobox(sf, textvariable=self.v_s_name, values=[x["name"] for x in app.ctx.suppliers], width=26).pack(side="left")
        ttk.Label(sf, text=" → у CRM: ").pack(side="left")
        self.cb_crm = ttk.Combobox(sf, textvariable=self.v_s_crm, width=26)
        self.cb_crm.pack(side="left")
        ttk.Button(sf, text="Зберегти назву", command=self.save_supplier).pack(side="left", padx=8)
        self.v_s_name.trace_add("write", lambda *a: self._show_crm_name())
        ttk.Separator(misc).grid(row=7, column=0, sticky="ew", pady=14)
        ttk.Label(misc, text="Кнопка «в CRM»", font=FONT_B).grid(row=8, column=0, sticky="w")
        ttk.Label(misc, text="Щоб кнопка відкривала угоду в KeyCRM, програмі потрібен приклад посилання — один раз, "
                             "спільно для всіх ПК.", foreground=C_MUTED, wraplength=900).grid(row=9, column=0, sticky="w")
        lb = ttk.Frame(misc)
        lb.grid(row=10, column=0, sticky="w", pady=6)
        ttk.Button(lb, text="Посилання на угоду…", command=lambda: app.ask_crm_link("card")).pack(side="left")
        ttk.Button(lb, text="Посилання на замовлення…", command=lambda: app.ask_crm_link("order")).pack(side="left", padx=8)
        ttk.Separator(misc).grid(row=11, column=0, sticky="ew", pady=14)
        ttk.Label(misc, text="Заповнити журнал за рік", font=FONT_B).grid(row=12, column=0, sticky="w")
        ttk.Label(misc, text="1) рядки старого звіту за цей рік; 2) файли з папки обраток "
                             "(<рік>\\Обратки з заводу\\<постачальник>), яких ще немає в журналі — номер і клієнт з назви "
                             "файлу, сума з документа, угода CRM за номером замовлення; 3) список угод CRM, запущених "
                             "цього року, для яких обратки не знайшлося. Спершу показує, скільки буде внесено; у CRM "
                             "нічого не пише; можна скасувати.", foreground=C_MUTED, wraplength=900,
                  justify="left").grid(row=13, column=0, sticky="w")
        ff = ttk.Frame(misc)
        ff.grid(row=14, column=0, sticky="w", pady=6)
        ttk.Label(ff, text="Рік").pack(side="left")
        self.v_fill_year = tk.StringVar(value=str(datetime.date.today().year))
        ttk.Entry(ff, textvariable=self.v_fill_year, width=6).pack(side="left", padx=(6, 12))
        self.v_fill_rep, self.v_fill_files = tk.BooleanVar(value=True), tk.BooleanVar(value=True)
        ttk.Checkbutton(ff, text="зі старого звіту", variable=self.v_fill_rep).pack(side="left")
        ttk.Checkbutton(ff, text="з папки обраток", variable=self.v_fill_files).pack(side="left", padx=(8, 12))
        ttk.Button(ff, text="Заповнити журнал…", style="Accent.TButton", command=self.fill_journal).pack(side="left")
        self.btn_fill_list = ttk.Button(ff, text="Угоди без обратки (Excel)", command=self.export_no_obratka)
        self.btn_fill_undo = ttk.Button(ff, text="Скасувати останнє заповнення", command=self.undo_fill)
        self._fill_res = None

        self.status = ttk.Label(self, text="", foreground=C_MUTED, wraplength=1000)
        self.status.grid(row=1, column=0, sticky="w", pady=(10, 0))

    # ---------- заповнити журнал за рік ----------
    def fill_journal(self):
        from .. import backfill
        try:
            year = int(self.v_fill_year.get())
        except ValueError:
            self.status.configure(text="Рік — числом, наприклад 2026.", foreground=C_RED)
            return
        ctx = self.app.ctx
        report = ctx.settings.get("report_path") or ""
        if self.v_fill_rep.get() and not (report and os.path.isfile(report)):
            report = filedialog.askopenfilename(parent=self.app.root, title="Старий звіт постачання (Excel)",
                                                filetypes=[("Excel", "*.xlsx *.xlsm")]) or ""
            if report:
                ctx.settings["report_path"] = report
                ctx.settings.save()
        files_root = ctx.settings.get("files_root") or ""
        opts = dict(use_report=self.v_fill_rep.get() and bool(report), use_files=self.v_fill_files.get())
        if not (opts["use_report"] or opts["use_files"]):
            return
        if not ctx.deals.deals:
            if ask(self.app.root, "Немає копії CRM", "Угоди KeyCRM ще не завантажені — обратки не прив'яжуться до угод "
                   "і список «без обратки» буде порожній. Спершу «Оновити з CRM»?", ("Все одно продовжити", "Скасувати")) \
                    != "Все одно продовжити":
                return

        def preview(p):
            return backfill.run(year, ctx.journal, ctx.deals, files_root, report, ctx.suppliers, ctx.user, False, p, **opts)

        def after_preview(res):
            rep = res["report"] or {}
            folder = os.path.join(files_root, str(year), "Обратки з заводу")
            text = (f"Журнал за {year} рік — буде внесено:\n\n"
                    + (f"• зі старого звіту: {rep.get('new', 0)} (уже є {rep.get('skipped', 0)}, інших років "
                       f"{rep.get('other_year', 0)})\n" if opts["use_report"] else "")
                    + (f"• з папки обраток: {len(res['files_new'])} з {res['files_total']} файлів "
                       f"(решта вже в журналі); з них прив'яжуться до угод CRM {res['linked']}, без угоди {res['no_deal']}\n"
                       if opts["use_files"] else "")
                    + (f"  (папки «{folder}» не знайдено)\n" if opts["use_files"] and not res["files_total"] else "")
                    + f"\nУгод CRM {year} року без обратки після цього: {len(res['no_obratka'])} — їх список можна "
                      "вивантажити в Excel.\n\nЗ файлів обраток читаються суми — це може зайняти кілька хвилин.")
            if ask(self.app.root, "Заповнити журнал", text, ("Записати в журнал", "Скасувати")) != "Записати в журнал":
                self.status.configure(text="Нічого не записано.", foreground=C_MUTED)
                return
            self.app.worker.run(lambda p: backfill.run(year, ctx.journal, ctx.deals, files_root, report, ctx.suppliers,
                                                       ctx.user, True, p, **opts),
                                on_done=after_write, progress=lambda m: self.status.configure(text=m, foreground=C_MUTED),
                                on_error=lambda e: self.status.configure(text=f"Помилка: {e}", foreground=C_RED))

        def after_write(res):
            self._fill_res = res
            rep = res["report"] or {}
            self.app.journal_changed()
            self.btn_fill_list.pack(side="left", padx=(12, 0))
            self.btn_fill_undo.pack(side="left", padx=(8, 0))
            self.status.configure(text=f"Журнал за {res['year']}: зі звіту внесено {rep.get('new', 0)}, з папки обраток "
                                       f"{len(res['files_new'])} (до угод CRM {res['linked']}). Угод без обратки: "
                                       f"{len(res['no_obratka'])}.", foreground=C_MUTED)
        self.status.configure(text="Рахую, що буде внесено…", foreground=C_MUTED)
        self.app.worker.run(preview, on_done=after_preview, progress=lambda m: self.status.configure(text=m),
                            on_error=lambda e: self.status.configure(text=f"Помилка: {e}", foreground=C_RED))

    def export_no_obratka(self):
        res = self._fill_res
        if not res:
            return
        path = filedialog.asksaveasfilename(parent=self.app.root, title="Угоди без обратки", defaultextension=".xlsx",
                                            initialfile=f"Угоди без обратки {res['year']}.xlsx", filetypes=[("Excel", "*.xlsx")])
        if not path:
            return
        rows = [[(d.get("fields") or {}).get("launch_date") or (d.get("created_at") or "")[:10], d.get("client"),
                 d.get("title"), (d.get("fields") or {}).get("number") or "", d.get("status"), d.get("manager"),
                 d.get("sum"), d["key"]] for d in res["no_obratka"]]
        excel.export_rows([("Запуск", 12), ("Клієнт", 28), ("Угода", 40), ("№ замовлення", 18), ("Статус", 22),
                           ("Менеджер", 18), ("Сума", 12), ("Ключ CRM", 14)], rows, path, "Без обратки")
        open_path(path)

    def undo_fill(self):
        from .. import backfill
        res = self._fill_res
        if not res or ask(self.app.root, "Скасувати заповнення?", "Записи, внесені останнім заповненням, буде приховано "
                          "з журналу (позначка «замінено»). Файли обраток і угоди CRM не зміняться.",
                          ("Скасувати заповнення", "Ні")) != "Скасувати заповнення":
            return
        ctx = self.app.ctx

        def done(n):
            self._fill_res = None
            self.btn_fill_list.pack_forget()
            self.btn_fill_undo.pack_forget()
            self.app.journal_changed()
            self.status.configure(text=f"Скасовано: приховано записів {n}.", foreground=C_MUTED)
        self.app.worker.run(lambda p: backfill.undo(ctx.journal, res["batch"], ctx.user), on_done=done,
                            on_error=lambda e: self.status.configure(text=f"Помилка: {e}", foreground=C_RED))

    def publish_update(self):
        from .. import updater
        p = filedialog.askopenfilename(parent=self.app.root, title="Інсталятор нової версії",
                                       filetypes=[("Інсталятор", "Postachannia-Setup-*.exe"), ("Програми", "*.exe")])
        if not p:
            return
        folder = self.v_upd.get().strip() or self.app.update_dir()
        try:
            ver = updater.publish(p, folder, by=self.app.ctx.user)
        except (OSError, ValueError) as e:
            info(self.app.root, "Не вдалося опублікувати", str(e))
            return
        self.status.configure(text=f"Версію {ver} опубліковано в «{folder}». Інші ПК запропонують оновитися "
                                   "протягом години або при наступному запуску.")

    # ---------- хто що запускає ----------
    def _people(self) -> List[str]:
        out = list(self.app.ctx.settings.get("users", []))
        out += [u for u in self.app.team if u not in out]
        return out

    def _build_team(self):
        from .. import directions
        page = self.team_page
        for w in page.winfo_children():
            w.destroy()
        ttk.Label(page, text="Кожна людина бачить у «Запуску» й «Не запущено» угоди своїх воронок "
                             "(і ті, де воронку ще не обрано). «Усе» — бачить усі угоди. Спільно для всіх ПК.",
                  foreground=C_MUTED, wraplength=1100).grid(row=0, column=0, columnspan=20, sticky="w", pady=(0, 8))
        people = self._people()
        v_all = directions.VORONKY
        retail = [v for v in v_all if v.startswith("Р ")] + ["Доп. Продажи", "Прозоро"]
        other = [v for v in v_all if v not in retail]
        blocks = [[directions.ALL] + retail, other]   # два стовпчики, щоб усе вміщалося на екрані
        self._team_vars = {}
        width = len(people) + 2
        for b, rows in enumerate(blocks):
            c0 = b * width
            for j, person in enumerate(people, start=1):
                ttk.Label(page, text=person, font=FONT_B).grid(row=1, column=c0 + j, padx=10, pady=(0, 4))
            for i, d in enumerate(rows, start=2):
                ttk.Label(page, text=("Усе" if d == directions.ALL else d),
                          font=(FONT_B if d == directions.ALL else FONT_S)).grid(row=i, column=c0, sticky="w",
                                                                                 padx=((40 if b else 0), 16), pady=1)
                for j, person in enumerate(people, start=1):
                    have = self.app.team.get(person) or [directions.ALL]
                    v = tk.BooleanVar(value=d in have)
                    ttk.Checkbutton(page, variable=v).grid(row=i, column=c0 + j, pady=1)
                    self._team_vars[(person, d)] = v
        r = max(len(x) for x in blocks) + 2
        add = ttk.Frame(page)
        add.grid(row=r, column=0, columnspan=20, sticky="w", pady=(12, 0))
        self.v_new_person = tk.StringVar()
        ttk.Entry(add, textvariable=self.v_new_person, width=24).pack(side="left")
        ttk.Button(add, text="Додати людину", command=self._add_person).pack(side="left", padx=8)
        ttk.Button(add, text="Зберегти розподіл", style="Accent.TButton", command=self._save_team).pack(side="left", padx=(24, 0))

    def _add_person(self):
        name = self.v_new_person.get().strip()
        if name and name not in self._people():
            self.app.team[name] = ["усе"]
            self._build_team()
            self.cb_user.configure(values=self._people())

    def _save_team(self):
        from .. import directions
        team = {}
        for person in self._people():
            dirs = [d for d in [directions.ALL] + directions.VORONKY if self._team_vars.get((person, d)) and self._team_vars[(person, d)].get()]
            team[person] = [directions.ALL] if (directions.ALL in dirs or not dirs) else dirs
        try:
            directions.save_team(self.app.ctx.journal.folder, team)
        except OSError as e:
            self.status.configure(text=f"Не вдалося зберегти: {e}", foreground=C_RED)
            return
        self.app.team = team
        self.app.my_dirs = directions.mine(team, self.app.ctx.settings.get("user") or "")
        self._build_team()
        self.status.configure(text="Розподіл збережено для всіх ПК.", foreground=C_MUTED)

    def refresh(self):
        self.cb_crm.configure(values=sorted(self.app.ctx.deals.known_makers()))
        self.cb_user.configure(values=self._people())

    def _show_crm_name(self):
        s = self.app.ctx.supplier(self.v_s_name.get())
        self.v_s_crm.set((s or {}).get("crm") or "")

    def _browse(self, var):
        d = filedialog.askdirectory(parent=self.app.root, initialdir=var.get() or None)
        if d:
            var.set(os.path.normpath(d))

    def save(self):
        s = self.app.ctx.settings
        try:
            days = int(self.v_days.get())
        except ValueError:
            days = 180
        s.update({"user": self.v_user.get().strip(), "journal_dir": self.v_journal.get().strip(),
                  "files_root": self.v_files.get().strip(), "accounting_dir": self.v_acc.get().strip(), "sync_days": days,
                  "report_path": self.v_report.get().strip(), "mirror_enabled": bool(self.v_mirror_on.get()),
                  "mirror_path": self.v_mirror.get().strip(), "update_dir": self.v_upd.get().strip(),
                  "mobile_dir": self.v_mobile.get().strip()})
        if self.v_key.get().strip():
            s.set_api_key(self.v_key.get())
            self.v_key.set("")
        s.save()
        self.key_state.configure(text="Ключ збережено" if s.has_api_key() else "Ключ не вказано")
        self.app.apply_settings()
        self.status.configure(text="Збережено.")

    def test(self):
        def task(p):
            from ..crm import KeyCRM
            return len(KeyCRM(self.app.ctx.settings.api_key()).pipelines())
        self.app.worker.run(task, on_done=lambda n: self.status.configure(text=f"Зв’язок є: воронок у CRM — {n}."),
                            on_error=lambda e: self.status.configure(text=f"Немає зв’язку: {e}", foreground=C_RED))

    @staticmethod
    def _default_mirror(s) -> str:
        base = s.get("report_path") or ""
        folder = os.path.dirname(base) if base else s.get("accounting_dir") or ""
        return os.path.join(folder, "Звіт постачання (з програми).xlsx") if folder else ""

    def _browse_mirror(self):
        p = filedialog.asksaveasfilename(parent=self.app.root, title="Куди дублювати звіт", defaultextension=".xlsx",
                                         initialfile=os.path.basename(self.v_mirror.get() or "Звіт постачання (з програми).xlsx"),
                                         filetypes=[("Excel", "*.xlsx")], confirmoverwrite=False)
        if p:
            self.v_mirror.set(os.path.normpath(p))

    def _pick_gdrive_root(self) -> str:
        """Google Диск не знайшовся сам — людина показує папку «Мій диск» вручну (запам'ятовується)."""
        from .. import gdrive
        if ask(self.app.root, "Де Google Диск?",
               "Не знайшов папку Google Диска на цьому ПК автоматично.\n\n"
               "Якщо Google Drive для комп'ютера встановлено — покажіть папку «Мій диск» (у Провіднику це "
               "зазвичай диск G: → «Мій диск»).\n\nЯкщо не встановлено — встановіть з google.com/drive/download, "
               "увійдіть у спільний акаунт фірми і натисніть ще раз.", ("Показати папку", "Скасувати")) != "Показати папку":
            return ""
        d = filedialog.askdirectory(parent=self.app.root, title="Папка «Мій диск» Google Диска")
        if not d:
            return ""
        d = os.path.normpath(d)
        s = self.app.ctx.settings
        s["gdrive_root"] = d
        s.save()
        gdrive.set_custom_root(d)
        return d

    def journal_to_gdrive(self):
        """Перенести журнал із сервера на Google Диск: кожна зміна з будь-якого ПК пишеться одразу туди."""
        from .. import gdrive
        dst = gdrive.journal_folder()
        if not dst:
            root = self._pick_gdrive_root()
            if not root:
                return
            dst = gdrive.journal_folder()
        src = self.app.ctx.journal.folder
        if os.path.normcase(os.path.abspath(src)) == os.path.normcase(os.path.abspath(dst)):
            info(self.app.root, "Журнал на Google Диску", f"Журнал уже тут: {dst}")
            return
        if ask(self.app.root, "Журнал на Google Диск",
               f"Скопіювати журнал\n  з «{src}»\n  у «{dst}»\nі працювати з ним там?\n\n"
               "• Кожна зміна з будь-якого ПК одразу записується на Google Диск — сервер не потрібен.\n"
               "• На інших ПК має стояти Google Drive для комп'ютера з тим самим акаунтом фірми — "
               "«Постачання» там сама перейде на Google Диск при наступному запуску.\n"
               "• Стара папка лишається як резервна копія.",
               ("Перенести", "Скасувати")) != "Перенести":
            return

        def task(progress):
            return gdrive.move_journal(src, dst, progress)

        def done(n):
            s = self.app.ctx.settings
            s["journal_dir"] = dst
            mirror = s.get("mirror_path") or ""
            if not mirror or not mirror.startswith(os.path.dirname(dst)):
                s["mirror_path"] = os.path.join(os.path.dirname(dst), "Звіт постачання (з програми).xlsx")
                s["mirror_enabled"] = True
            s.save()
            self.v_journal.set(dst)
            self.v_mirror.set(s["mirror_path"])
            self.v_mirror_on.set(bool(s.get("mirror_enabled")))
            self.app.apply_settings()
            self.app.run_mirror()
            self.status.configure(text=f"Журнал перенесено на Google Диск ({n} файлів): {dst}. "
                                       "Звіт Excel поруч оновлюється після кожної зміни.")

        self.app.set_status("Копіюю журнал на Google Диск…")
        self.app.worker.run(task, on_done=done, progress=self.app.set_status,
                            on_error=lambda e: info(self.app.root, "Не вдалося перенести", str(e)))

    def _to_gdrive(self):
        """Звіт і папку бухгалтерії — у «Мій диск» Google Диска: доступ з будь-якого ПК і телефону."""
        from .. import gdrive
        folder = gdrive.default_folder()
        if not folder:
            if not self._pick_gdrive_root():
                return
            folder = gdrive.default_folder()
        self.v_mirror.set(os.path.join(folder, "Звіт постачання (з програми).xlsx"))
        self.v_mirror_on.set(True)
        self.v_acc.set(os.path.join(folder, "Бухгалтерія"))
        self.v_mobile.set(os.path.join(folder, "Телефон логіста"))
        # одразу зберегти й записати звіт — не чекати «Зберегти налаштування»
        st = self.app.ctx.settings
        st.update({"mirror_enabled": True, "mirror_path": self.v_mirror.get(), "accounting_dir": self.v_acc.get(),
                   "mobile_dir": self.v_mobile.get()})
        st.save()
        os.makedirs(folder, exist_ok=True)
        self.status.configure(text=f"Створюю Excel-звіт на Google Диску: {self.v_mirror.get()}…", foreground=C_MUTED)
        self.app.run_mirror(on_done=lambda e: self.status.configure(
            text=(f"Готово: Excel-звіт журналу — «{st['mirror_path']}». Він оновлюється після кожної зміни "
                  "(і з інших ПК). Вмикайте це лише на одному ПК." if not e else f"Не вдалося створити звіт: {e}"),
            foreground=C_MUTED if not e else C_RED))

    def _mirror_now(self):
        s = self.app.ctx.settings
        s.update({"mirror_enabled": bool(self.v_mirror_on.get()), "mirror_path": self.v_mirror.get().strip()})
        s.save()
        if not s["mirror_path"]:
            self.status.configure(text="Вкажіть файл, куди дублювати звіт.", foreground=C_RED)
            return
        self.status.configure(text="Оновлюю звіт…", foreground=C_MUTED)
        self.app.run_mirror(on_done=lambda e: self.status.configure(
            text=(f"Звіт оновлено: {s['mirror_path']}" if not e else f"Не вдалося: {e}"),
            foreground=C_MUTED if not e else C_RED))

    def _browse_report(self):
        p = filedialog.askopenfilename(parent=self.app.root, title="Звіт постачання (Excel)",
                                       filetypes=[("Excel", "*.xlsx *.xlsm"), ("Усі файли", "*.*")])
        if p:
            self.v_report.set(os.path.normpath(p))
            self.app.ctx.settings["report_path"] = self.v_report.get()
            self.app.ctx.settings.save()

    def import_report(self, p: str = ""):
        if p and not os.path.isfile(p):
            self.status.configure(text=f"Файл звіту не знайдено: {p}", foreground=C_RED)
            return
        if not p:
            p = filedialog.askopenfilename(parent=self.app.root, title="Звіт постачання (Excel)", filetypes=[("Excel", "*.xlsx")])
        if not p:
            return
        self.app.ctx.settings["report_path"] = p
        self.app.ctx.settings.save()
        self.status.configure(text="Переношу звіт у журнал… (кілька тисяч рядків — до хвилини)", foreground=C_MUTED)
        ctx = self.app.ctx

        def task(progress):
            return excel.import_report(p, ctx.journal, ctx.deals, [x["name"] for x in ctx.suppliers], ctx.user, progress)
        self.app.worker.run(task, on_done=lambda st: (self.app.journal_changed(), self.status.configure(
            text=f"Перенесено: нових {st['new']}, уже були {st['skipped']}, прив’язано до угод CRM {st['linked']}.")),
                            on_error=lambda e: self.status.configure(text=f"Помилка: {e}", foreground=C_RED),
                            progress=lambda m: self.status.configure(text=m))

    def save_supplier(self):
        from ..recognize import save_override
        name, crm = self.v_s_name.get().strip(), self.v_s_crm.get().strip()
        if not name:
            return
        save_override(self.app.overrides_path, name, crm=crm or None)
        self.app.reload_suppliers()
        warn = "" if not crm or crm in self.app.ctx.deals.known_makers() else \
            " Увага: такого значення ще немає в угодах CRM — перевірте, що воно є у списку «Виробник»."
        self.status.configure(text=f"«{name}» → «{crm}» збережено для всіх ПК.{warn}")


class ScrollArea(ttk.Frame):
    """Прокручувана сторінка: вміст — у self.inner; коліщатко миші працює, коли курсор над нею."""

    def __init__(self, master):
        super().__init__(master)
        # мала «бажана» висота: інакше вікно розтягується під увесь вміст і низ ховається за край екрана
        self.cv = tk.Canvas(self, highlightthickness=0, bd=0, bg="#ffffff", height=px(200), width=px(400))
        sb = ttk.Scrollbar(self, orient="vertical", command=self.cv.yview)
        self.inner = ttk.Frame(self.cv)
        self.inner.bind("<Configure>", lambda e: self.cv.configure(scrollregion=self.cv.bbox("all")))
        self._win = self.cv.create_window(0, 0, window=self.inner, anchor="nw")
        self.cv.bind("<Configure>", lambda e: self.cv.itemconfigure(
            self._win, width=max(e.width, self.inner.winfo_reqwidth())))
        self.cv.configure(yscrollcommand=sb.set)
        self.cv.pack(side="left", fill="both", expand=True)
        sb.pack(side="right", fill="y")
        self.bind("<Enter>", self._on)
        self.bind("<Leave>", self._off)

    def _inside(self) -> bool:
        x, y = self.winfo_pointerxy()
        w = self.winfo_containing(x, y)
        return bool(w) and str(w).startswith(str(self))

    def _on(self, e=None):
        self.cv.bind_all("<MouseWheel>", self._wheel)

    def _off(self, e=None):
        if not self._inside():
            self.cv.unbind_all("<MouseWheel>")

    def _wheel(self, e):
        if not self._inside():
            return
        if self.inner.winfo_reqheight() > self.cv.winfo_height():
            self.cv.yview_scroll(int(-e.delta / 120) * 3, "units")
