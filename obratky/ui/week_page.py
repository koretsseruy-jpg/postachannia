"""«Приходи → Машини тижня»: підтверджений прихід по днях (Пн 23.11 → Метр на метр, Склоресурс…),
чекліст комплектації кожної машини і «додати замовлення в машину»."""
import datetime
import tkinter as tk
from tkinter import ttk
from typing import Dict, List

from .. import loads, service
from ..journal import today, what_label
from ..trucks import DAYS, Trucks, day_label, default_positions, week_start
from .arrivals_tab import ORANGE, _pending, ask_date, crm_label, deal_label
from .cards import CardList
from .common import (BAD_DATE, C_ACCENT, C_DROP_BG, C_MUTED, C_RED, FONT_B, FONT_H, FONT_S, ask, fmt_date, info, px,
                     try_date)


class WeekPage(ttk.Frame):
    def __init__(self, master, app):
        super().__init__(master, padding=(px(6), px(12), px(6), px(6)))
        self.app = app
        self.monday = week_start(datetime.date.today())
        top = ttk.Frame(self)
        top.pack(fill="x")
        ttk.Button(top, text="◀", width=3, command=lambda: self._shift(-7)).pack(side="left")
        self.week_lbl = ttk.Label(top, text="", font=FONT_H)
        self.week_lbl.pack(side="left", padx=12)
        ttk.Button(top, text="▶", width=3, command=lambda: self._shift(7)).pack(side="left")
        ttk.Button(top, text="Цей тиждень", command=self._this_week).pack(side="left", padx=(12, 0))
        ttk.Button(top, text="Копіювати тиждень", command=self.copy_week).pack(side="right")
        self.summary = ttk.Label(self, text="", foreground=C_MUTED, font=FONT_S)
        self.summary.pack(anchor="w", pady=(8, 4))
        self.list = CardList(self, expand_on_click=True, bg=C_DROP_BG,
                             empty_text="На цей тиждень машин ще немає. Машину додають на вкладці «Відвантаження»: "
                                        "розшифрувати лист заводу → «Машина буде» → «Додати машину в приходи тижня».")
        self.list.pack(fill="both", expand=True)
        self._trucks = []

    @property
    def store(self) -> Trucks:
        return Trucks(self.app.ctx.journal.folder)

    def _shift(self, days: int):
        self.monday += datetime.timedelta(days=days)
        self.refresh()

    def _this_week(self):
        self.monday = week_start(datetime.date.today())
        self.refresh()

    def show_week_of(self, iso: str):
        self.monday = week_start(datetime.date.fromisoformat(iso[:10]))
        self.refresh()

    def refresh(self):
        sunday = self.monday + datetime.timedelta(days=6)
        self.week_lbl.configure(text=f"Тиждень {self.monday:%d.%m} – {sunday:%d.%m.%Y}")
        trucks = self.store.in_week(self.monday)
        self._trucks = trucks
        recs = {r["id"]: r for r in self.app.journal_cache()}
        items, day = [], None
        for t in trucks:
            if t["date"] != day:
                day = t["date"]
                items.append({"id": f"h{day}", "header": day_label(day) + (" — сьогодні" if day == today() else ""),
                              "color": C_ACCENT if day == today() else None})
            items.append(self._card(t, recs))
        self.list.set_items(items, keep_scroll=True)
        done = sum(1 for t in trucks if t.get("done_at"))
        self.summary.configure(text=f"Машин на тижні: {len(trucks)}" + (f" · прийнято {done}" if done else "") +
                                    " · клік по машині — замовлення й чекліст комплектації")

    def _card(self, t: dict, recs: Dict[str, dict]) -> dict:
        rs = [recs[i] for i in t.get("record_ids", []) if i in recs]
        arrived = [r for r in rs if r.get("arrival_date")]
        short = [r for r in rs if not r.get("arrival_date") and r.get("status") == "недовіз"]
        done = bool(t.get("done_at"))
        names = ", ".join(f"№{r.get('number')} {r.get('client') or r.get('deal_title') or ''}".strip() for r in rs[:5])
        if len(rs) > 5:
            names += f" … ще {len(rs) - 5}"
        sub = f"{len(rs)} замовлень" + (f" · приїхало {len(arrived)}" if arrived else "") + \
              (f" · недовіз {len(short)}" if short else "") + (f"\n{names}" if names else "")
        details = []
        for r in rs:
            if r.get("arrival_date"):
                state = f"✓ прийшло {fmt_date(r['arrival_date'])}"
            elif r.get("status") == "недовіз":
                last = (r.get("shortages") or [{}])[-1]
                state = "⚠ недовіз" + (f": {last.get('missing')}" if last.get("missing") else "")
            else:
                state = "очікуємо"
            details.append((f"№ {r.get('number')}", f"{deal_label(r)} · {what_label(r)} — {state}"))
        if t.get("unknown"):
            crm = loads.find_in_crm(t["unknown"], list(self.app.ctx.deals.deals.values()))
            for n in t["unknown"]:
                details.append((f"№ {n}", (crm_label(crm[n][0]) + " — з CRM, у журналі немає") if crm.get(n)
                                else "немає ні в журналі, ні в CRM"))
        details.append(("Лист заводу", t.get("source") or "—"))
        details.append(("Додала", f"{t.get('created_by') or '—'}, {fmt_date((t.get('created_at') or '')[:10])}"))
        actions = [("☑ Чекліст комплектації", lambda i=t["id"]: self.checklist(i)),
                   ("+ Додати замовлення в машину", lambda i=t["id"]: self.add_orders(i)),
                   ("Змінити дату", lambda i=t["id"]: self.change_date(i)),
                   ("Видалити машину", lambda i=t["id"]: self.delete(i))]
        return {"id": t["id"], "title": ("☑ " if done else "☐ ") + (t.get("supplier") or "Завод"), "sub": sub,
                "right": "прийнято" if done else "очікуємо",
                "right_sub": fmt_date(t.get("done_at")) if done else day_label(t["date"]),
                "stripe": ORANGE if short else ("#1d2618" if done else C_ACCENT), "details": details, "actions": actions}

    # ---------- дії ----------
    def checklist(self, truck_id: str):
        t = self.store.get(truck_id)
        if not t:
            return
        recs = {r["id"]: r for r in self.app.journal_cache()}
        rs = [recs[i] for i in t.get("record_ids", []) if i in recs]
        if not rs:
            info(self.app.root, "Порожня машина", "У машині немає замовлень. «+ Додати замовлення в машину».")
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
        ids = AddOrdersDialog(self.app, t).result
        if ids:
            t["record_ids"] = list(dict.fromkeys(t.get("record_ids", []) + ids))
            self.store.save(t, self.app.ctx.user, f"додано в машину: {len(ids)}")
            self.refresh()

    def change_date(self, truck_id: str):
        t = self.store.get(truck_id)
        if not t:
            return
        d = ask_date(self.app, "Коли буде машина", t["date"])
        if d and d != t["date"]:
            t["date"] = d
            self.store.save(t, self.app.ctx.user, f"нова дата машини {d}")
            self.show_week_of(d)

    def delete(self, truck_id: str):
        t = self.store.get(truck_id)
        if t and ask(self.app.root, "Видалити машину?", f"Машина «{t.get('supplier')}» на {fmt_date(t['date'])} зникне "
                     "з тижня. Замовлення й позначки приходу лишаться.", ("Так, видалити", "Скасувати")) == "Так, видалити":
            t["deleted"] = True
            self.store.save(t, self.app.ctx.user, "видалено")
            self.refresh()

    def copy_week(self):
        lines, day = [], None
        for t in self._trucks:
            if t["date"] != day:
                day = t["date"]
                lines.append(day_label(day))
            lines.append(t.get("supplier") or "Завод")
        if not lines:
            return
        self.app.root.clipboard_clear()
        self.app.root.clipboard_append("\n".join(lines))
        self.app.set_status("Список машин на тиждень скопійовано (Ctrl+V — вставити).")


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
    """Додати в машину замовлення, яких не було в листі (завод поклав раніше / переплутав)."""

    def __init__(self, app, truck: dict):
        super().__init__(app.root)
        self.app, self.truck, self.result = app, truck, None
        self.title("Додати замовлення в машину")
        self.transient(app.root)
        pad = {"padx": 16}
        ttk.Label(self, text=f"{truck.get('supplier')} · машина {day_label(truck['date'])}", font=FONT_H).grid(
            row=0, column=0, columnspan=3, sticky="w", pady=(14, 6), **pad)
        self.v_q = tk.StringVar()
        ttk.Label(self, text="Пошук").grid(row=1, column=0, sticky="w", **pad)
        e = ttk.Entry(self, textvariable=self.v_q, width=30)
        e.grid(row=1, column=1, sticky="w")
        self.v_only = tk.BooleanVar(value=True)
        ttk.Checkbutton(self, text=f"лише {truck.get('supplier')}", variable=self.v_only, command=self._fill).grid(
            row=1, column=2, sticky="w", padx=(12, 16))
        self.lb = tk.Listbox(self, selectmode="extended", width=90, height=16, font=FONT_S, activestyle="none",
                             relief="flat", highlightthickness=1, highlightbackground="#cfd9c5",
                             selectbackground="#dcebc9", selectforeground="#1d2618")
        self.lb.grid(row=2, column=0, columnspan=3, sticky="nsew", pady=(8, 0), **pad)
        ttk.Label(self, text="Виділіть одне або кілька (Ctrl/Shift + клік).", foreground=C_MUTED, font=FONT_S).grid(
            row=3, column=0, columnspan=3, sticky="w", **pad)
        bar = ttk.Frame(self)
        bar.grid(row=4, column=0, columnspan=3, sticky="e", pady=(8, 14), **pad)
        ttk.Button(bar, text="Скасувати", command=self.destroy).pack(side="right", padx=(6, 0))
        ttk.Button(bar, text="Додати вибрані", style="Accent.TButton", command=self._ok).pack(side="right")
        self.v_q.trace_add("write", lambda *a: self._fill())
        self._ids: List[str] = []
        self._fill()
        e.focus_set()
        self.grab_set()
        self.wait_window()

    def _fill(self):
        q = self.v_q.get().strip().lower()
        have = set(self.truck.get("record_ids", []))
        rows = [r for r in _pending(self.app) if r["id"] not in have and
                (not self.v_only.get() or r.get("supplier") == self.truck.get("supplier"))]
        if q:
            rows = [r for r in rows if q in " ".join(str(r.get(k) or "") for k in
                                                     ("number", "client", "deal_title", "supplier")).lower()]
        rows.sort(key=lambda r: r.get("ready_date") or "9")
        self.lb.delete(0, "end")
        self._ids = []
        for r in rows[:300]:
            self.lb.insert("end", f"{r.get('supplier')} · № {r.get('number') or '—'} · {deal_label(r)} · "
                                  f"готовність {fmt_date(r.get('ready_date')) or '—'}")
            self._ids.append(r["id"])

    def _ok(self):
        sel = [self._ids[i] for i in self.lb.curselection()]
        if sel:
            self.result = sel
        self.destroy()
