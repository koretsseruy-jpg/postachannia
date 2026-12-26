"""Сторінки «Креслення скла» і «Шаблони перил»: етапи по кожній угоді, хто робить, прострочене — червоним."""
import os
import tkinter as tk
from tkinter import filedialog, ttk
from typing import Callable, Optional

from ..tracker import KINDS, Tracker
from .common import (BAD_DATE, C_MUTED, C_RED, FONT_B, FONT_H, FONT_S, ask, fmt_date, info, open_path, px,
                     show_in_folder, try_date)


def _deal_label(d: dict) -> str:
    title, client = (d.get("title") or "").strip(), (d.get("client") or "").strip()
    return f"{title} — {client}" if client and client.lower() not in title.lower() else title or client


class TrackerTab(ttk.Frame):
    def __init__(self, master, app, kind: str):
        super().__init__(master, padding=18, style="Card.TFrame")
        self.app, self.kind, self.cfg = app, kind, KINDS[kind]
        top = ttk.Frame(self)
        top.pack(fill="x")
        ttk.Button(top, text="+ Додати", style="Accent.TButton", command=self.add).pack(side="left")
        self.v_done = tk.BooleanVar(value=False)
        ttk.Checkbutton(top, text="Показати завершені", variable=self.v_done, command=self.refresh).pack(side="right")
        self.v_q = tk.StringVar()
        q = ttk.Entry(top, textvariable=self.v_q, width=18)
        q.pack(side="right", padx=(0, 16))
        self.v_q.trace_add("write", lambda *a: self.refresh())
        ttk.Label(top, text="Пошук").pack(side="right", padx=(12, 6))
        stages = " → ".join(self.cfg["stages"])
        ttk.Label(self, text=f"Етапи: {stages}. Червона смужка — етап стоїть довше {self.cfg['overdue_days']} днів"
                             + (" або минула дата виїзду" if kind == "templates" else "") +
                             ". Клік по блоку — подробиці й дії.", foreground=C_MUTED, wraplength=1200).pack(anchor="w", pady=(8, 6))
        from .cards import CardList
        from .common import C_DROP_BG
        self.list = CardList(self, expand_on_click=True, on_double=lambda i: self.edit(i), bg=C_DROP_BG,
                             empty_text="Записів немає. «+ Додати» — новий запис (або «+ Креслення / + Шаблон» на «Запуску»).")
        self.list.pack(fill="both", expand=True)

    @property
    def tracker(self) -> Tracker:
        return Tracker(self.app.ctx.journal.folder, self.kind)

    def refresh(self):
        q = self.v_q.get().strip().lower()
        t = self.tracker
        items = []
        for it in t.all():
            if t.done(it) and not self.v_done.get():
                continue
            hay = " ".join(str(it.get(k) or "") for k in ("deal_title", "client", "what", "who", "where", "note")).lower()
            if q and q not in hay:
                continue
            items.append(self._card(t, it))
        self.list.set_items(items, keep_scroll=True)

    def _card(self, t: Tracker, it: dict) -> dict:
        where = fmt_date(it.get("visit_date")) if self.kind == "templates" else it.get("where")
        c_what, c_who, c_where = self.cfg["cols"]
        parts = [it.get("what"), f"{c_who.lower()}: {it['who']}" if it.get("who") else "",
                 (f"виїзд {where}" if self.kind == "templates" else where) if where else ""]
        days = t.days_on_stage(it)
        done = t.done(it)
        details = [("Угода", it.get("deal_title") or it.get("client")), (c_what, it.get("what")), (c_who, it.get("who")),
                   (c_where, where), ("Примітка", it.get("note"))]
        for st in self.cfg["stages"]:
            dt = (it.get("stage_dates") or {}).get(st)
            if dt:
                details.append((st, fmt_date(dt)))
        if it.get("files"):
            details.append(("Файли", ", ".join(os.path.basename(p) for p in it["files"])))
        actions = []
        nxt = t.next_stage(it)
        if nxt:
            actions.append((f"Далі → {nxt}", lambda i=it["id"]: self.advance(i)))
        actions.append(("Змінити", lambda i=it["id"]: self.edit(i)))
        if it.get("files"):
            actions.append(("Показати файл", lambda p=it["files"][-1]: show_in_folder(p)))
        if it.get("deal_key"):
            actions.append(("Відкрити угоду", lambda k=it["deal_key"]: self.app.open_deal(k)))
        return {"id": it["id"], "title": it.get("deal_title") or it.get("client") or "—",
                "sub": " · ".join(p for p in parts if p), "right": it.get("stage"),
                "right_sub": "завершено" if done else (f"{days} дн. на етапі" if days is not None else ""),
                "stripe": C_RED if t.overdue(it) else ("#1d2618" if done else "#9aa88f"),
                "details": details, "actions": actions}

    def _get(self, item_id: str) -> Optional[dict]:
        return next((it for it in self.tracker.all() if it["id"] == item_id), None)

    def add(self, deal: Optional[dict] = None):
        TrackerForm(self.app, self.kind, deal=deal, on_done=lambda it: self.refresh())

    def edit(self, item_id: str):
        it = self._get(item_id)
        if it:
            TrackerForm(self.app, self.kind, item=it, on_done=lambda x: self.refresh())

    def advance(self, item_id: str):
        it = self._get(item_id)
        if not it:
            return
        t = self.tracker
        nxt = t.next_stage(it)
        if nxt:
            t.set_stage(it, nxt, self.app.ctx.user)
            self.refresh()


class TrackerForm(tk.Toplevel):
    def __init__(self, app, kind: str, item: Optional[dict] = None, deal: Optional[dict] = None,
                 on_done: Optional[Callable] = None):
        super().__init__(app.root)
        self.app, self.kind, self.cfg, self.on_done = app, kind, KINDS[kind], on_done
        self.t = Tracker(app.ctx.journal.folder, kind)
        self.item = item
        self.deal_key = (item or {}).get("deal_key") or (deal or {}).get("key")
        self._choices = {}
        self.title(self.cfg["title"] + (" — зміна" if item else " — новий запис"))
        self.transient(app.root)
        self.geometry("+%d+%d" % (app.root.winfo_rootx() + 160, app.root.winfo_rooty() + 80))
        self.resizable(True, False)
        self.columnconfigure(0, weight=1)
        self._build(deal)
        self.grab_set()
        self.focus_force()

    def _build(self, deal):
        it = self.item or {}
        pad = {"padx": 16}
        ttk.Label(self, text=self.cfg["title"], font=FONT_H).grid(row=0, column=0, sticky="w", pady=(14, 6), **pad)
        f = ttk.Frame(self)
        f.grid(row=1, column=0, sticky="ew", pady=4, **pad)
        f.columnconfigure(1, weight=1)
        start = it.get("deal_title") or (_deal_label(deal) if deal else "")
        self.v_deal = tk.StringVar(value=start)
        self.cb_deal = ttk.Combobox(f, textvariable=self.v_deal, width=46)
        self.cb_deal.bind("<KeyRelease>", lambda e: self._search_deals())
        self.cb_deal.bind("<<ComboboxSelected>>", lambda e: self._deal_chosen())
        self.v_what = tk.StringVar(value=it.get("what") or "")
        self.v_who = tk.StringVar(value=it.get("who") or "")
        self.v_where = tk.StringVar(value=(fmt_date(it.get("visit_date")) if self.kind == "templates" else it.get("where") or ""))
        self.v_stage = tk.StringVar(value=it.get("stage") or self.cfg["stages"][0])
        self.v_note = tk.StringVar(value=it.get("note") or "")
        where_w = (ttk.Combobox(f, textvariable=self.v_where, values=self.cfg["where_values"], width=46)
                   if self.cfg["where_values"] else ttk.Entry(f, textvariable=self.v_where, width=48))
        rows = [("Угода", self.cb_deal), (self.cfg["what"], ttk.Entry(f, textvariable=self.v_what, width=48)),
                (self.cfg["who"], ttk.Entry(f, textvariable=self.v_who, width=48)), (self.cfg["where"], where_w),
                ("Етап", ttk.Combobox(f, textvariable=self.v_stage, values=self.cfg["stages"], state="readonly", width=46)),
                ("Примітка", ttk.Entry(f, textvariable=self.v_note, width=48))]
        for i, (label, w) in enumerate(rows):
            ttk.Label(f, text=label).grid(row=i, column=0, sticky="w", padx=(0, 10), pady=3)
            w.grid(row=i, column=1, sticky="ew", pady=3)
        ttk.Label(f, text="Угоду — почніть вводити назву або прізвище й оберіть зі списку."
                  + (" Дата — у форматі 16.11.2026." if self.kind == "templates" else ""),
                  foreground=C_MUTED, font=FONT_S).grid(row=len(rows), column=1, sticky="w")

        ff = ttk.Frame(self)
        ff.grid(row=2, column=0, sticky="ew", pady=(10, 0), **pad)
        ttk.Label(ff, text="Файли", font=FONT_B).pack(anchor="w")
        self.files = list(it.get("files") or [])
        self.lb = tk.Listbox(ff, height=3, activestyle="none", relief="flat", highlightthickness=1, bg="#ffffff",
                             highlightbackground="#dbe3d3", highlightcolor="#4b7d22", selectbackground="#dcebc9",
                             selectforeground="#1d2618")
        self.lb.pack(fill="x", pady=(4, 4))
        self.lb.bind("<Double-1>", lambda e: self._open_file())
        for p in self.files:
            self.lb.insert("end", os.path.basename(p))
        fb = ttk.Frame(ff)
        fb.pack(anchor="w")
        ttk.Button(fb, text="Додати файл…", command=self._add_file).pack(side="left")
        ttk.Button(fb, text="Відкрити", command=self._open_file).pack(side="left", padx=8)

        if it.get("history"):
            hist = "; ".join(f"{h['at'][:10]} {h['by']}: {h['what']}" for h in it["history"][-4:])
            ttk.Label(self, text="Історія: " + hist, foreground=C_MUTED, font=FONT_S, wraplength=px(560),
                      justify="left").grid(row=3, column=0, sticky="w", pady=(8, 0), **pad)

        bar = ttk.Frame(self)
        bar.grid(row=4, column=0, sticky="ew", pady=(12, 14), **pad)
        self.status = ttk.Label(bar, text="", foreground=C_MUTED, wraplength=px(300))
        self.status.pack(side="left", fill="x", expand=True)
        ttk.Button(bar, text="Скасувати", command=lambda: self._close(None)).pack(side="right", padx=(6, 0))
        ttk.Button(bar, text="Зберегти", style="Accent.TButton", command=self._save).pack(side="right")
        if self.item:
            ttk.Button(bar, text="Видалити", command=self._delete).pack(side="right", padx=(0, 12))
        self.bind("<Escape>", lambda e: self._close(None))

    # ---------- угода ----------
    def _search_deals(self):
        text = self.v_deal.get().strip()
        if len(text) < 2:
            return
        found = self.app.ctx.deals.search(text, limit=30)
        self._choices = {_deal_label(d): d for d in found}
        self.cb_deal.configure(values=list(self._choices))

    def _deal_chosen(self):
        d = self._choices.get(self.v_deal.get())
        if d:
            self.deal_key = d["key"]

    # ---------- файли ----------
    def _add_file(self):
        paths = filedialog.askopenfilenames(parent=self, title="Файл креслення / фото шаблону")
        if not paths:
            return
        tmp = dict(self.item or {}, deal_title=self.v_deal.get().strip())
        try:
            for p in paths:
                dst = self.t.store_file(self.app.ctx.settings["files_root"], tmp, p)
                self.files.append(dst)
                self.lb.insert("end", os.path.basename(dst))
        except OSError as e:
            self.status.configure(text=f"Не вдалося скопіювати: {e}", foreground=C_RED)

    def _open_file(self):
        sel = self.lb.curselection()
        if sel:
            open_path(self.files[sel[0]])

    # ---------- збереження ----------
    def _save(self):
        title = self.v_deal.get().strip()
        if not title:
            self.status.configure(text="Вкажіть угоду.", foreground=C_RED)
            return
        d = self.app.ctx.deals.get(self.deal_key) if self.deal_key else None
        if d and title not in (_deal_label(d), d.get("title")):
            d, self.deal_key = None, None   # назву переписали вручну — запис без прив’язки до CRM
        values = {"deal_key": self.deal_key, "deal_title": d["title"] if d else title, "client": (d or {}).get("client", ""),
                  "what": self.v_what.get().strip(), "who": self.v_who.get().strip(), "note": self.v_note.get().strip(),
                  "files": self.files}
        if self.kind == "templates":
            vd = try_date(self.v_where.get())
            if vd == BAD_DATE:
                self.status.configure(text="Не розумію дату виїзду. Приклад: 25.11.2026", foreground=C_RED)
                return
            values["visit_date"] = vd
            values["where"] = ""
        else:
            values["where"] = self.v_where.get().strip()
        user = self.app.ctx.user
        try:
            if self.item:
                it = self.item
                it.update(values)
                self.t.save(it, user, "змінено")
                self.t.set_stage(it, self.v_stage.get(), user)
            else:
                it = self.t.new(user, **values)
                stage = self.v_stage.get()
                it["stage"], it["stage_dates"] = stage, {stage: it["stage_dates"].popitem()[1]}
                self.t.save(it, user, f"створено, етап: {stage}")
        except OSError as e:
            self.status.configure(text=f"Не вдалося зберегти: {e}", foreground=C_RED)
            return
        self._close(it)

    def _delete(self):
        if ask(self, "Видалити запис?", "Запис зникне зі списку (файли на сервері лишаться).",
               ("Так, видалити", "Скасувати")) != "Так, видалити":
            return
        self.item["deleted"] = True
        self.t.save(self.item, self.app.ctx.user, "видалено")
        self._close(self.item)

    def _close(self, it):
        self.grab_release()
        self.destroy()
        if self.on_done:
            self.on_done(it)
