"""Фарбування: позиції, які веземо на фарбування (Радіон, ЛСТМ, Бондарчук).
Етапи: треба завезти на фарбування → завезено на фарбування → забрати з фарбування → забрали.
Позиція — запис журналу (kind="paint"): потрапляє в «Що запущено по угоді» і в реєстр для бухгалтерії."""
import tkinter as tk
from tkinter import ttk
from typing import Callable, Optional

from .. import service
from ..amounts import parse_amount
from ..journal import PAINT_STAGES, PAINTERS, today
from .cards import CardList
from .common import (BAD_DATE, C_ACCENT, C_DROP_BG, C_MUTED, C_RED, FONT_B, FONT_H, FONT_S, ask, fmt_date, fmt_money,
                     info, px, try_date)

ALL = "Усі фарбування"
STAGE_COLOR = {PAINT_STAGES[0]: C_RED, PAINT_STAGES[1]: "#c27c0e", PAINT_STAGES[2]: C_ACCENT, PAINT_STAGES[3]: "#1d2618"}


def _deal_label(r: dict) -> str:
    title, client = (r.get("deal_title") or "").strip(), (r.get("client") or "").strip()
    if not client or client.lower() in title.lower():
        return title or client
    return f"{client} · {title}"


def paint_sub(r: dict) -> str:
    parts = [r.get("product_type"), r.get("qty"), (f"колір {r['color']}" if r.get("color") else "")]
    return " · ".join(p for p in parts if p)


class PaintForm(tk.Toplevel):
    """Нова позиція на фарбування або зміна наявної."""

    def __init__(self, app, deal: Optional[dict], record: Optional[dict] = None, on_done: Optional[Callable] = None):
        super().__init__(app.root)
        self.app, self.deal, self.record, self.on_done = app, deal, record, on_done
        self.title("На фарбування" + (" — зміна" if record else ""))
        self.transient(app.root)
        self.geometry("+%d+%d" % (app.root.winfo_rootx() + 160, app.root.winfo_rooty() + 80))
        r = record or {}
        pad = {"padx": 16}
        who = (deal or {}).get("title") or r.get("deal_title") or "Без угоди"
        ttk.Label(self, text=who, font=FONT_H).grid(row=0, column=0, columnspan=2, sticky="w", pady=(14, 8), **pad)
        from .forms import PRODUCT_TYPES
        self.v_sup = tk.StringVar(value=r.get("supplier") or PAINTERS[0])
        self.v_what = tk.StringVar(value=r.get("product_type") or "")
        self.v_qty = tk.StringVar(value=r.get("qty") or "")
        self.v_color = tk.StringVar(value=r.get("color") or "")
        self.v_sum = tk.StringVar(value=fmt_money(r["sum_uah"]) if r.get("sum_uah") else "")
        self.v_ready = tk.StringVar(value=fmt_date(r.get("ready_date")))
        self.v_stage = tk.StringVar(value=r.get("paint_stage") or PAINT_STAGES[0])
        self.v_note = tk.StringVar(value=r.get("note") or "")
        rows = [("Фарбування", ttk.Combobox(self, textvariable=self.v_sup, values=PAINTERS, width=34)),
                ("Що фарбуємо", ttk.Combobox(self, textvariable=self.v_what, values=PRODUCT_TYPES, width=34)),
                ("Кількість", ttk.Entry(self, textvariable=self.v_qty, width=36)),
                ("Колір (RAL)", ttk.Entry(self, textvariable=self.v_color, width=36)),
                ("Сума, грн (якщо відома)", ttk.Entry(self, textvariable=self.v_sum, width=36)),
                ("Буде готово (орієнтовно)", ttk.Entry(self, textvariable=self.v_ready, width=36)),
                ("Етап", ttk.Combobox(self, textvariable=self.v_stage, values=PAINT_STAGES, width=34, state="readonly")),
                ("Примітка", ttk.Entry(self, textvariable=self.v_note, width=36))]
        for i, (label, w) in enumerate(rows, start=1):
            ttk.Label(self, text=label).grid(row=i, column=0, sticky="w", pady=3, **pad)
            w.grid(row=i, column=1, sticky="ew", pady=3, padx=(0, 16))
        self.err = ttk.Label(self, text="", foreground=C_RED, font=FONT_S)
        self.err.grid(row=len(rows) + 1, column=0, columnspan=2, sticky="w", **pad)
        bar = ttk.Frame(self)
        bar.grid(row=len(rows) + 2, column=0, columnspan=2, sticky="e", pady=(8, 14), **pad)
        ttk.Button(bar, text="Скасувати", command=self.destroy).pack(side="right", padx=(6, 0))
        ttk.Button(bar, text="Зберегти", style="Accent.TButton", command=self._save).pack(side="right")
        if record:
            ttk.Button(bar, text="Видалити", command=self._delete).pack(side="right", padx=(0, 12))
        self.bind("<Escape>", lambda e: self.destroy())
        self.grab_set()
        self.focus_force()

    def _save(self):
        what, s = self.v_what.get().strip(), self.v_sum.get().strip()
        amount = parse_amount(s) if s else None
        if not what:
            self.err.configure(text="Вкажіть, що фарбуємо.")
            return
        if s and amount is None:
            self.err.configure(text="Не розумію суму. Приклад: 1 250")
            return
        ready = try_date(self.v_ready.get())
        if ready == BAD_DATE:
            self.err.configure(text="Не розумію дату готовності. Приклад: 28.11.2026")
            return
        v = {"kind": "paint", "supplier": self.v_sup.get().strip() or PAINTERS[0], "product_type": what,
             "qty": self.v_qty.get().strip(), "color": self.v_color.get().strip(), "sum_uah": amount,
             "ready_date": ready, "note": self.v_note.get().strip(), "number": "",
             "doc_type": "фарбування", "price_source": ""}
        ctx = self.app.ctx
        stage = self.v_stage.get()
        if self.record:
            rec = service.save_item(ctx, self.deal, v, self.record)
        else:
            v.update({"paint_stage": None, "paint_dates": {}})
            rec = service.save_item(ctx, self.deal, v)
        service.set_paint_stage(ctx, rec, stage)
        self.destroy()
        if self.on_done:
            self.on_done(rec)

    def _delete(self):
        if ask(self, "Видалити позицію?", "Позиція фарбування зникне з журналу.", ("Так, видалити", "Скасувати")) != "Так, видалити":
            return
        self.record["replaced"] = True
        self.app.ctx.journal.save(self.record, self.app.ctx.user, "видалено")
        self.destroy()
        if self.on_done:
            self.on_done(self.record)


class PaintTab(ttk.Frame):
    def __init__(self, master, app):
        super().__init__(master, padding=18, style="Card.TFrame")
        self.app = app
        top = ttk.Frame(self)
        top.pack(fill="x")
        self.v_sup = tk.StringVar(value=ALL)
        cb = ttk.Combobox(top, textvariable=self.v_sup, values=[ALL] + PAINTERS, state="readonly", width=24)
        cb.pack(side="left")
        cb.bind("<<ComboboxSelected>>", lambda e: self.refresh())
        ttk.Label(top, text="Пошук").pack(side="left", padx=(16, 6))
        self.v_q = tk.StringVar()
        ttk.Entry(top, textvariable=self.v_q, width=22).pack(side="left")
        self.v_q.trace_add("write", lambda *a: self.refresh())
        self.v_done = tk.BooleanVar(value=False)
        ttk.Checkbutton(top, text="Показати забрані", variable=self.v_done, command=self.refresh).pack(side="right")
        self.summary = ttk.Label(self, text="", foreground=C_MUTED, font=FONT_S)
        self.summary.pack(anchor="w", pady=(8, 4))
        self.list = CardList(self, expand_on_click=True, on_double=self.edit, bg=C_DROP_BG,
                             empty_text="На фарбуванні нічого немає. Позицію додають на «Запуску» кнопкою «На фарбування».")
        self.list.pack(fill="both", expand=True)

    def _records(self):
        return [r for r in self.app.journal_cache() if r.get("kind") == "paint"]

    def refresh(self):
        recs = self._records()
        sup, q = self.v_sup.get(), self.v_q.get().strip().lower()
        if sup != ALL:
            recs = [r for r in recs if r.get("supplier") == sup]
        if q:
            recs = [r for r in recs if q in " ".join(str(r.get(k) or "") for k in
                                                     ("deal_title", "client", "product_type", "color", "note")).lower()]
        stages = PAINT_STAGES if self.v_done.get() else PAINT_STAGES[:-1]
        items = []
        for st in stages:
            part = sorted([r for r in recs if (r.get("paint_stage") or PAINT_STAGES[0]) == st],
                          key=lambda r: (r.get("paint_dates") or {}).get(st) or "")
            if not part:
                continue
            items.append({"id": f"h{st}", "header": f"{st[0].upper()}{st[1:]} ({len(part)})", "color": STAGE_COLOR[st]})
            items += [self._card(r) for r in part]
        self.list.set_items(items, keep_scroll=True)
        counts = {st: sum(1 for r in recs if (r.get("paint_stage") or PAINT_STAGES[0]) == st) for st in PAINT_STAGES[:-1]}
        self.summary.configure(text=" · ".join(f"{k}: {v}" for k, v in counts.items()))

    def _card(self, r: dict) -> dict:
        st = r.get("paint_stage") or PAINT_STAGES[0]
        i = PAINT_STAGES.index(st) if st in PAINT_STAGES else 0
        nxt = PAINT_STAGES[i + 1] if i + 1 < len(PAINT_STAGES) else None
        since = (r.get("paint_dates") or {}).get(st)
        details = [("Угода", _deal_label(r)), ("Фарбування", r.get("supplier")), ("Що", r.get("product_type")),
                   ("Кількість", r.get("qty")), ("Колір", r.get("color")),
                   ("Сума", f"{fmt_money(r.get('sum_uah'))} грн" if r.get("sum_uah") else "—"),
                   ("Буде готово", fmt_date(r.get("ready_date"))), ("Примітка", r.get("note"))]
        for s in PAINT_STAGES:
            d = (r.get("paint_dates") or {}).get(s)
            if d:
                details.append((s, fmt_date(d)))
        actions = []
        if nxt:
            actions.append((f"Далі → {nxt}", lambda rid=r["id"], s=nxt: self.advance(rid, s)))
        actions.append(("Змінити", lambda rid=r["id"]: self.edit(rid)))
        if r.get("deal_key"):
            actions.append(("Відкрити угоду", lambda k=r["deal_key"]: self.app.open_deal(k)))
            actions.append(("в CRM ↗", lambda k=r["deal_key"]: self.app.open_in_crm(k)))
        return {"id": r["id"], "title": f"{_deal_label(r)}", "sub": f"{r.get('supplier')} · {paint_sub(r)}",
                "right": st, "right_sub": f"з {fmt_date(since)}" if since else "",
                "stripe": STAGE_COLOR.get(st, C_ACCENT), "details": details, "actions": actions}

    def advance(self, rec_id: str, stage: str):
        r = self.app.ctx.journal.get(rec_id)
        if r:
            service.set_paint_stage(self.app.ctx, r, stage)
            self.app.journal_changed()

    def edit(self, rec_id: str):
        r = self.app.ctx.journal.get(rec_id)
        if r:
            deal = self.app.ctx.deals.get(r["deal_key"]) if r.get("deal_key") else None
            PaintForm(self.app, deal, record=r, on_done=lambda x: self.app.journal_changed())
