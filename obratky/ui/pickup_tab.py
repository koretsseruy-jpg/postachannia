"""Сторінка «Самовивіз» (прототип): конструкції, які клієнт забирає сам.

Етапи: готується → готово до видачі (клієнту повідомили) → видано (кому, коли, хто видав).
Запис — окремий файл <журнал>\\pickups\\<id>.json, як усе інше в журналі (спільно для всіх ПК).
Функціонал ще уточнюється — це перша версія, щоб спробувати й сказати, чого бракує.
"""
import os
import tkinter as tk
import uuid
from tkinter import ttk
from typing import List, Optional

from ..folder_cache import JsonFolder
from ..journal import now_iso, today
from .cards import CardList
from .common import (BAD_DATE, C_ACCENT, C_DROP_BG, C_MUTED, C_RED, FONT_B, FONT_H, FONT_S, ask, fmt_date, info, px,
                     try_date)

STAGES = ["готується", "готово до видачі", "видано"]
STAGE_COLOR = {"готується": "#8a96a3", "готово до видачі": C_ACCENT, "видано": "#1d2618"}
GROUPS = [("Прострочено: клієнт не забрав у домовлений день", "overdue"), ("Готово до видачі", "готово до видачі"),
          ("Готується", "готується"), ("Видано", "видано")]


class Pickups:
    def __init__(self, journal_folder: str):
        self.dir = os.path.join(journal_folder, "pickups")
        os.makedirs(self.dir, exist_ok=True)

    def new(self, by: str, **kw) -> dict:
        it = {"id": uuid.uuid4().hex[:12], "deal_key": None, "deal_title": "", "client": "", "phone": "",
              "what": "", "place": "", "ready_date": None, "pickup_date": None, "who_picks": "", "note": "",
              "stage": STAGES[0], "issued_at": None, "issued_by": "", "issued_to": "", "notified_at": None,
              "created_at": now_iso(), "created_by": by, "history": [], "deleted": False}
        it.update(kw)
        return it

    def all(self) -> List[dict]:
        return [it for it in JsonFolder.of(self.dir).items() if not it.get("deleted")]

    def get(self, item_id: str) -> Optional[dict]:
        it = JsonFolder.of(self.dir).get(item_id + ".json")
        return dict(it) if it else None

    def save(self, it: dict, by: str, what: str) -> dict:
        it["updated_at"] = now_iso()
        it["updated_by"] = by
        it.setdefault("history", []).append({"at": it["updated_at"], "by": by, "what": what})
        JsonFolder.of(self.dir).write(it["id"] + ".json", it)
        return it


def overdue(it: dict) -> bool:
    return it.get("stage") != "видано" and bool(it.get("pickup_date")) and it["pickup_date"] < today()


class PickupTab(ttk.Frame):
    def __init__(self, master, app):
        super().__init__(master, padding=18, style="Card.TFrame")
        self.app = app
        top = ttk.Frame(self)
        top.pack(fill="x")
        ttk.Label(top, text="Пошук").pack(side="left", padx=(0, 6))
        self.v_q = tk.StringVar()
        ttk.Entry(top, textvariable=self.v_q, width=26).pack(side="left")
        self.v_q.trace_add("write", lambda *a: self.refresh())
        self.v_done = tk.BooleanVar(value=False)
        ttk.Checkbutton(top, text="показати видане", variable=self.v_done, command=self.refresh).pack(side="left", padx=12)
        ttk.Button(top, text="+ Конструкція на самовивіз", style="Accent.TButton", command=self.add).pack(side="right")
        self.total = ttk.Label(self, text="", foreground=C_MUTED, font=FONT_S)
        self.total.pack(anchor="w", pady=(10, 6))
        self.list = CardList(self, expand_on_click=True, bg=C_DROP_BG,
                             empty_text="Поки нічого на самовивіз. «+ Конструкція на самовивіз» — внести, що клієнт "
                                        "забирає сам: що саме, де лежить, коли готово й коли забере.")
        self.list.pack(fill="both", expand=True)

    @property
    def store(self) -> Pickups:
        return Pickups(self.app.ctx.journal.folder)

    def refresh(self):
        q = self.v_q.get().strip().lower()
        items_all = self.store.all()
        rows = []
        for it in items_all:
            if it.get("stage") == "видано" and not self.v_done.get():
                continue
            hay = " ".join(str(it.get(k) or "") for k in ("client", "deal_title", "phone", "what", "place", "who_picks",
                                                          "note", "issued_to")).lower()
            if q and q not in hay:
                continue
            rows.append(it)
        items = []
        for title, key in GROUPS:
            grp = [it for it in rows if (overdue(it) if key == "overdue" else (it.get("stage") == key and not overdue(it)))]
            if not grp:
                continue
            grp.sort(key=lambda it: it.get("pickup_date") or it.get("ready_date") or "9")
            items.append({"id": f"h_{key}", "header": f"{title} ({len(grp)})", "color": C_RED if key == "overdue" else None})
            items += [self._card(it) for it in grp]
        self.list.set_items(items, keep_scroll=True)
        ready = sum(1 for it in items_all if it.get("stage") == "готово до видачі")
        late = sum(1 for it in items_all if overdue(it))
        self.total.configure(text=f"Чекають видачі: {ready}" + (f" · прострочено: {late}" if late else "") +
                                  " · клік по блоку — подробиці й дії")

    def _card(self, it: dict) -> dict:
        st = it.get("stage") or STAGES[0]
        sub = " · ".join(x for x in (it.get("what"), it.get("place") and f"де: {it['place']}") if x)
        if it.get("who_picks"):
            sub += f"\nзабирає: {it['who_picks']}"
        details = [("Клієнт", it.get("client")), ("Телефон", it.get("phone")), ("Угода", it.get("deal_title")),
                   ("Що забирає", it.get("what")), ("Де лежить", it.get("place")),
                   ("Готовність", fmt_date(it.get("ready_date"))), ("Забере", fmt_date(it.get("pickup_date"))),
                   ("Хто забирає", it.get("who_picks")), ("Клієнту повідомили", fmt_date(it.get("notified_at"))),
                   ("Видано", f"{fmt_date(it.get('issued_at'))} · {it.get('issued_to') or ''} · видав(ла) "
                              f"{it.get('issued_by') or ''}" if it.get("issued_at") else ""),
                   ("Примітка", it.get("note")), ("Вніс(ла)", f"{it.get('created_by')}, {fmt_date((it.get('created_at') or '')[:10])}")]
        actions = []
        if st == "готується":
            actions.append(("Готово до видачі", lambda i=it["id"]: self.ready(i)))
        if st != "видано":
            actions.append(("Видано ✓", lambda i=it["id"]: self.issue(i)))
            actions.append(("Текст для клієнта", lambda i=it["id"]: self.copy_message(i)))
        actions.append(("Змінити", lambda i=it["id"]: self.edit(i)))
        if it.get("deal_key"):
            actions.append(("в CRM ↗", lambda k=it["deal_key"]: self.app.open_in_crm(k)))
        if st != "видано":
            actions.append(("Видалити", lambda i=it["id"]: self.delete(i)))
        right = {"готується": fmt_date(it.get("ready_date")) or "—", "готово до видачі": fmt_date(it.get("pickup_date")) or "чекаємо",
                 "видано": fmt_date(it.get("issued_at"))}[st] if st in STAGES else ""
        return {"id": it["id"], "title": f"{it.get('client') or it.get('deal_title') or '—'}", "sub": sub,
                "right": right, "right_sub": st, "details": details, "actions": actions,
                "stripe": C_RED if overdue(it) else STAGE_COLOR.get(st, C_ACCENT)}

    # ---------- дії ----------
    def add(self):
        res = PickupDialog(self.app, None).result
        if res:
            it = self.store.new(self.app.ctx.user, **res)
            self.store.save(it, self.app.ctx.user, "внесено")
            self.refresh()

    def edit(self, item_id: str):
        it = self.store.get(item_id)
        if not it:
            return
        res = PickupDialog(self.app, it).result
        if res:
            it.update(res)
            self.store.save(it, self.app.ctx.user, "змінено")
            self.refresh()

    def ready(self, item_id: str):
        it = self.store.get(item_id)
        if it:
            it["stage"] = "готово до видачі"
            it["ready_date"] = it.get("ready_date") or today()
            self.store.save(it, self.app.ctx.user, "готово до видачі")
            self.refresh()

    def issue(self, item_id: str):
        it = self.store.get(item_id)
        if not it:
            return
        who = IssueDialog(self.app, it).result
        if who is None:
            return
        it.update(stage="видано", issued_at=today(), issued_by=self.app.ctx.user, issued_to=who)
        self.store.save(it, self.app.ctx.user, f"видано: {who}")
        self.refresh()

    def copy_message(self, item_id: str):
        it = self.store.get(item_id)
        if not it:
            return
        when = f" {fmt_date(it['pickup_date'])}" if it.get("pickup_date") else ""
        text = (f"Добрий день! Ваше замовлення{(' (' + it['what'] + ')') if it.get('what') else ''} готове до видачі. "
                f"Забрати можна{when}. Aneta")   # «де лежить» — для складу, клієнту не пишемо
        self.app.root.clipboard_clear()
        self.app.root.clipboard_append(text)
        it["notified_at"] = it.get("notified_at") or today()
        self.store.save(it, self.app.ctx.user, "текст для клієнта скопійовано")
        self.app.set_status("Текст для клієнта скопійовано (Ctrl+V — вставити в Viber / SMS).")
        self.refresh()

    def delete(self, item_id: str):
        it = self.store.get(item_id)
        if it and ask(self.app.root, "Видалити?", f"«{it.get('client') or it.get('what')}» зникне зі списку самовивозу.",
                      ("Так, видалити", "Скасувати")) == "Так, видалити":
            it["deleted"] = True
            self.store.save(it, self.app.ctx.user, "видалено")
            self.refresh()


class PickupDialog(tk.Toplevel):
    """Внести / змінити конструкцію на самовивіз. Угоду можна знайти в CRM — клієнт і телефон підставляться."""

    def __init__(self, app, it: Optional[dict]):
        super().__init__(app.root)
        self.app, self.result = app, None
        it = it or {}
        self.deal_key = it.get("deal_key")
        self.title("Самовивіз")
        self.transient(app.root)
        self.resizable(False, False)
        pad = {"padx": px(16)}
        ttk.Label(self, text="Конструкція на самовивіз", font=FONT_H).grid(row=0, column=0, columnspan=3, sticky="w",
                                                                         pady=(px(14), px(8)), **pad)
        ttk.Label(self, text="Угода (пошук у CRM)").grid(row=1, column=0, sticky="w", **pad)
        self.v_q = tk.StringVar(value=it.get("deal_title") or "")
        e = ttk.Entry(self, textvariable=self.v_q, width=40)
        e.grid(row=1, column=1, sticky="w", pady=3)
        self.lb = tk.Listbox(self, height=5, width=60, font=FONT_S, activestyle="none", relief="flat",
                             highlightthickness=1, highlightbackground="#cfd9c5", selectbackground="#dcebc9",
                             selectforeground="#1d2618")
        self.lb.grid(row=2, column=1, columnspan=2, sticky="w", pady=(0, 6), padx=(0, px(16)))
        self.lb.bind("<<ListboxSelect>>", lambda ev: self._pick())
        self._found: List[dict] = []
        self.v_q.trace_add("write", lambda *a: self._search())
        self.vars = {}
        fields = [("client", "Клієнт"), ("phone", "Телефон"), ("what", "Що забирає"), ("place", "Де лежить (склад, місце)"),
                  ("ready_date", "Готовність"), ("pickup_date", "Коли забере"), ("who_picks", "Хто забирає"),
                  ("note", "Примітка")]
        for i, (k, label) in enumerate(fields, start=3):
            v = tk.StringVar(value=fmt_date(it.get(k)) if k.endswith("_date") else (it.get(k) or ""))
            self.vars[k] = v
            ttk.Label(self, text=label).grid(row=i, column=0, sticky="w", **pad)
            ttk.Entry(self, textvariable=v, width=14 if k.endswith("_date") else 40).grid(row=i, column=1, sticky="w", pady=3)
        self.v_stage = tk.StringVar(value=it.get("stage") or STAGES[0])
        ttk.Label(self, text="Етап").grid(row=11, column=0, sticky="w", **pad)
        ttk.Combobox(self, textvariable=self.v_stage, values=STAGES[:2], state="readonly", width=20).grid(
            row=11, column=1, sticky="w", pady=3)
        self.err = ttk.Label(self, text="", foreground=C_RED, font=FONT_S)
        self.err.grid(row=12, column=0, columnspan=3, sticky="w", **pad)
        bar = ttk.Frame(self)
        bar.grid(row=13, column=0, columnspan=3, sticky="e", pady=(px(6), px(14)), **pad)
        ttk.Button(bar, text="Скасувати", command=self.destroy).pack(side="right", padx=(6, 0))
        ttk.Button(bar, text="Зберегти", style="Accent.TButton", command=self._ok).pack(side="right")
        self.bind("<Escape>", lambda ev: self.destroy())
        e.focus_set()
        self.grab_set()
        self.wait_window()

    def _search(self):
        q = self.v_q.get().strip()
        self.lb.delete(0, "end")
        self._found = self.app.ctx.deals.search(q, limit=30) if len(q) >= 3 else []
        for d in self._found:
            self.lb.insert("end", f"{d.get('client') or '—'} · {d.get('title')} · {d.get('status') or ''}")

    def _pick(self):
        sel = self.lb.curselection()
        if not sel:
            return
        d = self._found[sel[0]]
        self.deal_key = d["key"]
        self.deal_title = d.get("title") or ""
        if not self.vars["client"].get():
            self.vars["client"].set(d.get("client") or "")
        if not self.vars["phone"].get():
            self.vars["phone"].set(d.get("phone") or "")

    def _ok(self):
        out = {}
        for k, v in self.vars.items():
            val = v.get().strip()
            if k.endswith("_date"):
                d = try_date(val) if val else None
                if d == BAD_DATE:
                    self.err.configure(text="Не розумію дату. Приклад: 12.01.2027")
                    return
                val = d
            out[k] = val
        if not (out["client"] or out["what"]):
            self.err.configure(text="Вкажіть клієнта або що забирає.")
            return
        out["stage"] = self.v_stage.get()
        out["deal_key"] = self.deal_key
        out["deal_title"] = getattr(self, "deal_title", None) or (self.v_q.get().strip() if self.deal_key else "")
        self.result = out
        self.destroy()


class IssueDialog(tk.Toplevel):
    """Хто забрав конструкцію."""

    def __init__(self, app, it: dict):
        super().__init__(app.root)
        self.result = None
        self.title("Видано")
        self.transient(app.root)
        self.resizable(False, False)
        ttk.Label(self, text=f"Видати: {it.get('client') or ''} · {it.get('what') or ''}", font=FONT_B).pack(
            anchor="w", padx=px(16), pady=(px(14), px(6)))
        ttk.Label(self, text="Хто забрав (ім’я, авто, телефон):", foreground=C_MUTED).pack(anchor="w", padx=px(16))
        self.v = tk.StringVar(value=it.get("who_picks") or it.get("client") or "")
        e = ttk.Entry(self, textvariable=self.v, width=44)
        e.pack(padx=px(16), pady=6, fill="x")
        bar = ttk.Frame(self)
        bar.pack(anchor="e", padx=px(16), pady=(0, px(14)))
        ttk.Button(bar, text="Скасувати", command=self.destroy).pack(side="right", padx=(6, 0))
        ttk.Button(bar, text="Видано ✓", style="Accent.TButton", command=self._ok).pack(side="right")
        self.bind("<Return>", lambda ev: self._ok())
        self.bind("<Escape>", lambda ev: self.destroy())
        e.focus_set()
        self.grab_set()
        self.wait_window()

    def _ok(self):
        self.result = self.v.get().strip()
        self.destroy()
