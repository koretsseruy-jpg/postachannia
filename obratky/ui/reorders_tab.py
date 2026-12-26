"""Сторінка «Перезамовлення»: окремий реєстр перезамовлень (чиясь помилка — за чий рахунок) і дозамовлень."""
import datetime
import tkinter as tk
from tkinter import filedialog, ttk

from .. import excel
from ..journal import doc_label, what_label
from .cards import CardList
from .common import C_ACCENT, C_DROP_BG, FONT_B, fmt_date, fmt_money, open_path


def _deal_label(r: dict) -> str:
    title, client = (r.get("deal_title") or "").strip(), (r.get("client") or "").strip()
    if not client or client.lower() in title.lower():
        return title or client
    return f"{title} · {client}"


class ReordersTab(ttk.Frame):
    COLS = [("date", "Дата", 95), ("type", "Вид", 140), ("deal", "Угода", 260), ("fault", "За чий рахунок", 200),
            ("supplier", "Постачальник", 130), ("what", "Що", 140), ("num", "№", 110), ("sum", "Сума, грн", 110, "e"),
            ("status", "Статус", 110), ("by", "Хто вніс", 120), ("note", "Примітка", 220)]

    def __init__(self, master, app):
        super().__init__(master, padding=18, style="Card.TFrame")
        self.app = app
        top = ttk.Frame(self)
        top.pack(fill="x")
        ttk.Label(top, text="Пошук").pack(side="left", padx=(0, 6))
        self.v_q = tk.StringVar()
        ttk.Entry(top, textvariable=self.v_q, width=22).pack(side="left")
        self.v_q.trace_add("write", lambda *a: self.refresh())
        self.v_type = tk.StringVar(value="усі види")
        cb = ttk.Combobox(top, textvariable=self.v_type, values=["усі види", "перезамовлення", "дозамовлення"],
                          state="readonly", width=16)
        cb.pack(side="left", padx=(12, 0))
        cb.bind("<<ComboboxSelected>>", lambda e: self.refresh())
        self.v_fault = tk.StringVar(value="за чий рахунок: усі")
        self.cb_fault = ttk.Combobox(top, textvariable=self.v_fault, state="readonly", width=24)
        self.cb_fault.pack(side="left", padx=(12, 0))
        self.cb_fault.bind("<<ComboboxSelected>>", lambda e: self.refresh())
        ttk.Button(top, text="Експорт в Excel", command=self.export).pack(side="right")
        self.total = ttk.Label(self, text="", font=FONT_B, wraplength=1400, justify="left")
        self.total.pack(anchor="w", pady=(10, 6))
        self.list = CardList(self, expand_on_click=True, bg=C_DROP_BG,
                             empty_text="Перезамовлень і дозамовлень ще немає. Вносяться на «Запуску» перемикачем «Вносимо».")
        self.list.pack(fill="both", expand=True)
        self._rows = []

    def _records(self):
        return [r for r in self.app.journal_cache() if r.get("order_type") in ("перезамовлення", "дозамовлення")]

    def refresh(self):
        recs = self._records()
        faults = sorted({r.get("fault") or "—" for r in recs})
        self.cb_fault.configure(values=["за чий рахунок: усі"] + faults)
        q = self.v_q.get().strip().lower()
        t, fsel = self.v_type.get(), self.v_fault.get()
        rows = []
        for r in sorted(recs, key=lambda r: r.get("created_at") or "", reverse=True):
            if t != "усі види" and r.get("order_type") != t:
                continue
            if fsel != "за чий рахунок: усі" and (r.get("fault") or "—") != fsel:
                continue
            hay = " ".join(str(r.get(k) or "") for k in ("deal_title", "client", "supplier", "number", "fault", "note",
                                                         "product_type", "launched_by")).lower()
            if q and q not in hay:
                continue
            rows.append(r)
        self._rows = rows
        by_fault, total, items = {}, 0.0, []
        for r in rows:
            s = r.get("sum_uah") or 0
            total += s
            if r.get("order_type") == "перезамовлення":
                by_fault[r.get("fault") or "—"] = by_fault.get(r.get("fault") or "—", 0) + s
            items.append(self._card(r))
        self.list.set_items(items, keep_scroll=True)
        parts = [f"Показано {len(rows)}, сума {fmt_money(total)} грн"]
        if by_fault:
            parts.append("перезамовлення за рахунок: " + "; ".join(
                f"{k} — {fmt_money(v)} грн" for k, v in sorted(by_fault.items(), key=lambda x: -x[1])))
        self.total.configure(text=" · ".join(parts))

    def _values(self, r: dict) -> list:
        return [fmt_date((r.get("created_at") or "")[:10]), r.get("order_type"), _deal_label(r), r.get("fault"),
                r.get("supplier"), what_label(r), doc_label(r), fmt_money(r.get("sum_uah")), r.get("status"),
                r.get("launched_by"), r.get("note")]

    def _card(self, r: dict) -> dict:
        re_order = r.get("order_type") == "перезамовлення"
        num = doc_label(r)
        sub = _deal_label(r) + " · " + " · ".join(x for x in (what_label(r), f"№ {num}" if r.get("number") else num) if x)
        details = [("Дата", fmt_date((r.get("created_at") or "")[:10])), ("За чий рахунок", r.get("fault")),
                   ("Угода", _deal_label(r)), ("Постачальник", r.get("supplier")), ("Що", what_label(r)),
                   ("№", num), ("Сума", f"{fmt_money(r.get('sum_uah'))} грн"), ("Статус", r.get("status")),
                   ("Готовність", fmt_date(r.get("ready_date"))), ("Прихід", fmt_date(r.get("arrival_date"))),
                   ("Хто вніс", r.get("launched_by")), ("Примітка", r.get("note"))]
        actions = []
        if r.get("deal_key"):
            actions.append(("Відкрити угоду", lambda k=r["deal_key"]: self.app.open_deal(k)))
            actions.append(("в CRM ↗", lambda k=r["deal_key"]: self.app.open_in_crm(k)))
        return {"id": r["id"], "title": f"{'↻' if re_order else '+'} {r.get('order_type')} · {r.get('supplier') or '—'}",
                "sub": sub, "right": f"{fmt_money(r.get('sum_uah'))} грн" if r.get("sum_uah") else "—",
                "right_sub": (r.get("fault") or "") if re_order else "дозамовлення",
                "stripe": "#c27c0e" if re_order else C_ACCENT, "details": details, "actions": actions}

    def export(self):
        name = f"Перезамовлення {datetime.datetime.now():%Y-%m-%d %H%M}.xlsx"
        path = filedialog.asksaveasfilename(parent=self.app.root, title="Зберегти Excel", defaultextension=".xlsx",
                                            initialfile=name, filetypes=[("Excel", "*.xlsx")])
        if path:
            rows = [self._values(r)[:7] + [r.get("sum_uah")] + self._values(r)[8:] for r in self._rows]
            excel.export_rows([(c[1], 18) for c in self.COLS], rows, path, "Перезамовлення")
            open_path(path)
