"""Сторінка «Журнал» блоками: у блоці — замовник, статус, коли запущено, орієнтовна готовність;
усе інше — по кліку. Таблиця з усіма колонками — у «Бухгалтерії» (JournalTab)."""
import tkinter as tk
from tkinter import ttk

from .. import excel
from ..journal import STATUSES, doc_label, order_label, record_color, what_label
from .cards import CardList
from .common import C_ACCENT, C_BLACK, C_DROP_BG, C_MUTED, C_RED, fmt_date, fmt_money, show_in_folder
from .tabs import JournalTab, deal_label

STRIPE = {"red": C_RED, "green": C_ACCENT, "black": C_BLACK}
PAGE = 200


class JournalCardsTab(JournalTab):
    def __init__(self, master, app):
        ttk.Frame.__init__(self, master, padding=18, style="Card.TFrame")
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
        self.count.pack(anchor="w", pady=(6, 4))
        self.list = CardList(self, expand_on_click=True, on_double=self._edit_id, bg=C_DROP_BG,
                             empty_text="За цими фільтрами нічого немає.")
        self.list.pack(fill="both", expand=True)
        self.more = ttk.Button(self, text=f"Показати ще {PAGE}", command=self._more)
        self._rows, self._shown = [], PAGE

    def refresh(self, keep: bool = False):
        recs, out = self._filtered()
        if out is None:
            return
        self._rows = out
        if not keep:
            self._shown = PAGE
        newest = out[::-1][:self._shown]
        self.list.set_items([self._card(r) for r in newest], keep_scroll=keep)
        total = sum(r.get("sum_uah") or 0 for r in out)
        self.count.configure(text=f"Показано {len(newest)} з {len(out)} (усього в журналі {len(recs)}) · "
                                  f"сума закупки за вибіркою {fmt_money(total)} грн · клік по блоку — усе про обратку")
        if len(out) > len(newest):
            self.more.pack(anchor="w", pady=(6, 0))
        else:
            self.more.pack_forget()

    def _more(self):
        self._shown += PAGE
        self.refresh(keep=True)

    def _card(self, r: dict) -> dict:
        crm = (r.get("crm") or {}).get("ok")
        details = [("Постачальник", r.get("supplier")), ("Що", " · ".join(x for x in (order_label(r), what_label(r)) if x)),
                   ("№", doc_label(r)), ("Сума закупки", f"{fmt_money(r.get('sum_uah'))} грн" if r.get("sum_uah") else "—"),
                   ("Запуск", fmt_date(r.get("launch_date"))), ("Готовність", fmt_date(r.get("ready_date"))),
                   ("Прихід", fmt_date(r.get("arrival_date"))), ("Статус", r.get("status")),
                   ("Менеджер угоди", r.get("manager")), ("Воронка CRM", r.get("pipeline")),
                   ("Примітка", ("❗ " if r.get("important") else "") + (r.get("note") or "")),
                   ("Доставка / монтаж", r.get("delivery")), ("Хто запустив", r.get("launched_by")),
                   ("CRM", "✓ записано" if crm else ("! " + "; ".join((r.get("crm") or {}).get("errors") or [])
                                                     if crm is False else "—"))]
        if r.get("files"):
            details.append(("Файл", r["files"][0].get("name")))
        actions = [("Змінити", lambda i=r["id"]: self._edit_id(i))]
        if r.get("files"):
            actions.append(("Показати файл", lambda p=r["files"][0]["server_path"]: show_in_folder(p)))
        if r.get("deal_key"):
            actions.append(("Відкрити угоду", lambda k=r["deal_key"]: self.app.open_deal(k)))
            actions.append(("в CRM ↗", lambda k=r["deal_key"]: self.app.open_in_crm(k)))
        actions.append(("Позначити як замінену", lambda i=r["id"]: self._replace(i)))
        dates = [f"запущено {fmt_date(r.get('launch_date'))}" if r.get("launch_date") else "",
                 f"готовність {fmt_date(r.get('ready_date'))}" if r.get("ready_date") else "готовність —"]
        return {"id": r["id"], "title": deal_label(r) or "—", "sub": " · ".join(d for d in dates if d),
                "right": r.get("status") or "—", "stripe": STRIPE.get(record_color(r)),
                "details": details, "actions": actions}

    def _edit_id(self, rec_id: str):
        r = self.app.ctx.journal.get(rec_id)
        if r:
            from .forms import edit_record
            edit_record(self.app, r)

    def _replace(self, rec_id: str):
        self._sel = lambda: self.app.ctx.journal.get(rec_id)
        self.mark_replaced()

    def export(self):
        path = __import__("tkinter.filedialog").filedialog.asksaveasfilename(
            parent=self.app.root, title="Зберегти Excel", defaultextension=".xlsx",
            initialfile="Журнал постачання.xlsx", filetypes=[("Excel", "*.xlsx")])
        if path:
            from .common import info, open_path
            self.app.worker.run(lambda p: excel.export_journal(self._rows, self.app.ctx.deals, path),
                                on_done=lambda p: open_path(p), on_error=lambda e: info(self.app.root, "Помилка", str(e)))
