"""Сторінка «Приходи»: три вкладки.
1. «Очікуємо» — що ще не приїхало, за орієнтовною готовністю; фільтр за заводом; «Перепитала завод»
   (що сказав завод + нова дата), «Прийшло», «Недовіз».
2. «Відвантаження» — лист заводу (PDF, Excel, фото, скріншот або список номерів) → чиє це замовлення;
   «коли буде машина» → машина в приходи тижня.
3. «Машини тижня» — підтверджений прихід по днях; біля кожної машини — чекліст комплектації
   (що приїхало, що ні → недовіз), можна додати в машину замовлення, якого не було в листі.
"""
import datetime
import os
import tkinter as tk
from tkinter import filedialog, ttk
from typing import List, Optional

from .. import excel, loads, service
from ..journal import order_label, record_color, today, what_label
from ..trucks import CARRIERS, DELIVERY, Trucks, day_label, default_positions, week_start
from .cards import CardList
from .common import (BAD_DATE, C_ACCENT, C_DROP_BG, C_MUTED, C_RED, FONT_B, FONT_H, FONT_S, DropZone, fmt_date,
                     fmt_money, info, open_path, parse_ui_date, px, try_date)

try:
    from tkinterdnd2 import DND_FILES
except ImportError:
    DND_FILES = None

ALL = "Усі заводи"
ORANGE = "#c27c0e"
BLUE = "#2f6fd6"


def deal_label(r: dict) -> str:
    title, client = (r.get("deal_title") or "").strip(), (r.get("client") or "").strip()
    if not client or client.lower() in title.lower():
        return title or client
    return f"{client} · {title}"


def crm_label(d: dict) -> str:
    """Угода KeyCRM коротко: «Скиба Ігор · Тераса … · Запуск в роботу»."""
    client, title = (d.get("client") or "").strip(), (d.get("title") or "").strip()
    head = title if not client or client.lower() in title.lower() else f"{client} · {title}"
    return " · ".join(p for p in (head, d.get("status")) if p)


def crm_item(app, number: str, deals: List[dict]) -> dict:
    """Картка для номера, якого немає в журналі, але є в угоді KeyCRM (з позначкою заводу TR24-, 01-, 45- теж)."""
    d = deals[0]
    sub = "у журналі немає · знайдено в CRM: " + crm_label(d)
    if len(deals) > 1:
        sub += f"\nще угод з цим номером: {len(deals) - 1}"
    details = [("Угода CRM", crm_label(x)) for x in deals[:5]] + \
              [("№ у CRM", str((d.get("fields") or {}).get("number") or "")), ("Менеджер", d.get("manager") or "")]
    actions = [("в CRM ↗", lambda k=d["key"]: app.open_in_crm(k)),
               ("Відкрити угоду (внести обратку)", lambda k=d["key"]: app.open_deal(k))]
    return {"id": f"c{number}", "title": f"№ {number} · {d.get('client') or d.get('title') or '—'}", "sub": sub,
            "right": "з CRM", "right_sub": d.get("pipeline") or "", "stripe": BLUE, "details": details,
            "actions": actions}


def _days(iso: Optional[str]) -> Optional[int]:
    try:
        return (datetime.date.fromisoformat(iso[:10]) - datetime.date.today()).days
    except (TypeError, ValueError):
        return None


def _pending(app) -> List[dict]:
    """Запущене й ще не приїхало (без складу й записів, що чекають уточнення)."""
    return [r for r in app.journal_cache()
            if not r.get("arrival_date") and (r.get("kind") or "obratka") not in ("stock", "paint")
            and record_color(r) == "green"]


class ArrivalsTab(ttk.Frame):
    def __init__(self, master, app):
        super().__init__(master, padding=px(12), style="Card.TFrame")
        self.app = app
        self.rowconfigure(0, weight=1)
        self.columnconfigure(0, weight=1)
        nb = ttk.Notebook(self)
        nb.grid(row=0, column=0, sticky="nsew")
        from .week_page import WeekPage
        self.waiting = WaitingPage(nb, app)
        self.loading = LoadingPage(nb, app, on_truck=self._truck_added)
        self.week = WeekPage(nb, app)
        nb.add(self.waiting, text="  Очікуємо  ")
        nb.add(self.loading, text="  Відвантаження  ")
        nb.add(self.week, text="  Машини тижня  ")
        nb.bind("<<NotebookTabChanged>>", lambda e: self.refresh())
        self.nb = nb

    def _truck_added(self, truck: dict):
        self.week.show_week_of(truck["date"])
        self.nb.select(2)

    def refresh(self):
        tab = self.nb.index(self.nb.select()) if self.nb.select() else 0
        if tab == 0:
            self.waiting.refresh()
        elif tab == 1:
            self.loading.refresh_suppliers()
        else:
            self.week.refresh()


# =====================================================================
class WaitingPage(ttk.Frame):
    def __init__(self, master, app):
        super().__init__(master, padding=(px(6), px(12), px(6), px(6)))
        self.app = app
        top = ttk.Frame(self)
        top.pack(fill="x")
        self.v_sup = tk.StringVar(value=ALL)
        self.cb_sup = ttk.Combobox(top, textvariable=self.v_sup, state="readonly", width=24)
        self.cb_sup.pack(side="left")
        self.cb_sup.bind("<<ComboboxSelected>>", lambda e: self.refresh())
        self.v_q = tk.StringVar()
        ttk.Label(top, text="Пошук").pack(side="left", padx=(16, 6))
        e = ttk.Entry(top, textvariable=self.v_q, width=22)
        e.pack(side="left")
        self.v_q.trace_add("write", lambda *a: self._debounce())
        ttk.Button(top, text="Копіювати список для заводу", command=self.copy_for_factory).pack(side="right")
        self.summary = ttk.Label(self, text="", foreground=C_MUTED, font=FONT_S)
        self.summary.pack(anchor="w", pady=(8, 4))
        self.list = CardList(self, expand_on_click=True, bg=C_DROP_BG, empty_text="Нічого не очікуємо.")
        self.list.pack(fill="both", expand=True)
        self._recs = []

    def _debounce(self):
        if getattr(self, "_db", None):
            self.after_cancel(self._db)
        self._db = self.after(250, self.refresh)

    def refresh(self):
        recs = _pending(self.app)
        sups = sorted({r.get("supplier") or "—" for r in recs})
        self.cb_sup.configure(values=[ALL] + sups)
        if self.v_sup.get() not in [ALL] + sups:
            self.v_sup.set(ALL)
        sup, q = self.v_sup.get(), self.v_q.get().strip().lower()
        if sup != ALL:
            recs = [r for r in recs if (r.get("supplier") or "—") == sup]
        if q:
            recs = [r for r in recs if q in " ".join(str(r.get(k) or "") for k in
                                                     ("number", "number_full", "deal_title", "client", "supplier", "note")).lower()]
        self._recs = recs
        t = today()
        week = (datetime.date.today() + datetime.timedelta(days=7)).isoformat()
        groups = [("Прострочено", C_RED, lambda r: r.get("ready_date") and r["ready_date"] < t),
                  ("Сьогодні", C_ACCENT, lambda r: r.get("ready_date") == t),
                  ("Найближчі 7 днів", None, lambda r: r.get("ready_date") and t < r["ready_date"] <= week),
                  ("Пізніше", None, lambda r: r.get("ready_date") and r["ready_date"] > week),
                  ("Без дати готовності", C_MUTED, lambda r: not r.get("ready_date"))]
        items = []
        for gi, (title, color, cond) in enumerate(groups):
            part = sorted([r for r in recs if cond(r)], key=lambda r: (r.get("ready_date") or "", r.get("supplier") or ""))
            if not part:
                continue
            items.append({"id": f"h{gi}", "header": f"{title} ({len(part)})", "color": color})
            items += [self._card(r) for r in part]
        self.list.set_items(items, keep_scroll=True)
        overdue = sum(1 for r in recs if r.get("ready_date") and r["ready_date"] < t)
        self.summary.configure(text=f"Очікуємо {len(recs)}" + (f" · прострочено {overdue}" if overdue else "") +
                                    " · клік по блоку — подробиці й дії")

    def _card(self, r: dict) -> dict:
        d = _days(r.get("ready_date"))
        if d is None:
            right_sub = ""
        elif d < 0:
            right_sub = f"прострочено {-d} дн."
        elif d == 0:
            right_sub = "сьогодні"
        else:
            right_sub = f"через {d} дн."
        sub = deal_label(r)
        what = " · ".join(x for x in (order_label(r), what_label(r)) if x)
        if what:
            sub += f" · {what}"
        if r.get("status") == "недовіз" and r.get("shortages"):
            sh = r["shortages"][-1]
            sub += f"\n⚠ недовіз {fmt_date(sh.get('at'))}: {sh.get('missing') or 'частина не приїхала'}"
        notes = r.get("factory_notes") or []
        if notes:
            n = notes[-1]
            sub += f"\n☎ {fmt_date(n['at'])} {n.get('by') or ''}: {n.get('text') or '—'}" + \
                   (f" (нова дата {fmt_date(n['new_ready'])})" if n.get("new_ready") else "")
        num = f"№ {r['number']}" if r.get("number") else ("без обратки" if r.get("kind") == "no_doc" else "№ —")
        details = [("Замовник / угода", deal_label(r)), ("Що", what_label(r)), ("Сума", f"{fmt_money(r.get('sum_uah'))} грн"),
                   ("Запущено", fmt_date(r.get("launch_date"))), ("Готовність", fmt_date(r.get("ready_date"))),
                   ("Хто запускав", r.get("launched_by")), ("Примітка", r.get("note")), ("Доставка / монтаж", r.get("delivery"))]
        for n in notes[-5:]:
            details.append((f"☎ {fmt_date(n['at'])}", f"{n.get('by') or ''}: {n.get('text') or '—'}" +
                            (f" → {fmt_date(n['new_ready'])}" if n.get("new_ready") else "")))
        actions = [("Перепитала завод / нова дата", lambda i=r["id"]: self.ask_factory(i)),
                   ("Прийшло сьогодні", lambda i=r["id"]: self.arrived([i], today())),
                   ("Прийшло іншою датою", lambda i=r["id"]: self.arrived_other(i)),
                   ("Недовіз", lambda i=r["id"]: self.arrived([i], today(), short=True))]
        if r.get("deal_key"):
            actions.append(("Відкрити угоду", lambda k=r["deal_key"]: self.app.open_deal(k)))
            actions.append(("в CRM ↗", lambda k=r["deal_key"]: self.app.open_in_crm(k)))
        return {"id": r["id"], "title": f"{r.get('supplier') or '—'} · {num}", "sub": sub,
                "right": fmt_date(r.get("ready_date")) or "—", "right_sub": right_sub,
                "stripe": C_RED if d is not None and d < 0 else C_ACCENT, "details": details, "actions": actions}

    # ---------- дії ----------
    def ask_factory(self, rec_id: str):
        r = self.app.ctx.journal.get(rec_id)
        if not r:
            return
        res = FactoryAnswerDialog(self.app, r).result
        if res:
            service.factory_answer(self.app.ctx, r, res["text"], res["ready"])
            self.app.journal_changed()

    def arrived(self, ids: List[str], date: str, short: bool = False):
        recs = [r for r in (self.app.ctx.journal.get(i) for i in ids) if r]
        if not recs:
            return

        def task(progress):
            errs = []
            for r in recs:
                errs += service.mark_arrived(self.app.ctx, r, date, short, progress)
            return errs

        def done(errs):
            self.app.journal_changed()
            self.app.set_status(f"Позначено: {len(recs)}" + (" (недовіз)" if short else " — прийшло"))
            if errs:
                info(self.app.root, "Зауваження KeyCRM", "\n".join("• " + e for e in errs))
        self.app.worker.run(task, on_done=done, on_error=lambda e: info(self.app.root, "Помилка", str(e)),
                            progress=self.app.set_status)

    def arrived_other(self, rec_id: str):
        d = ask_date(self.app, "Дата приходу", today())
        if d:
            self.arrived([rec_id], d)

    def copy_for_factory(self):
        recs = sorted(self._recs, key=lambda r: (r.get("supplier") or "", r.get("ready_date") or ""))
        if not recs:
            return
        lines, cur = [], None
        for r in recs:
            if r.get("supplier") != cur:
                cur = r.get("supplier")
                lines.append(f"\n{cur}:")
            lines.append(f"№ {r.get('number') or '—'} — {deal_label(r)}, готовність {fmt_date(r.get('ready_date')) or 'не вказана'}")
        text = "\n".join(lines).strip()
        self.app.root.clipboard_clear()
        self.app.root.clipboard_append(text)
        self.app.set_status(f"Скопійовано {len(recs)} рядків — вставте заводу в месенджер (Ctrl+V).")


def ask_date(app, title: str, initial: Optional[str] = None) -> Optional[str]:
    win = tk.Toplevel(app.root)
    win.title(title)
    win.transient(app.root)
    win.grab_set()
    v = tk.StringVar(value=fmt_date(initial or today()))
    res = {}
    ttk.Label(win, text="Дата (наприклад, 21.11.2026)").pack(padx=16, pady=(14, 4), anchor="w")
    e = ttk.Entry(win, textvariable=v, width=16)
    e.pack(padx=16, anchor="w")
    e.focus_set()

    def ok(*_):
        d = try_date(v.get())
        if d and d != BAD_DATE:
            res["d"] = d
            win.destroy()
    ttk.Button(win, text="OK", style="Accent.TButton", command=ok).pack(padx=16, pady=12, anchor="e")
    e.bind("<Return>", ok)
    win.wait_window()
    return res.get("d")


class FactoryAnswerDialog(tk.Toplevel):
    """«Перепитала завод»: що сказали + (за потреби) нова дата готовності."""

    def __init__(self, app, rec: dict):
        super().__init__(app.root)
        self.result = None
        self.title("Перепитала завод")
        self.transient(app.root)
        pad = {"padx": 16}
        ttk.Label(self, text=f"{rec.get('supplier')} · № {rec.get('number') or '—'}", font=FONT_H).grid(
            row=0, column=0, columnspan=2, sticky="w", pady=(14, 2), **pad)
        ttk.Label(self, text=f"{deal_label(rec)} · зараз готовність {fmt_date(rec.get('ready_date')) or 'не вказана'}",
                  foreground=C_MUTED, font=FONT_S).grid(row=1, column=0, columnspan=2, sticky="w", **pad)
        ttk.Label(self, text="Що сказав завод").grid(row=2, column=0, sticky="w", pady=(12, 4), **pad)
        self.v_text = tk.StringVar()
        e = ttk.Entry(self, textvariable=self.v_text, width=52)
        e.grid(row=3, column=0, columnspan=2, sticky="ew", **pad)
        ttk.Label(self, text="Нова дата готовності (якщо змінилась)").grid(row=4, column=0, sticky="w", pady=(12, 4), **pad)
        self.v_date = tk.StringVar(value=fmt_date(rec.get("ready_date")))
        ttk.Entry(self, textvariable=self.v_date, width=16).grid(row=5, column=0, sticky="w", **pad)
        self.err = ttk.Label(self, text="", foreground=C_RED, font=FONT_S)
        self.err.grid(row=6, column=0, columnspan=2, sticky="w", **pad)
        bar = ttk.Frame(self)
        bar.grid(row=7, column=0, columnspan=2, sticky="e", pady=(8, 14), **pad)
        ttk.Button(bar, text="Скасувати", command=self.destroy).pack(side="right", padx=(6, 0))
        ttk.Button(bar, text="Зберегти", style="Accent.TButton", command=self._ok).pack(side="right")
        self.bind("<Return>", lambda ev: self._ok())
        self.bind("<Escape>", lambda ev: self.destroy())
        e.focus_set()
        self.grab_set()
        self.wait_window()

    def _ok(self):
        text, raw = self.v_text.get().strip(), self.v_date.get().strip()
        ready = try_date(raw) if raw else None
        if ready == BAD_DATE:
            self.err.configure(text="Не розумію дату. Приклад: 21.11.2026")
            return
        if not text and not ready:
            self.err.configure(text="Напишіть, що сказав завод.")
            return
        self.result = {"text": text, "ready": ready}
        self.destroy()


# =====================================================================
class LoadingPage(ttk.Frame):
    """Лист заводу → розшифровка: № → чиє замовлення, що, розміри скла."""

    def __init__(self, master, app, on_truck=None):
        super().__init__(master, padding=(px(6), px(12), px(6), px(6)))
        self.app = app
        self.on_truck = on_truck
        self.columnconfigure(1, weight=1)
        self.rowconfigure(0, weight=1)
        left = ttk.Frame(self)
        left.grid(row=0, column=0, sticky="nsw", padx=(0, px(14)))
        ttk.Label(left, text="Завод", font=FONT_B).pack(anchor="w")
        self.v_sup = tk.StringVar()
        self.cb_sup = ttk.Combobox(left, textvariable=self.v_sup, width=30)
        self.cb_sup.pack(anchor="w", pady=(4, 10), fill="x")
        self.drop = DropZone(left, on_click=self.choose_file, height=96)
        self.drop.title = "Перетягніть лист заводу"
        self.drop.configure(width=px(380))
        self.drop.pack(fill="x")
        self.drop.set_enabled(True)
        if DND_FILES:
            self.drop.drop_target_register(DND_FILES)
            self.drop.dnd_bind("<<Drop>>", self._on_drop)
        ttk.Label(left, text="…або вставте номери замовлень (через кому, пробіл чи з нового рядка):",
                  foreground=C_MUTED, font=FONT_S, wraplength=px(370)).pack(anchor="w", pady=(12, 4))
        self.txt = tk.Text(left, height=7, width=40, font=FONT_S, relief="flat", highlightthickness=1,
                           highlightbackground="#cfd9c5", highlightcolor=C_ACCENT, wrap="word")
        self.txt.pack(fill="x")
        ttk.Button(left, text="Розшифрувати", style="Accent.TButton", command=self.decode_text).pack(anchor="w", pady=(8, 0))
        self.status = ttk.Label(left, text="", foreground=C_MUTED, font=FONT_S, wraplength=px(370), justify="left")
        self.status.pack(anchor="w", pady=(10, 0))

        right = ttk.Frame(self)
        right.grid(row=0, column=1, sticky="nsew")
        right.rowconfigure(1, weight=1)
        right.columnconfigure(0, weight=1)
        self.res_title = ttk.Label(right, text="Розшифровка з’явиться тут", font=FONT_B)
        self.res_title.grid(row=0, column=0, sticky="w", pady=(0, 6))
        self.list = CardList(right, expand_on_click=True, bg=C_DROP_BG,
                             empty_text="Оберіть завод і перетягніть лист, який він надіслав, — PDF, Excel, фото "
                                        "чи скріншот. Або вставте номери ліворуч.")
        self.list.grid(row=1, column=0, sticky="nsew")
        bar = ttk.Frame(right)
        bar.grid(row=2, column=0, sticky="ew", pady=(8, 0))
        ttk.Label(bar, text="Машина буде:", font=FONT_B).pack(side="left")
        self.v_truck = tk.StringVar(value=fmt_date(today()))
        ttk.Entry(bar, textvariable=self.v_truck, width=11).pack(side="left", padx=(6, 6))
        self.v_dtype = tk.StringVar(value=DELIVERY["warehouse"][0])
        ttk.Combobox(bar, textvariable=self.v_dtype, values=[v[0] for k, v in DELIVERY.items() if k not in CARRIERS],
                     state="readonly", width=18).pack(side="left", padx=(0, 6))
        ttk.Button(bar, text="Додати машину в приходи тижня", style="Accent.TButton", command=self.add_truck).pack(side="left")
        self.btn_copy = ttk.Button(bar, text="Копіювати", command=self.copy_text)
        self.btn_copy.pack(side="right")
        self.btn_xlsx = ttk.Button(bar, text="Excel / друк", command=self.export)
        self.btn_xlsx.pack(side="right", padx=6)
        self.btn_arr = ttk.Button(bar, text="Усе «прийшло»", command=self.arrive_all)
        self.btn_arr.pack(side="right")
        self._result = None
        self._sizes = {}
        self._source = ""

    def refresh_suppliers(self):
        names = sorted({r.get("supplier") for r in self.app.journal_cache() if r.get("supplier") and r.get("number")})
        self.cb_sup.configure(values=names)

    # ---------- вхід ----------
    def _on_drop(self, event):
        files = [f for f in self.app.root.tk.splitlist(event.data) if os.path.isfile(f)]
        if files:
            self.decode_file(files[0])

    def choose_file(self):
        p = filedialog.askopenfilename(parent=self.app.root, title="Лист заводу",
                                       filetypes=[("Документи", "*.pdf *.xls *.xlsx *.jpg *.jpeg *.png *.webp *.docx"),
                                                  ("Усі файли", "*.*")])
        if p:
            self.decode_file(p)

    def decode_text(self):
        text = self.txt.get("1.0", "end").strip()
        if not text:
            self.status.configure(text="Вставте номери або перетягніть файл.")
            return
        self._source = "вставлений список"
        self._decode(lambda progress: {"text": text, "ocr": False, "errors": []}, typed=True)

    def decode_file(self, path: str):
        self._source = os.path.basename(path)
        self.status.configure(text=f"Читаю «{self._source}»… (фото — до 20 с)")
        self._decode(lambda progress: loads.read_text(path))

    def _decode(self, read, typed: bool = False):
        sup = self.v_sup.get().strip() or None
        records = list(self.app.journal_cache())
        deals = list(self.app.ctx.deals.deals.values())

        def task(progress):
            src = read(progress)
            res = loads.match(src["text"], records, sup, typed=typed)
            # чого немає в журналі (програму ввели недавно) — шукаємо в KeyCRM за основним номером
            res["crm"] = loads.find_in_crm(res["unknown"], deals)
            res["ocr"], res["errors"] = src.get("ocr"), src.get("errors") or []
            res["sizes"] = loads.sizes_for([x["record"] for x in res["rows"]], progress)
            return res
        self.app.worker.run(task, on_done=self._show, on_error=lambda e: self.status.configure(text=f"Помилка: {e}"),
                            progress=lambda m: self.status.configure(text=m))

    # ---------- результат ----------
    def _show(self, res: dict):
        self._result, self._sizes = res, res.get("sizes") or {}
        rows = res["rows"]
        items = []
        for x in rows:
            r = x["record"]
            sizes = self._sizes.get(r["id"]) or []
            sub = deal_label(r) + (f" · {what_label(r)}" if what_label(r) else "")
            if sizes:
                sub += "\n" + ", ".join(sizes[:8]) + (" …" if len(sizes) > 8 else "")
            if x["other_supplier"]:
                sub += f"\n⚠ це обратка іншого заводу: {r.get('supplier')}"
            arrived = r.get("arrival_date")
            details = [("Замовник / угода", deal_label(r)), ("Що", what_label(r)), ("Сума", f"{fmt_money(r.get('sum_uah'))} грн"),
                       ("Запущено", fmt_date(r.get("launch_date"))), ("Готовність", fmt_date(r.get("ready_date"))),
                       ("Прихід", fmt_date(arrived)), ("Розміри з обратки", ", ".join(sizes) or "—"), ("Примітка", r.get("note"))]
            actions = []
            if not arrived:
                actions.append(("Прийшло сьогодні", lambda i=r["id"]: self.arrive([i])))
            if r.get("deal_key"):
                actions.append(("Відкрити угоду", lambda k=r["deal_key"]: self.app.open_deal(k)))
                actions.append(("в CRM ↗", lambda k=r["deal_key"]: self.app.open_in_crm(k)))
            items.append({"id": r["id"], "title": f"№ {r.get('number')} · {r.get('supplier')}", "sub": sub,
                          "right": ("приїхало " + fmt_date(arrived)) if arrived else (fmt_date(r.get("ready_date")) or "—"),
                          "right_sub": "" if arrived else "готовність",
                          "stripe": ORANGE if x["other_supplier"] else ("#1d2618" if arrived else C_ACCENT),
                          "details": details, "actions": actions})
        crm = res.get("crm") or {}
        for n in sorted(res["unknown"], key=lambda x: not crm.get(x)):   # спершу знайдені в CRM
            found = crm.get(n) or []
            if found:
                items.append(crm_item(self.app, n, found))
            else:
                items.append({"id": f"u{n}", "title": f"№ {n}", "stripe": C_RED,
                              "sub": "немає ні в журналі, ні в CRM — перепитайте завод або внесіть обратку"})
        self.list.set_items(items)
        sup = self.v_sup.get().strip()
        in_crm = sum(1 for n in res["unknown"] if crm.get(n))
        nowhere = len(res["unknown"]) - in_crm
        self.res_title.configure(text=f"{sup or 'Усі заводи'} · {self._source} · у журналі {len(rows)}"
                                      + (f", лише в CRM {in_crm}" if in_crm else "")
                                      + (f", невідомих {nowhere}" if nowhere else ""))
        msg = []
        if res.get("ocr"):
            msg.append("Текст розпізнано з картинки — перевірте номери.")
        msg += res.get("errors") or []
        if not rows and not res["unknown"]:
            msg.append("У листі не знайдено жодного номера замовлення.")
        self.status.configure(text=" ".join(msg) or "Готово.")

    def _pending_ids(self) -> List[str]:
        return [x["record"]["id"] for x in (self._result or {}).get("rows", []) if not x["record"].get("arrival_date")]

    def arrive(self, ids: List[str]):
        recs = [r for r in (self.app.ctx.journal.get(i) for i in ids) if r]

        def task(progress):
            errs = []
            for r in recs:
                errs += service.mark_arrived(self.app.ctx, r, today(), False, progress)
            return errs

        def done(errs):
            self.app.journal_changed()
            for r in (self._result or {}).get("rows", []):
                if r["record"]["id"] in ids:
                    r["record"]["arrival_date"] = today()
            self._show(self._result)
            if errs:
                info(self.app.root, "Зауваження KeyCRM", "\n".join("• " + e for e in errs))
        self.app.worker.run(task, on_done=done, on_error=lambda e: info(self.app.root, "Помилка", str(e)),
                            progress=lambda m: self.status.configure(text=m))

    def add_truck(self):
        res = self._result
        if not res or not (res.get("rows") or res.get("unknown")):
            info(self.app.root, "Спершу розшифровка", "Оберіть завод і розшифруйте лист заводу — тоді додавайте машину.")
            return
        date = try_date(self.v_truck.get())
        if not date or date == BAD_DATE:
            info(self.app.root, "Дата машини", "Не розумію дату. Приклад: 23.11.2026")
            return
        sup = self.v_sup.get().strip() or (res["rows"][0]["record"].get("supplier") if res["rows"] else "") or "Завод"
        ids = [x["record"]["id"] for x in res["rows"] if not x["record"].get("arrival_date")]
        t = Trucks(self.app.ctx.journal.folder)
        kind = next((k for k, v in DELIVERY.items() if v[0] == self.v_dtype.get()), "warehouse")
        truck = t.save(t.new(self.app.ctx.user, date, sup, ids, self._source, res.get("unknown"), delivery=kind),
                       self.app.ctx.user,
                       f"машина {sup} на {date}: {len(ids)} замовлень")
        self.status.configure(text=f"Машину «{sup}» на {fmt_date(date)} додано в «Машини тижня».")
        if self.on_truck:
            self.on_truck(truck)

    def arrive_all(self):
        ids = self._pending_ids()
        if not ids:
            info(self.app.root, "Нічого позначати", "Усі знайдені замовлення вже позначено як «прийшло».")
            return
        from .common import ask
        if ask(self.app.root, "Позначити «прийшло»?", f"{len(ids)} обраток з листа отримають дату приходу "
               f"{fmt_date(today())}. Коли по угоді приїхало все — у KeyCRM з’явиться «Дата приходу» й етап "
               "«Продукт готовий».", ("Так, прийшло", "Скасувати")) == "Так, прийшло":
            self.arrive(ids)

    def _lines(self) -> List[str]:
        res = self._result or {}
        out = [f"{self.v_sup.get().strip() or 'Завод'} {fmt_date(today())}"]
        for x in res.get("rows", []):
            r = x["record"]
            out.append(f"№ {r.get('number')} / {deal_label(r)}" + (f" ({what_label(r)})" if what_label(r) else ""))
            for s in self._sizes.get(r["id"]) or []:
                out.append(f"    {s}")
        crm = res.get("crm") or {}
        for n in res.get("unknown") or []:
            if crm.get(n):
                out.append(f"№ {n} / {crm_label(crm[n][0])} (з CRM)")
        nowhere = [n for n in res.get("unknown") or [] if not crm.get(n)]
        if nowhere:
            out.append("Немає ні в журналі, ні в CRM: " + ", ".join(nowhere))
        return out

    def copy_text(self):
        if not self._result:
            return
        self.app.root.clipboard_clear()
        self.app.root.clipboard_append("\n".join(self._lines()))
        self.status.configure(text="Розшифровку скопійовано (Ctrl+V — вставити).")

    def export(self):
        res = self._result
        if not res:
            return
        name = f"Відвантаження {self.v_sup.get().strip() or ''} {datetime.datetime.now():%Y-%m-%d %H%M}.xlsx".replace("  ", " ")
        path = filedialog.asksaveasfilename(parent=self.app.root, title="Зберегти Excel", defaultextension=".xlsx",
                                            initialfile=name, filetypes=[("Excel", "*.xlsx")])
        if not path:
            return
        rows = []
        for x in res["rows"]:
            r = x["record"]
            rows.append([r.get("supplier"), r.get("number"), deal_label(r), what_label(r),
                         ", ".join(self._sizes.get(r["id"]) or []), r.get("sum_uah"), fmt_date(r.get("ready_date")),
                         fmt_date(r.get("arrival_date"))])
        crm = res.get("crm") or {}
        for n in res["unknown"]:
            rows.append(["", n, (crm_label(crm[n][0]) + " (з CRM)") if crm.get(n) else "немає ні в журналі, ні в CRM",
                         "", "", None, "", ""])
        excel.export_rows([("Завод", 16), ("№", 14), ("Замовник / угода", 40), ("Що", 18), ("Розміри", 40),
                           ("Сума", 14), ("Готовність", 13), ("Прихід", 13)], rows, path, "Відвантаження")
        open_path(path)

