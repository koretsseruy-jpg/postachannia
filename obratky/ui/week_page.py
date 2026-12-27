"""«Приходи → Машини тижня»: календар надходжень на тиждень — дні стовпцями, машини кольоровими картками
за типом доставки (на склад, адресна, доставка на склад, Нова пошта, САТ); подробиці вибраної машини,
підсумок тижня, фільтри; чекліст комплектації кожної машини і «додати замовлення в машину»."""
import datetime
import re
import tkinter as tk
from tkinter import ttk
from typing import Dict, List

from .. import loads, service
from ..journal import today, what_label
from ..trucks import (CARRIERS, DAYS, DAYS_FULL, DELIVERY, Trucks, day_label, default_positions, delivery_of,
                      time_label, week_start)
from .arrivals_tab import ORANGE, _pending, ask_date, crm_label, deal_label
from .cards import CardList
from .common import (BAD_DATE, C_ACCENT, C_DROP_BG, C_HEAD_BG, C_LINE, C_MUTED, C_PAGE, C_RED, C_TEXT, FONT_B, FONT_H,
                     FONT_S, _round_pts, ask, fmt_date, info, px, try_date)

ALL_SUP = "Усі постачальники"
ALL_TYPES = "Усі типи доставки"
C_WHITE = "#ffffff"
MONTHS = ["Січень", "Лютий", "Березень", "Квітень", "Травень", "Червень", "Липень", "Серпень", "Вересень", "Жовтень",
          "Листопад", "Грудень"]


class WeekPage(ttk.Frame):
    """Календар надходжень на тиждень: дні стовпцями, машини — кольорові картки за типом доставки.
    Клік по картці — подробиці внизу й дії (чекліст, додати замовлення, змінити, видалити)."""

    STATUSES = ["Усі статуси", "Очікуємо", "Прийнято", "Недовіз"]

    def __init__(self, master, app):
        super().__init__(master, padding=(px(6), px(10), px(6), px(6)))
        self.app = app
        self.monday = week_start(datetime.date.today())
        self.selected = None
        self._trucks: List[dict] = []
        self._recs: Dict[str, dict] = {}

        # ---- верхній рядок: тиждень, фільтри, легенда ----
        top = ttk.Frame(self)
        top.pack(fill="x")
        ttk.Button(top, text="◀", width=3, command=lambda: self._shift(-7)).pack(side="left")
        self.week_lbl = ttk.Label(top, text="", font=FONT_H)
        self.week_lbl.pack(side="left", padx=10)
        ttk.Button(top, text="▶", width=3, command=lambda: self._shift(7)).pack(side="left")
        ttk.Button(top, text="Цей тиждень", command=self._this_week).pack(side="left", padx=(10, 0))
        ttk.Button(top, text="Копіювати тиждень", command=self.copy_week).pack(side="right")
        ttk.Button(top, text="+ Додати доставку / НП / САТ", style="Accent.TButton", command=self.add_manual).pack(
            side="right", padx=8)

        flt = ttk.Frame(self)
        flt.pack(fill="x", pady=(8, 6))
        self.v_sup = tk.StringVar(value=ALL_SUP)
        self.cb_sup = ttk.Combobox(flt, textvariable=self.v_sup, state="readonly", width=24)
        self.cb_sup.pack(side="left")
        self.v_type = tk.StringVar(value=ALL_TYPES)
        ttk.Combobox(flt, textvariable=self.v_type, state="readonly", width=22,
                     values=[ALL_TYPES] + [v[0] for v in DELIVERY.values()]).pack(side="left", padx=8)
        self.v_status = tk.StringVar(value=self.STATUSES[0])
        ttk.Combobox(flt, textvariable=self.v_status, state="readonly", width=14, values=self.STATUSES).pack(side="left")
        for v in (self.v_sup, self.v_type, self.v_status):
            v.trace_add("write", lambda *a: self.refresh())
        legend = tk.Frame(flt, bg=C_WHITE)
        legend.pack(side="right")
        for key, (name, color, _bg) in DELIVERY.items():
            dot = tk.Canvas(legend, width=px(12), height=px(12), highlightthickness=0, bd=0, bg=C_WHITE)
            dot.create_oval(1, 1, px(11), px(11), fill=color, outline="")
            dot.pack(side="left", padx=(px(10), px(4)))
            tk.Label(legend, text=name, bg=C_WHITE, fg=C_TEXT, font=FONT_S).pack(side="left")

        # ---- календар ----
        cal = tk.Frame(self, bg=C_LINE, highlightthickness=0)
        cal.pack(fill="both", expand=True)
        self.cv = tk.Canvas(cal, bg="#ffffff", highlightthickness=0, bd=0)
        self.sb = ttk.Scrollbar(cal, orient="vertical", command=self.cv.yview)
        self.cv.configure(yscrollcommand=self.sb.set)
        self.cv.pack(side="left", fill="both", expand=True, padx=1, pady=1)
        self.sb.pack(side="right", fill="y")
        self.cv.bind("<Configure>", lambda e: self._draw())
        self.cv.bind("<Enter>", lambda e: self.cv.bind_all("<MouseWheel>", lambda ev: self.cv.yview_scroll(
            int(-ev.delta / 120) * 2, "units")))
        self.cv.bind("<Leave>", lambda e: self.cv.unbind_all("<MouseWheel>"))

        # ---- низ: подробиці вибраної машини + підсумок тижня ----
        bottom = ttk.Frame(self)
        bottom.pack(fill="x", pady=(10, 0))
        bottom.columnconfigure(0, weight=1)
        self.detail = ttk.Frame(bottom, style="Card.TFrame", padding=px(12))
        self.detail.grid(row=0, column=0, sticky="nsew", padx=(0, px(12)))
        self.summary = ttk.Frame(bottom, style="Card.TFrame", padding=px(12))
        self.summary.grid(row=0, column=1, sticky="nsew")

    # ---------- дані ----------
    @property
    def store(self) -> Trucks:
        return Trucks(self.app.ctx.journal.folder)

    def _shift(self, days: int):
        self.monday += datetime.timedelta(days=days)
        self.selected = None
        self.refresh()

    def _this_week(self):
        self.monday = week_start(datetime.date.today())
        self.refresh()

    def show_week_of(self, iso: str, select: str = None):
        self.monday = week_start(datetime.date.fromisoformat(iso[:10]))
        self.selected = select
        self.refresh()

    def _status(self, t: dict) -> str:
        rs = [self._recs[i] for i in t.get("record_ids", []) if i in self._recs]
        if any(not r.get("arrival_date") and r.get("status") == "недовіз" for r in rs):
            return "Недовіз"
        return "Прийнято" if t.get("done_at") else "Очікуємо"

    def _visible(self, t: dict) -> bool:
        if self.v_sup.get() not in ("", ALL_SUP) and (t.get("supplier") or "") != self.v_sup.get():
            return False
        if self.v_type.get() not in ("", ALL_TYPES) and DELIVERY[delivery_of(t)][0] != self.v_type.get():
            return False
        if self.v_status.get() not in ("", self.STATUSES[0]) and self._status(t) != self.v_status.get():
            return False
        return True

    def refresh(self):
        sunday = self.monday + datetime.timedelta(days=6)
        self.week_lbl.configure(text=f"{MONTHS[self.monday.month - 1]} {self.monday.year} · "
                                     f"тиждень {self.monday:%d.%m} – {sunday:%d.%m}")
        self._recs = {r["id"]: r for r in self.app.journal_cache()}
        week = self.store.in_week(self.monday)
        sups = sorted({t.get("supplier") or "" for t in week} - {""})
        self.cb_sup.configure(values=[ALL_SUP] + sups)
        self._all_week = week
        self._trucks = [t for t in week if self._visible(t)]
        self._trucks.sort(key=lambda t: (t["date"], t.get("time_from") or "99", t.get("supplier") or ""))
        if self.selected not in {t["id"] for t in self._trucks}:
            self.selected = None
        self._draw()
        self._fill_detail()
        self._fill_summary()

    # ---------- малювання календаря ----------
    def _draw(self):
        cv = self.cv
        cv.delete("all")
        w = cv.winfo_width()
        if w < 50:
            return
        days = [self.monday + datetime.timedelta(days=i) for i in range(7)]
        weekend_used = any(t["date"] >= days[5].isoformat() for t in self._trucks)
        if not weekend_used:
            days = days[:5]
        n = len(days)
        colw = w / n
        head_h = px(52)
        pad = px(8)
        today_iso = datetime.date.today().isoformat()
        by_day: Dict[str, List[dict]] = {}
        for t in self._trucks:
            by_day.setdefault(t["date"], []).append(t)
        # картки: спершу рахуємо висоти, щоб усі стовпці мали спільну висоту
        layouts, max_h = [], px(140)
        for i, d in enumerate(days):
            y, cards = head_h + pad, []
            for t in by_day.get(d.isoformat(), []):
                lines = self._card_lines(t)
                h = px(14) + sum(px(20) if big else px(17) for _, big, _ in lines) + px(8)
                cards.append((t, lines, y, h))
                y += h + pad
            layouts.append(cards)
            max_h = max(max_h, y)
        total_h = max(max_h + pad, cv.winfo_height())
        for i, d in enumerate(days):
            x0, x1 = i * colw, (i + 1) * colw
            is_today = d.isoformat() == today_iso
            if is_today:
                cv.create_rectangle(x0, 0, x1, total_h, fill="#f3f8ec", outline="")
            cv.create_rectangle(x0, 0, x1, head_h, fill="#e6f0da" if is_today else C_HEAD_BG, outline="")
            cv.create_text((x0 + x1) / 2, px(16), text=DAYS[d.weekday()], font=FONT_B, fill=C_TEXT)
            cv.create_text((x0 + x1) / 2, px(36), text=f"{d:%d.%m}" + ("  · сьогодні" if is_today else ""),
                           font=FONT_S if is_today else FONT_B, fill=C_ACCENT if is_today else C_TEXT)
            if i:
                cv.create_line(x0, 0, x0, total_h, fill=C_LINE)
            if not layouts[i]:
                cv.create_text((x0 + x1) / 2, head_h + px(40), text="—", fill="#b5bfae", font=FONT_S)
            for t, lines, y, h in layouts[i]:
                self._draw_card(t, lines, x0 + pad, y, x1 - pad, y + h)
        cv.create_line(0, head_h, w, head_h, fill=C_LINE)
        cv.configure(scrollregion=(0, 0, w, total_h))

    def _card_lines(self, t: dict):
        """[(текст, великий?, колір)] для картки."""
        kind = delivery_of(t)
        name, color, _ = DELIVERY[kind]
        rs = [self._recs[i] for i in t.get("record_ids", []) if i in self._recs]
        out = []
        if kind in CARRIERS:
            out.append((name + (f" · ТТН {t['ttn']}" if t.get("ttn") else ""), True, C_TEXT))
            if t.get("recipient"):
                out.append(("на кого: " + t["recipient"], False, C_TEXT))
            if t.get("supplier"):
                out.append(("від: " + t["supplier"], False, C_MUTED))
        else:
            out.append((t.get("supplier") or "Завод", True, C_TEXT))
            out.append((name, False, color))
            if kind == "address":
                if t.get("customer"):
                    out.append((t["customer"], False, C_TEXT))
                if t.get("address"):
                    out.append((t["address"], False, C_MUTED))
        nums = [str(r.get("number")) for r in rs if r.get("number")] + list(t.get("unknown") or [])
        for key in t.get("deal_keys") or []:
            d = self.app.ctx.deals.get(key) or {}
            nums.append(str((d.get("fields") or {}).get("number") or d.get("client") or key))
        if nums:
            out.append(("№" + ", №".join(nums[:3]) + (f" +{len(nums) - 3}" if len(nums) > 3 else ""), False, C_MUTED))
        if time_label(t):
            out.append((time_label(t), True, C_TEXT))
        st = self._status(t)
        if st != "Очікуємо":
            out.append((("✓ прийнято " + fmt_date(t.get("done_at"))) if st == "Прийнято" else "⚠ недовіз", False,
                        C_ACCENT if st == "Прийнято" else ORANGE))
        return out

    def _draw_card(self, t: dict, lines, x0, y0, x1, y1):
        cv = self.cv
        kind = delivery_of(t)
        _, color, bg = DELIVERY[kind]
        sel = t["id"] == self.selected
        tag = f"t_{t['id']}"
        if self._status(t) == "Прийнято":
            bg = "#f1f3ef"
        cv.create_polygon(_round_pts(x0, y0, x1, y1, px(8)), smooth=True, fill=bg,
                          outline=color if sel else "", width=px(2) if sel else 0, tags=tag)
        cv.create_rectangle(x0, y0 + px(6), x0 + px(4), y1 - px(6), fill=color, outline="", tags=tag)
        y = y0 + px(8)
        maxw = max(40, x1 - x0 - px(18))
        for text, big, fg in lines:
            item = cv.create_text(x0 + px(12), y, text=text, anchor="nw", fill=fg, width=maxw,
                                  font=FONT_B if big else FONT_S, tags=tag)
            bb = cv.bbox(item)
            if bb and bb[3] - bb[1] > (px(22) if big else px(19)):   # довгий текст: обрізати до одного рядка
                cv.itemconfigure(item, width=0, text=_fit(text, maxw, FONT_B if big else FONT_S))
            y += px(20) if big else px(17)
        cv.tag_bind(tag, "<Button-1>", lambda e, i=t["id"]: self._select(i))
        cv.tag_bind(tag, "<Double-Button-1>", lambda e, i=t["id"]: self.checklist(i))
        cv.tag_bind(tag, "<Enter>", lambda e: cv.configure(cursor="hand2"))
        cv.tag_bind(tag, "<Leave>", lambda e: cv.configure(cursor=""))

    def _select(self, truck_id: str):
        self.selected = truck_id
        self._draw()
        self._fill_detail()

    # ---------- подробиці й підсумок ----------
    def _fill_detail(self):
        for w in self.detail.winfo_children():
            w.destroy()
        t = next((x for x in self._trucks if x["id"] == self.selected), None)
        if not t:
            ttk.Label(self.detail, text="Оберіть машину в календарі — тут з’являться подробиці: тип доставки, "
                                        "замовник, адреса, замовлення в поставці, ТТН. Подвійний клік — чекліст "
                                        "комплектації.", foreground=C_MUTED, wraplength=px(760), justify="left").pack(anchor="w")
            return
        d = datetime.date.fromisoformat(t["date"][:10])
        kind = delivery_of(t)
        name, color, bg = DELIVERY[kind]
        head = ttk.Frame(self.detail, style="Card.TFrame")
        head.pack(fill="x")
        ttk.Label(head, text=f"{d:%d.%m.%Y}, {DAYS_FULL[d.weekday()]}", font=FONT_H, style="Card.TLabel").pack(side="left")
        tk.Label(head, text=f"  {name}  ", bg=bg, fg=color, font=FONT_B).pack(side="left", padx=px(12))
        tk.Label(head, text=f"  {self._status(t)}  ", bg="#f1f5ec", fg=C_TEXT, font=FONT_S).pack(side="left")
        body = ttk.Frame(self.detail, style="Card.TFrame")
        body.pack(fill="x", pady=(px(8), 0))
        body.columnconfigure(1, weight=1)
        body.columnconfigure(3, weight=1)
        rows = [("Постачальник", t.get("supplier"))]
        if kind == "address":
            rows += [("Замовник", t.get("customer")), ("Адреса доставки", t.get("address"))]
        if kind in CARRIERS:
            rows += [("ТТН", t.get("ttn")), ("На кого", t.get("recipient"))]
        rows += [("Час доставки", time_label(t)), ("Примітка", t.get("note")),
                 ("Лист заводу", t.get("source")), ("Додала", f"{t.get('created_by') or '—'}, "
                                                             f"{fmt_date((t.get('created_at') or '')[:10])}")]
        rows = [(k, v) for k, v in rows if v]
        for i, (k, v) in enumerate(rows):
            ttk.Label(body, text=k + ":", foreground=C_MUTED, style="Card.TLabel").grid(row=i, column=0, sticky="nw", padx=(0, 8))
            ttk.Label(body, text=v, style="Card.TLabel", wraplength=px(330), justify="left").grid(row=i, column=1, sticky="nw")
        # замовлення в поставці
        ttk.Label(body, text="Замовлення у поставці:", font=FONT_B, style="Card.TLabel").grid(
            row=0, column=2, sticky="nw", padx=(px(20), 8))
        orders = ttk.Frame(body, style="Card.TFrame")
        orders.grid(row=1, column=2, columnspan=2, rowspan=max(1, len(rows)), sticky="nw", padx=(px(20), 0))
        rs = [self._recs[i] for i in t.get("record_ids", []) if i in self._recs]
        crm = loads.find_in_crm(t.get("unknown") or [], list(self.app.ctx.deals.deals.values())) if t.get("unknown") else {}
        k = 0
        for r in rs[:12]:
            st = ("✓ " + fmt_date(r["arrival_date"])) if r.get("arrival_date") else \
                ("⚠ недовіз" if r.get("status") == "недовіз" else "очікуємо")
            ttk.Label(orders, text=f"№{r.get('number')}  {deal_label(r)}" + (f" · {what_label(r)}" if what_label(r) else "")
                      + f" — {st}", style="Card.TLabel", font=FONT_S).grid(row=k, column=0, sticky="w")
            if r.get("deal_key"):
                ttk.Button(orders, text="в CRM ↗", command=lambda key=r["deal_key"]: self.app.open_in_crm(key)).grid(
                    row=k, column=1, sticky="w", padx=6)
            ttk.Button(orders, text="✕", width=2, command=lambda i=r["id"]: self.unlink(t["id"], "rec", i)).grid(
                row=k, column=2, sticky="w")
            k += 1
        for key in t.get("deal_keys") or []:
            d = self.app.ctx.deals.get(key)
            ttk.Label(orders, text=(crm_label(d) if d else key) + " (угода CRM)", style="Card.TLabel",
                      font=FONT_S).grid(row=k, column=0, sticky="w")
            ttk.Button(orders, text="в CRM ↗", command=lambda kk=key: self.app.open_in_crm(kk)).grid(
                row=k, column=1, sticky="w", padx=6)
            ttk.Button(orders, text="✕", width=2, command=lambda kk=key: self.unlink(t["id"], "deal", kk)).grid(
                row=k, column=2, sticky="w")
            k += 1
        for n in (t.get("unknown") or [])[:8]:
            found = crm.get(n)
            ttk.Label(orders, text=f"№{n}  " + (crm_label(found[0]) + " (з CRM)" if found else "немає ні в журналі, ні в CRM"),
                      style="Card.TLabel", font=FONT_S, foreground=C_TEXT if found else C_RED).grid(row=k, column=0, sticky="w")
            if found:
                ttk.Button(orders, text="в CRM ↗", command=lambda key=found[0]["key"]: self.app.open_in_crm(key)).grid(
                    row=k, column=1, sticky="w", padx=6)
            k += 1
        if not k:
            ttk.Label(orders, text="—", style="Card.TLabel", foreground=C_MUTED).grid(row=0, column=0, sticky="w")
        bar = ttk.Frame(self.detail, style="Card.TFrame")
        bar.pack(fill="x", pady=(px(10), 0))
        for text, fn in (("☑ Чекліст комплектації", self.checklist),
                         ("+ Замовлення у відправку" if delivery_of(t) in CARRIERS else "+ Замовлення в машину", self.add_orders),
                         ("Змінити", self.edit), ("Змінити дату", self.change_date), ("Видалити", self.delete)):
            ttk.Button(bar, text=text, command=lambda f=fn, i=t["id"]: f(i),
                       style="Accent.TButton" if text.startswith("☑") else "TButton").pack(side="left", padx=(0, 6))

    def _fill_summary(self):
        for w in self.summary.winfo_children():
            w.destroy()
        ttk.Label(self.summary, text="На тиждень", font=FONT_H, style="Card.TLabel").grid(
            row=0, column=0, columnspan=2, sticky="w", pady=(0, 6))
        week = self._all_week
        r = 1
        for key, (name, color, _) in DELIVERY.items():
            n = sum(1 for t in week if delivery_of(t) == key)
            if not n:
                continue
            tk.Label(self.summary, text="●", fg=color, bg="#ffffff", font=FONT_S).grid(row=r, column=0, sticky="w")
            ttk.Label(self.summary, text=name, style="Card.TLabel").grid(row=r, column=1, sticky="w", padx=(4, 24))
            ttk.Label(self.summary, text=str(n), font=FONT_B, style="Card.TLabel").grid(row=r, column=2, sticky="e")
            r += 1
        done = sum(1 for t in week if t.get("done_at"))
        ttk.Separator(self.summary).grid(row=r, column=0, columnspan=3, sticky="ew", pady=6)
        ttk.Label(self.summary, text="Всього поставок", font=FONT_B, style="Card.TLabel").grid(row=r + 1, column=0, columnspan=2, sticky="w")
        ttk.Label(self.summary, text=str(len(week)), font=FONT_H, style="Card.TLabel").grid(row=r + 1, column=2, sticky="e")
        if done:
            ttk.Label(self.summary, text=f"прийнято {done}", foreground=C_MUTED, style="Card.TLabel").grid(
                row=r + 2, column=0, columnspan=3, sticky="w")

    # ---------- дії ----------
    def checklist(self, truck_id: str):
        t = self.store.get(truck_id)
        if not t:
            return
        recs = {r["id"]: r for r in self.app.journal_cache()}
        rs = [recs[i] for i in t.get("record_ids", []) if i in recs]
        if not rs:
            info(self.app.root, "Порожня машина", "У машині немає замовлень з журналу. «+ Замовлення в машину».")
            return
        self.app.set_status("Готую чекліст: розміри з обраток…")

        def task(progress):
            return loads.sizes_for([r for r in rs if not t.get("checklist", {}).get(r["id"])], progress)

        def done(sizes):
            self.app.set_status("")
            ChecklistDialog(self.app, t, rs, sizes, on_done=self._after)
        self.app.worker.run(task, on_done=done, on_error=lambda e: info(self.app.root, "Помилка", str(e)))

    def _after(self, _=None):
        self.app.journal_changed()
        self.refresh()

    def add_orders(self, truck_id: str):
        t = self.store.get(truck_id)
        if not t:
            return
        res = AddOrdersDialog(self.app, t).result
        if res and (res["records"] or res["deals"]):
            t["record_ids"] = list(dict.fromkeys(t.get("record_ids", []) + res["records"]))
            t["deal_keys"] = list(dict.fromkeys(t.get("deal_keys", []) + res["deals"]))
            self.store.save(t, self.app.ctx.user, f"додано замовлень: {len(res['records']) + len(res['deals'])}")
            self.show_week_of(t["date"], select=t["id"])

    def unlink(self, truck_id: str, kind: str, value: str):
        """Прибрати з машини / відправки замовлення журналу (kind="rec") або угоду CRM (kind="deal")."""
        t = self.store.get(truck_id)
        field = "record_ids" if kind == "rec" else "deal_keys"
        if t and value in t.get(field, []):
            t[field].remove(value)
            self.store.save(t, self.app.ctx.user, "прибрано замовлення")
            self.show_week_of(t["date"], select=t["id"])

    def edit(self, truck_id: str):
        t = self.store.get(truck_id)
        if not t:
            return
        res = TruckDialog(self.app, t).result
        if res:
            t.update(res)
            self.store.save(t, self.app.ctx.user, "змінено: " + DELIVERY[delivery_of(t)][0])
            self.show_week_of(t["date"], select=t["id"])

    def add_manual(self):
        """Доставка без листа заводу: адресна, на склад, Нова пошта / САТ з ТТН."""
        start = max(self.monday, datetime.date.today()) if self.monday <= datetime.date.today() <= \
            self.monday + datetime.timedelta(days=6) else self.monday
        blank = self.store.new(self.app.ctx.user, start.isoformat(), "", [], "внесено вручну")
        res = TruckDialog(self.app, blank, new=True).result
        if res:
            blank.update(res)
            self.store.save(blank, self.app.ctx.user, "додано вручну: " + DELIVERY[delivery_of(blank)][0])
            self.show_week_of(blank["date"], select=blank["id"])
            if delivery_of(blank) in CARRIERS or delivery_of(blank) == "address":
                self.add_orders(blank["id"])   # одразу — які замовлення в цій відправці

    def change_date(self, truck_id: str):
        t = self.store.get(truck_id)
        if not t:
            return
        d = ask_date(self.app, "Коли буде машина", t["date"])
        if d and d != t["date"]:
            t["date"] = d
            self.store.save(t, self.app.ctx.user, f"нова дата машини {d}")
            self.show_week_of(d, select=t["id"])

    def delete(self, truck_id: str):
        t = self.store.get(truck_id)
        if t and ask(self.app.root, "Видалити машину?", f"«{t.get('supplier') or DELIVERY[delivery_of(t)][0]}» на "
                     f"{fmt_date(t['date'])} зникне з тижня. Замовлення й позначки приходу лишаться.",
                     ("Так, видалити", "Скасувати")) == "Так, видалити":
            t["deleted"] = True
            self.store.save(t, self.app.ctx.user, "видалено")
            self.selected = None
            self.refresh()

    def copy_week(self):
        lines, day = [], None
        for t in self._trucks:
            if t["date"] != day:
                day = t["date"]
                lines.append(day_label(day))
            kind = delivery_of(t)
            parts = [t.get("supplier") or DELIVERY[kind][0]]
            if kind != "warehouse":
                parts.append(DELIVERY[kind][0])
            parts += [x for x in (t.get("customer"), t.get("address"), time_label(t),
                                  ("ТТН " + t["ttn"]) if t.get("ttn") else "", t.get("recipient")) if x]
            lines.append(" · ".join(parts))
        if not lines:
            return
        self.app.root.clipboard_clear()
        self.app.root.clipboard_append("\n".join(lines))
        self.app.set_status("Список машин на тиждень скопійовано (Ctrl+V — вставити).")


def _fit(text: str, width: int, font) -> str:
    """Обрізати текст до ширини з «…»."""
    import tkinter.font as tkfont
    f = tkfont.Font(font=font)
    if f.measure(text) <= width:
        return text
    while text and f.measure(text + "…") > width:
        text = text[:-1]
    return text + "…"


class TruckDialog(tk.Toplevel):
    """Машина / доставка: тип, дата, час, постачальник; адресна — замовник і адреса; НП / САТ — ТТН і на кого."""

    def __init__(self, app, truck: dict, new: bool = False):
        super().__init__(app.root)
        self.app, self.result = app, None
        self.title("Нова доставка" if new else "Змінити машину")
        self.transient(app.root)
        self.resizable(False, False)
        pad = {"padx": px(16)}
        names = {v[0]: k for k, v in DELIVERY.items()}
        self._names = names
        self.v_type = tk.StringVar(value=DELIVERY[delivery_of(truck)][0])
        self.v_date = tk.StringVar(value=fmt_date(truck.get("date")))
        self.v_from = tk.StringVar(value=truck.get("time_from") or "")
        self.v_to = tk.StringVar(value=truck.get("time_to") or "")
        self.v_sup = tk.StringVar(value=truck.get("supplier") or "")
        self.v_customer = tk.StringVar(value=truck.get("customer") or "")
        self.v_address = tk.StringVar(value=truck.get("address") or "")
        self.v_ttn = tk.StringVar(value=truck.get("ttn") or "")
        self.v_recipient = tk.StringVar(value=truck.get("recipient") or "")
        self.v_note = tk.StringVar(value=truck.get("note") or "")
        ttk.Label(self, text="Доставка", font=FONT_H).grid(row=0, column=0, columnspan=4, sticky="w", pady=(px(14), px(8)), **pad)
        ttk.Label(self, text="Тип доставки").grid(row=1, column=0, sticky="w", **pad)
        cb = ttk.Combobox(self, textvariable=self.v_type, values=list(names), state="readonly", width=24)
        cb.grid(row=1, column=1, columnspan=3, sticky="w", pady=3)
        ttk.Label(self, text="Дата").grid(row=2, column=0, sticky="w", **pad)
        ttk.Entry(self, textvariable=self.v_date, width=12).grid(row=2, column=1, sticky="w", pady=3)
        tf = ttk.Frame(self)
        tf.grid(row=2, column=2, columnspan=2, sticky="w")
        ttk.Label(tf, text="час з").pack(side="left")
        ttk.Entry(tf, textvariable=self.v_from, width=6).pack(side="left", padx=4)
        ttk.Label(tf, text="до").pack(side="left")
        ttk.Entry(tf, textvariable=self.v_to, width=6).pack(side="left", padx=(4, px(16)))
        sups = sorted({r.get("supplier") for r in app.journal_cache() if r.get("supplier")})
        self._row(3, "Постачальник / відправник", ttk.Combobox(self, textvariable=self.v_sup, values=sups, width=34))
        self.fr_addr = [self._row(4, "Замовник", ttk.Entry(self, textvariable=self.v_customer, width=36)),
                        self._row(5, "Адреса доставки", ttk.Entry(self, textvariable=self.v_address, width=36))]
        self.fr_ttn = [self._row(6, "ТТН", ttk.Entry(self, textvariable=self.v_ttn, width=24)),
                       self._row(7, "На кого (отримувач)", ttk.Entry(self, textvariable=self.v_recipient, width=36))]
        self._row(8, "Примітка", ttk.Entry(self, textvariable=self.v_note, width=36))
        self.err = ttk.Label(self, text="", foreground=C_RED, font=FONT_S)
        self.err.grid(row=9, column=0, columnspan=4, sticky="w", **pad)
        bar = ttk.Frame(self)
        bar.grid(row=10, column=0, columnspan=4, sticky="e", pady=(px(6), px(14)), **pad)
        ttk.Button(bar, text="Скасувати", command=self.destroy).pack(side="right", padx=(6, 0))
        ttk.Button(bar, text="Зберегти", style="Accent.TButton", command=self._ok).pack(side="right")
        self.v_type.trace_add("write", lambda *a: self._toggle())
        self._toggle()
        self.bind("<Escape>", lambda e: self.destroy())
        self.grab_set()
        self.wait_window()

    def _row(self, row: int, label: str, widget):
        lbl = ttk.Label(self, text=label)
        lbl.grid(row=row, column=0, sticky="w", padx=px(16))
        widget.grid(row=row, column=1, columnspan=3, sticky="w", pady=3, padx=(0, px(16)))
        return lbl, widget

    def _toggle(self):
        kind = self._names.get(self.v_type.get(), "warehouse")
        for group, on in ((self.fr_addr, kind == "address"), (self.fr_ttn, kind in CARRIERS)):
            for lbl, w in group:
                (lbl.grid if on else lbl.grid_remove)()
                (w.grid if on else w.grid_remove)()

    def _ok(self):
        date = try_date(self.v_date.get())
        if not date or date == BAD_DATE:
            self.err.configure(text="Не розумію дату. Приклад: 12.01.2027")
            return
        times = []
        for v in (self.v_from, self.v_to):
            t = v.get().strip().replace(".", ":")
            if t and not re.fullmatch(r"\d{1,2}(:\d{2})?", t):
                self.err.configure(text="Час — як 09:00")
                return
            if t and ":" not in t:
                t += ":00"
            times.append(t.zfill(5) if t else "")
        kind = self._names.get(self.v_type.get(), "warehouse")
        if kind in CARRIERS and not self.v_ttn.get().strip():
            self.err.configure(text="Вкажіть ТТН.")
            return
        self.result = {"delivery": kind, "date": date, "time_from": times[0], "time_to": times[1],
                       "supplier": self.v_sup.get().strip(), "customer": self.v_customer.get().strip(),
                       "address": self.v_address.get().strip(), "ttn": re.sub(r"\s+", "", self.v_ttn.get()),
                       "recipient": self.v_recipient.get().strip(), "note": self.v_note.get().strip()}
        self.destroy()


# =====================================================================
class _Scroll(ttk.Frame):
    """Прокручувана область для довгого чекліста."""

    def __init__(self, master, height: int):
        super().__init__(master)
        self.cv = tk.Canvas(self, highlightthickness=0, bd=0, bg="#ffffff", height=height)
        sb = ttk.Scrollbar(self, orient="vertical", command=self.cv.yview)
        self.inner = ttk.Frame(self.cv)
        self.inner.bind("<Configure>", lambda e: self.cv.configure(scrollregion=self.cv.bbox("all")))
        self._win = self.cv.create_window(0, 0, window=self.inner, anchor="nw")
        self.cv.bind("<Configure>", lambda e: self.cv.itemconfigure(self._win, width=e.width))
        self.cv.configure(yscrollcommand=sb.set)
        self.cv.pack(side="left", fill="both", expand=True)
        sb.pack(side="right", fill="y")
        self.cv.bind("<Enter>", lambda e: self.cv.bind_all("<MouseWheel>", lambda ev: self.cv.yview_scroll(
            int(-ev.delta / 120) * 3, "units")))
        self.cv.bind("<Leave>", lambda e: self.cv.unbind_all("<MouseWheel>"))


class ChecklistDialog(tk.Toplevel):
    """Чекліст комплектації машини: які конструкції кожного замовлення приїхали."""

    def __init__(self, app, truck: dict, records: List[dict], sizes: Dict[str, List[str]], on_done=None):
        super().__init__(app.root)
        self.app, self.truck, self.records, self.on_done = app, truck, records, on_done
        self.title(f"Чекліст: {truck.get('supplier')} · {day_label(truck['date'])}")
        self.transient(app.root)
        self.geometry("+%d+%d" % (app.root.winfo_rootx() + 140, app.root.winfo_rooty() + 50))
        self.columnconfigure(0, weight=1)
        pad = {"padx": 16}
        ttk.Label(self, text=f"{truck.get('supplier')} · машина {day_label(truck['date'])}", font=FONT_H).grid(
            row=0, column=0, sticky="w", pady=(14, 2), **pad)
        ttk.Label(self, text="Відмітьте, що приїхало. Замовлення, де відмічено все, — «прийшло» (у CRM дата приходу, "
                             "коли по угоді приїхало все). Відмічено не все — «недовіз» зі списком, чого бракує; "
                             "воно лишається серед очікуваних.", foreground=C_MUTED, font=FONT_S, wraplength=px(640),
                  justify="left").grid(row=1, column=0, sticky="w", **pad)
        area = _Scroll(self, height=px(430))
        area.grid(row=2, column=0, sticky="nsew", pady=(10, 0), **pad)
        self.rowconfigure(2, weight=1)
        self.vars: Dict[str, List[tuple]] = {}
        saved = truck.get("checklist") or {}
        for r in records:
            box = ttk.Frame(area.inner, padding=(0, 6, 0, 8))
            box.pack(fill="x", anchor="w")
            arrived = r.get("arrival_date")
            head = f"№ {r.get('number')} · {deal_label(r)}" + (f" · {what_label(r)}" if what_label(r) else "")
            ttk.Label(box, text=head + (f"   ✓ уже прийшло {fmt_date(arrived)}" if arrived else ""), font=FONT_B).pack(anchor="w")
            positions = saved.get(r["id"]) or default_positions(r, sizes.get(r["id"]) or [])
            rows = []
            plist = ttk.Frame(box)
            plist.pack(fill="x", anchor="w", padx=(18, 0))
            for p in positions:
                v = tk.BooleanVar(value=bool(p.get("ok")) or bool(arrived))
                ttk.Checkbutton(plist, text=p["text"], variable=v).pack(anchor="w", pady=1)
                rows.append((p["text"], v))
            self.vars[r["id"]] = rows
            add = ttk.Frame(box)
            add.pack(anchor="w", padx=(18, 0), pady=(2, 0))
            ve = tk.StringVar()
            ttk.Entry(add, textvariable=ve, width=30, font=FONT_S).pack(side="left")
            ttk.Button(add, text="+ позиція", command=lambda rid=r["id"], fr=plist, var=ve: self._add_pos(rid, fr, var)
                       ).pack(side="left", padx=6)
        bar = ttk.Frame(self)
        bar.grid(row=3, column=0, sticky="ew", pady=(10, 14), **pad)
        ttk.Label(bar, text="Дата приходу:").pack(side="left")
        self.v_date = tk.StringVar(value=fmt_date(min(truck["date"], today())))
        ttk.Entry(bar, textvariable=self.v_date, width=11).pack(side="left", padx=(6, 12))
        ttk.Button(bar, text="Відмітити все", command=self._all).pack(side="left")
        ttk.Button(bar, text="Скасувати", command=self.destroy).pack(side="right", padx=(6, 0))
        ttk.Button(bar, text="Провести прихід", style="Accent.TButton", command=self._post).pack(side="right")
        ttk.Button(bar, text="Зберегти відмітки", command=self._save).pack(side="right", padx=6)
        self.err = ttk.Label(self, text="", foreground=C_RED, font=FONT_S)
        self.err.grid(row=4, column=0, sticky="w", **pad)
        self.bind("<Escape>", lambda e: self.destroy())
        self.grab_set()
        self.focus_force()

    def _add_pos(self, rid: str, frame, var):
        text = var.get().strip()
        if not text:
            return
        v = tk.BooleanVar(value=True)
        ttk.Checkbutton(frame, text=text, variable=v).pack(anchor="w", pady=1)
        self.vars[rid].append((text, v))
        var.set("")

    def _all(self):
        for rows in self.vars.values():
            for _, v in rows:
                v.set(True)

    def _collect(self) -> Dict[str, list]:
        return {rid: [{"text": t, "ok": bool(v.get())} for t, v in rows] for rid, rows in self.vars.items()}

    def _save(self, close: bool = True):
        self.truck["checklist"] = self._collect()
        Trucks(self.app.ctx.journal.folder).save(self.truck, self.app.ctx.user, "чекліст збережено")
        if close:
            self.destroy()
            if self.on_done:
                self.on_done()

    def _post(self):
        date = try_date(self.v_date.get())
        if not date or date == BAD_DATE:
            self.err.configure(text="Не розумію дату. Приклад: 23.11.2026")
            return
        checklist = self._collect()
        full, partial = [], []
        for r in self.records:
            if r.get("arrival_date"):
                continue
            pos = checklist.get(r["id"]) or []
            missing = [p["text"] for p in pos if not p["ok"]]
            if pos and not missing:
                full.append(r)
            else:
                partial.append((r, "не приїхало нічого" if len(missing) == len(pos) else ", ".join(missing)))
        text = f"Прийшло повністю: {len(full)}.\nНедовіз: {len(partial)}."
        if partial:
            text += "\n\n" + "\n".join(f"• № {r.get('number')} {deal_label(r)}: {m}" for r, m in partial[:12])
        if ask(self, "Провести прихід?", text, ("Так, провести", "Скасувати")) != "Так, провести":
            return
        self.truck["checklist"] = checklist
        self.truck["done_at"] = date
        Trucks(self.app.ctx.journal.folder).save(self.truck, self.app.ctx.user,
                                                 f"прихід проведено {date}: повністю {len(full)}, недовіз {len(partial)}")
        ctx = self.app.ctx

        def task(progress):
            errs = []
            for r in full:
                errs += service.mark_arrived(ctx, r, date, False, progress)
            for r, m in partial:
                errs += service.mark_arrived(ctx, r, date, True, progress, missing=m)
            return errs

        def done(errs):
            self.app.set_status(f"Прихід проведено: повністю {len(full)}, недовіз {len(partial)}.")
            if errs:
                info(self.app.root, "Зауваження KeyCRM", "\n".join("• " + e for e in errs))
            if self.on_done:
                self.on_done()
        self.destroy()
        self.app.worker.run(task, on_done=done, on_error=lambda e: info(self.app.root, "Помилка", str(e)),
                            progress=self.app.set_status)


class AddOrdersDialog(tk.Toplevel):
    """Прив'язати до машини / відправки НП чи САТ замовлення: із журналу і (кого ще немає в журналі) — угоди KeyCRM.
    result = {"records": [id запису журналу], "deals": [ключ угоди CRM]} або None."""

    def __init__(self, app, truck: dict):
        super().__init__(app.root)
        self.app, self.truck, self.result = app, truck, None
        carrier = delivery_of(truck) in CARRIERS
        self.title("Замовлення у відправці" if carrier else "Додати замовлення в машину")
        self.transient(app.root)
        pad = {"padx": 16}
        head = truck.get("supplier") or DELIVERY[delivery_of(truck)][0]
        if truck.get("ttn"):
            head += f" · ТТН {truck['ttn']}"
        ttk.Label(self, text=f"{head} · {day_label(truck['date'])}", font=FONT_H).grid(
            row=0, column=0, columnspan=3, sticky="w", pady=(14, 6), **pad)
        self.v_q = tk.StringVar()
        ttk.Label(self, text="Пошук").grid(row=1, column=0, sticky="w", **pad)
        e = ttk.Entry(self, textvariable=self.v_q, width=30)
        e.grid(row=1, column=1, sticky="w")
        # для НП / САТ відправник часто не той постачальник, що в журналі — фільтр вимкнено
        self.v_only = tk.BooleanVar(value=bool(truck.get("supplier")) and not carrier)
        ttk.Checkbutton(self, text=f"лише {truck.get('supplier') or 'цей постачальник'}", variable=self.v_only,
                        command=self._fill).grid(row=1, column=2, sticky="w", padx=(12, 16))
        self.lb = tk.Listbox(self, selectmode="extended", width=100, height=16, font=FONT_S, activestyle="none",
                             relief="flat", highlightthickness=1, highlightbackground="#cfd9c5",
                             selectbackground="#dcebc9", selectforeground="#1d2618")
        self.lb.grid(row=2, column=0, columnspan=3, sticky="nsew", pady=(8, 0), **pad)
        ttk.Label(self, text="Номер замовлення, клієнт або телефон. Спершу журнал, нижче синім — угоди KeyCRM (від 3 "
                             "символів). Виділіть одне або кілька (Ctrl/Shift + клік).", foreground=C_MUTED, font=FONT_S,
                  wraplength=px(700), justify="left").grid(row=3, column=0, columnspan=3, sticky="w", **pad)
        bar = ttk.Frame(self)
        bar.grid(row=4, column=0, columnspan=3, sticky="e", pady=(8, 14), **pad)
        ttk.Button(bar, text="Скасувати", command=self.destroy).pack(side="right", padx=(6, 0))
        ttk.Button(bar, text="Додати вибрані", style="Accent.TButton", command=self._ok).pack(side="right")
        self.v_q.trace_add("write", lambda *a: self._fill())
        self._rows: List[tuple] = []
        self._fill()
        e.focus_set()
        self.grab_set()
        self.wait_window()

    def _fill(self):
        q = self.v_q.get().strip().lower()
        have = set(self.truck.get("record_ids", []))
        have_deals = set(self.truck.get("deal_keys", []))
        rows = [r for r in _pending(self.app) if r["id"] not in have and
                (not self.v_only.get() or r.get("supplier") == self.truck.get("supplier"))]
        if q:
            qc = loads.core_number(q)
            rows = [r for r in rows if q in " ".join(str(r.get(k) or "") for k in
                                                     ("number", "client", "deal_title", "supplier")).lower()
                    or (qc and qc == loads.core_number(str(r.get("number") or "")))]
        rows.sort(key=lambda r: r.get("ready_date") or "9")
        self.lb.delete(0, "end")
        self._rows = []
        for r in rows[:200]:
            self.lb.insert("end", f"журнал · {r.get('supplier')} · № {r.get('number') or '—'} · {deal_label(r)} · "
                                  f"готовність {fmt_date(r.get('ready_date')) or '—'}")
            self._rows.append(("rec", r["id"]))
        if len(q) >= 3:
            in_journal = {r.get("deal_key") for r in rows}
            deals = self.app.ctx.deals.search(q, limit=60)
            if not deals and loads.core_number(q):
                deals = loads.find_in_crm([q], list(self.app.ctx.deals.deals.values())).get(q, [])
            for d in deals:
                if d["key"] in have_deals or d["key"] in in_journal:
                    continue
                num = (d.get("fields") or {}).get("number") or ""
                self.lb.insert("end", f"CRM · {crm_label(d)}" + (f" · № {num}" if num else ""))
                self.lb.itemconfigure("end", foreground="#2f6fd6")
                self._rows.append(("deal", d["key"]))
        if not self._rows:
            self.lb.insert("end", "Нічого не знайдено" if q else "Почніть вводити номер замовлення або клієнта")

    def _ok(self):
        sel = [self._rows[i] for i in self.lb.curselection() if i < len(self._rows)]
        if sel:
            self.result = {"records": [v for k, v in sel if k == "rec"], "deals": [v for k, v in sel if k == "deal"]}
        self.destroy()
