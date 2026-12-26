"""Форма перевірки обратки: показує розпізнане, працівник править і натискає «Зберегти»."""
import os
import tkinter as tk
from tkinter import ttk
from typing import Callable, Optional

from .. import service
from ..amounts import parse_amount
from ..journal import FAULTS, ORDER_TYPES, PRICE_SOURCES, STATUSES, today
from ..recognize import Recognition, save_override
from .common import (BAD_DATE, C_MUTED, C_RED, C_WARN_BG, C_WARN_FG, FONT_B, FONT_H, FONT_S, ask, fmt_date, fmt_money,
                     info, open_path, parse_ui_date, px, try_date)

PRODUCT_TYPES = ["ПВХ", "Фурнітура", "Скло", "Склопакет", "ТПП", "Двері ПВХ", "Двері метал", "Двері МК", "Двері",
                 "Підвіконня", "Відлив", "Ручки", "ПСУС", "Рулонка", "Жалюзі", "Сітка", "Дотягувач", "Лиштва",
                 "Алюміній", "Ущільнювач", "Автоматика", "Фарбування", "Інше"]


def edit_record(app, rec: dict, on_done: Optional[Callable] = None):
    """Відкрити запис журналу в потрібній формі (обратка / без обратки / склад / фарбування)."""
    deal = app.ctx.deals.get(rec["deal_key"]) if rec.get("deal_key") else None
    done = on_done or (lambda x: app.journal_changed())
    kind = rec.get("kind") or "obratka"
    if kind == "paint":
        from .paint_tab import PaintForm
        return PaintForm(app, deal, record=rec, on_done=done)
    if kind in ("no_doc", "stock"):
        return ItemForm(app, deal, kind, record=rec, on_done=done)
    return ObratkaForm(app, deal, None, record=rec, on_done=done)


def fault_values(app) -> list:
    """Підказки для «За чий рахунок»: стандартні + ті, що вже вписували."""
    used = [r.get("fault") for r in app.journal_cache() if r.get("fault")]
    return FAULTS + sorted({u for u in used if u not in FAULTS})


class ObratkaForm(tk.Toplevel):
    def __init__(self, app, deal: Optional[dict], file_path: Optional[str], rec: Optional[Recognition] = None,
                 record: Optional[dict] = None, on_done: Optional[Callable] = None, order: Optional[dict] = None):
        super().__init__(app.root)
        self.app, self.deal, self.file_path, self.rec, self.record, self.on_done = app, deal, file_path, rec, record, on_done
        self.edit = record is not None
        self.order = order or {}
        self.title("Редагувати обратку" if self.edit else "Перевірте обратку")
        self.transient(app.root)
        self.geometry("+%d+%d" % (app.root.winfo_rootx() + 120, app.root.winfo_rooty() + 60))
        self.resizable(True, False)
        self.columnconfigure(0, weight=1)
        self._build()
        self._fill()
        self.after(50, self._recheck)
        self.grab_set()
        self.focus_force()

    # ---------- побудова ----------
    def _build(self):
        pad = {"padx": 16}
        who = (self.deal or {}).get("client") or (self.deal or {}).get("title") or (
            self.record.get("client") if self.record else "Склад")
        head = ttk.Frame(self)
        head.grid(row=0, column=0, sticky="ew", pady=(14, 4), **pad)
        ttk.Label(head, text=who or "Склад (без угоди)", font=FONT_H).pack(anchor="w")
        sub = []
        if self.deal:
            sub.append(f"{self.deal['pipeline']} · {self.deal['status']} · менеджер {self.deal['manager'] or '—'}")
        if self.file_path:
            sub.append(os.path.basename(self.file_path))
        ttk.Label(head, text="  ·  ".join(sub), foreground=C_MUTED, font=FONT_S).pack(anchor="w")
        if self.file_path:
            ttk.Button(head, text="Відкрити файл", command=lambda: open_path(self.file_path)).pack(anchor="w", pady=(6, 0))

        self.warn = tk.Label(self, text="", bg=C_WARN_BG, fg=C_WARN_FG, justify="left", anchor="w",
                             wraplength=px(620), padx=12, pady=8, font=FONT_S)
        self.warn.grid(row=1, column=0, sticky="ew", pady=(8, 4), **pad)

        f = ttk.Frame(self)
        f.grid(row=2, column=0, sticky="ew", pady=4, **pad)
        f.columnconfigure(1, weight=1)
        names = [s["name"] for s in self.app.ctx.suppliers]
        self.v_sup = tk.StringVar()
        self.v_type = tk.StringVar()
        self.v_num = tk.StringVar()
        self.v_sum = tk.StringVar()
        self.v_launch = tk.StringVar()
        self.v_ready = tk.StringVar()
        self.v_arrival = tk.StringVar()
        self.v_status = tk.StringVar()
        self.v_note = tk.StringVar()
        self.v_delivery = tk.StringVar()
        self.v_imp = tk.BooleanVar()
        self.v_otype, self.v_fault = tk.StringVar(), tk.StringVar()
        self.h_sup, self.h_num, self.h_sum = (ttk.Label(f, foreground=C_MUTED, font=FONT_S) for _ in range(3))
        rows = [
            ("Вид", ttk.Combobox(f, textvariable=self.v_otype, values=ORDER_TYPES, width=34, state="readonly"), None),
            ("За чий рахунок", ttk.Combobox(f, textvariable=self.v_fault, values=fault_values(self.app), width=34), None),
            ("Постачальник", ttk.Combobox(f, textvariable=self.v_sup, values=names, width=34), self.h_sup),
            ("Тип товару", ttk.Combobox(f, textvariable=self.v_type, values=PRODUCT_TYPES, width=34), None),
            ("№ замовлення", ttk.Entry(f, textvariable=self.v_num, width=36), self.h_num),
            ("Сума закупки, грн", ttk.Entry(f, textvariable=self.v_sum, width=36), self.h_sum),
            ("Дата запуску", ttk.Entry(f, textvariable=self.v_launch, width=36), None),
            ("Орієнтовна готовність", ttk.Entry(f, textvariable=self.v_ready, width=36), None),
        ]
        if self.edit:
            rows.append(("Дата приходу", ttk.Entry(f, textvariable=self.v_arrival, width=36), None))
        rows += [
            ("Статус", ttk.Combobox(f, textvariable=self.v_status, values=STATUSES, width=34, state="readonly"), None),
            ("Примітка", ttk.Entry(f, textvariable=self.v_note, width=60), None),
            ("Доставка / монтаж", ttk.Entry(f, textvariable=self.v_delivery, width=60), None),
        ]
        for i, (label, w, hint) in enumerate(rows):
            ttk.Label(f, text=label).grid(row=i, column=0, sticky="w", padx=(0, 10), pady=3)
            w.grid(row=i, column=1, sticky="ew", pady=3)
            if hint is not None:
                hint.grid(row=i, column=2, sticky="w", padx=(10, 0))
        ttk.Checkbutton(f, text="Важливо (червона примітка)", variable=self.v_imp).grid(
            row=len(rows), column=1, sticky="w", pady=(2, 0))
        self.cur_label = ttk.Label(f, text="", foreground=C_MUTED, font=FONT_S)
        self.cur_label.grid(row=len(rows) + 1, column=1, sticky="w")
        ttk.Label(f, text="Дати — у форматі 16.11.2026", foreground=C_MUTED, font=FONT_S).grid(
            row=len(rows) + 2, column=1, sticky="w")
        self.v_sup.trace_add("write", lambda *a: self._schedule_recheck())
        self.v_num.trace_add("write", lambda *a: self._schedule_recheck())

        bar = ttk.Frame(self)
        bar.grid(row=3, column=0, sticky="ew", pady=(10, 14), **pad)
        self.status = ttk.Label(bar, text="", foreground=C_MUTED, wraplength=380)
        self.status.pack(side="left", fill="x", expand=True)
        self.btn_cancel = ttk.Button(bar, text="Скасувати" if self.edit else "Пропустити файл", command=self._cancel)
        self.btn_cancel.pack(side="right", padx=(6, 0))
        self.btn_save = ttk.Button(bar, text="Зберегти", style="Accent.TButton", command=self._save)
        self.btn_save.pack(side="right")
        self.bind("<Return>", lambda e: self._save())
        self.bind("<Escape>", lambda e: self._cancel())

    def _fill(self):
        src = self.record if self.edit else self.order
        self.v_otype.set(src.get("order_type") or "запуск")
        self.v_fault.set(src.get("fault") or "")
        if self.edit:
            r = self.record
            self.v_sup.set(r.get("supplier") or "")
            self.v_type.set(r.get("product_type") or "")
            self.v_num.set(r.get("number") or "")
            self.v_sum.set(fmt_money(r.get("sum_uah")))
            self.v_launch.set(fmt_date(r.get("launch_date")))
            self.v_ready.set(fmt_date(r.get("ready_date")))
            self.v_arrival.set(fmt_date(r.get("arrival_date")))
            self.v_status.set(r.get("status") or "в роботі")
            self.v_note.set(r.get("note") or "")
            self.v_delivery.set(r.get("delivery") or "")
            self.v_imp.set(bool(r.get("important")))
            if r.get("sum_foreign"):
                self.cur_label.configure(text=f"Валюта: {fmt_money(r['sum_foreign'])} {r.get('currency') or ''} × курс {r.get('rate') or '—'}")
            return
        rec = self.rec
        self.v_sup.set(rec.supplier.value or "")
        self.h_sup.configure(text=rec.supplier.how)
        self.v_type.set(rec.product_type or "")
        self.v_num.set(rec.number.value or "")
        self.h_num.configure(text=rec.number.how)
        self.v_sum.set(fmt_money(rec.sum_uah.value))
        self.h_sum.configure(text=rec.sum_uah.how)
        self.v_launch.set(fmt_date(today()))
        self.v_status.set("в роботі")
        if rec.sum_foreign:
            self.cur_label.configure(text=f"Валюта: {fmt_money(rec.sum_foreign)} {rec.currency or ''} × курс {rec.rate or '—'}")
        if rec.doc_type.value:
            self.title(f"Перевірте обратку — {rec.doc_type.value}" + (f" від {fmt_date(rec.date.value.isoformat())}" if rec.date.value else ""))

    # ---------- попередження ----------
    def _schedule_recheck(self):
        if getattr(self, "_rc", None):
            self.after_cancel(self._rc)
        self._rc = self.after(400, self._recheck)

    def _recheck(self):
        warns = [] if self.edit else list(self.rec.warnings)
        values = {"supplier": self.v_sup.get().strip(), "number": self.v_num.get().strip()}
        for w in service.precheck(self.app.ctx, self.deal, values):
            if self.edit and self.record.get("number") and f"№ {self.record['number']}" in w and \
                    self.record.get("client", "") in w:
                continue
            warns.append(w)
        warns = [w for w in warns if "ще не звірено" not in w]
        self.warn.configure(text="\n".join("• " + w for w in warns) if warns else "Перевірте постачальника, № і суму.")

    # ---------- збереження ----------
    def _values(self) -> Optional[dict]:
        try:
            sup = self.v_sup.get().strip()
            num = self.v_num.get().strip().lstrip("№").strip()
            if not sup:
                raise ValueError("Оберіть постачальника.")
            if not num and sup != "Склад":
                raise ValueError("Вкажіть № замовлення.")
            otype = self.v_otype.get()
            if otype == "перезамовлення" and not self.v_fault.get().strip():
                raise ValueError("Вкажіть, за чий рахунок перезамовлення.")
            s = self.v_sum.get().strip()
            amount = parse_amount(s) if s else None
            if s and amount is None:
                raise ValueError("Не розумію суму. Приклад: 4 514,00")
            v = {
                "supplier": sup, "product_type": self.v_type.get().strip(), "number": num,
                "sum_uah": amount,
                "launch_date": parse_ui_date(self.v_launch.get()) or today(),
                "ready_date": parse_ui_date(self.v_ready.get()),
                "status": self.v_status.get() or "в роботі",
                "note": self.v_note.get().strip(), "important": bool(self.v_imp.get()),
                "delivery": self.v_delivery.get().strip(),
                "order_type": "" if otype in ("", "запуск") else otype,
                "fault": self.v_fault.get().strip() if otype not in ("", "запуск") else "",
            }
            if self.edit:
                v["arrival_date"] = parse_ui_date(self.v_arrival.get())
            elif self.rec:
                v.update({"number_full": self.rec.number_full or "", "doc_type": self.rec.doc_type.value or "",
                          "doc_date": self.rec.date.value.isoformat() if self.rec.date.value else None,
                          "currency": self.rec.currency, "sum_foreign": self.rec.sum_foreign, "rate": self.rec.rate})
            return v
        except ValueError as e:
            self.status.configure(text=str(e), foreground=C_RED)
            return None

    def _save(self):
        if str(self.btn_save["state"]) == "disabled":
            return
        v = self._values()
        if not v:
            return
        self.btn_save.configure(state="disabled")
        self.btn_cancel.configure(state="disabled")
        self.status.configure(text="Зберігаю…", foreground=C_MUTED)
        ctx = self.app.ctx
        # вчимося: якщо постачальника обрали вручну — запам’ятати його ЄДРПОУ для всіх ПК
        if self.rec and v["supplier"] != (self.rec.supplier.value or "") and self.rec.codes:
            try:
                save_override(self.app.overrides_path, v["supplier"], codes=self.rec.codes)
                self.app.reload_suppliers()
            except OSError:
                pass
        if self.edit:
            def task(progress):
                rec = self.record
                changed_crm = (rec.get("supplier"), str(rec.get("number")), rec.get("ready_date")) != \
                              (v["supplier"], str(v["number"]), v["ready_date"])
                rec.update(v)
                ctx.journal.save(rec, ctx.user, "змінено вручну")
                if rec.get("deal_key") and changed_crm:
                    rec = service.push_to_crm(ctx, rec, progress)
                return rec
        else:
            files = [{"path": self.file_path, "sha256": self.rec.sha256, "name": os.path.basename(self.file_path)}] \
                if self.file_path else []

            def task(progress):
                return service.save_obratka(ctx, self.deal, v, files, progress)
        self.app.worker.run(task, on_done=self._saved, on_error=self._failed,
                            progress=lambda m: self.status.configure(text=m))

    def _saved(self, rec):
        self.grab_release()
        self.destroy()
        if self.on_done:
            self.on_done(rec)
        crm = rec.get("crm") or {}
        if rec.get("deal_key") and crm.get("ok") is False:
            info(self.app.root, "Збережено з зауваженнями",
                 "Обратку збережено в журналі й на сервері.\n\nKeyCRM:\n" + "\n".join("• " + e for e in crm.get("errors", [])) +
                 "\n\nДописати в CRM пізніше можна кнопкою «Дописати в CRM» під таблицею.")

    def _failed(self, e):
        self.btn_save.configure(state="normal")
        self.btn_cancel.configure(state="normal")
        self.status.configure(text=f"Не вдалося зберегти: {e}", foreground=C_RED)

    def _cancel(self):
        if str(self.btn_cancel["state"]) == "disabled":
            return
        self.grab_release()
        self.destroy()
        if self.on_done:
            self.on_done(None)


SHOPS = ["Нова Лінія", "Епіцентр"]


class ItemForm(tk.Toplevel):
    """Без обратки — лише ціна (постачальник просто назвав ціну, купили в магазині) або «Взято зі складу».
    kind: "no_doc" | "stock"."""

    def __init__(self, app, deal: Optional[dict], kind: str, record: Optional[dict] = None,
                 on_done: Optional[Callable] = None, order: Optional[dict] = None):
        super().__init__(app.root)
        self.app, self.deal, self.record, self.on_done = app, deal, record, on_done
        self.order = order or {}
        self.kind = (record or {}).get("kind") or kind
        self.stock = self.kind == "stock"
        self.title(("Взято зі складу" if self.stock else "Без обратки — лише ціна") + (" (зміна)" if record else ""))
        self.transient(app.root)
        self.geometry("+%d+%d" % (app.root.winfo_rootx() + 160, app.root.winfo_rooty() + 80))
        self.resizable(True, False)
        self.columnconfigure(0, weight=1)
        self._build()
        self._fill()
        self.grab_set()
        self.focus_force()
        self.e_what.focus_set()

    def _build(self):
        pad = {"padx": 16}
        who = (self.deal or {}).get("title") or (self.record or {}).get("deal_title") or "Склад"
        head = ttk.Frame(self)
        head.grid(row=0, column=0, sticky="ew", pady=(14, 4), **pad)
        ttk.Label(head, text=who, font=FONT_H).pack(anchor="w")
        hint = ("Що взяли зі складу під цю угоду. Вартість — орієнтовна, для бюджету й бухгалтерії."
                if self.stock else
                "Коли рахунку немає: постачальник назвав ціну або купуємо в магазині (Нова Лінія, Епіцентр). "
                "Позиція піде в журнал і в реєстр для бухгалтерії; у CRM нічого не пишеться.")
        ttk.Label(head, text=hint, foreground=C_MUTED, font=FONT_S, wraplength=px(560), justify="left").pack(anchor="w", pady=(2, 0))

        f = ttk.Frame(self)
        f.grid(row=1, column=0, sticky="ew", pady=8, **pad)
        f.columnconfigure(1, weight=1)
        self.v_what, self.v_qty, self.v_sup, self.v_sum = (tk.StringVar() for _ in range(4))
        self.v_src, self.v_ready, self.v_note = (tk.StringVar() for _ in range(3))
        self.v_got = tk.BooleanVar()
        self.v_otype, self.v_fault = tk.StringVar(), tk.StringVar()
        self.e_what = ttk.Combobox(f, textvariable=self.v_what, values=PRODUCT_TYPES, width=34)
        rows = [("Вид", ttk.Combobox(f, textvariable=self.v_otype, values=ORDER_TYPES, width=34, state="readonly")),
                ("За чий рахунок", ttk.Combobox(f, textvariable=self.v_fault, values=fault_values(self.app), width=34)),
                ("Що" if not self.stock else "Що взяли", self.e_what),
                ("Кількість", ttk.Entry(f, textvariable=self.v_qty, width=36))]
        if not self.stock:
            names = SHOPS + [s["name"] for s in self.app.ctx.suppliers if s["name"] not in SHOPS]
            rows += [("Де / у кого", ttk.Combobox(f, textvariable=self.v_sup, values=names, width=34)),
                     ("Сума, грн", ttk.Entry(f, textvariable=self.v_sum, width=36)),
                     ("Звідки ціна", ttk.Combobox(f, textvariable=self.v_src, values=PRICE_SOURCES, width=34, state="readonly")),
                     ("Готовність (якщо чекаємо)", ttk.Entry(f, textvariable=self.v_ready, width=36))]
        else:
            rows += [("Орієнтовна вартість, грн", ttk.Entry(f, textvariable=self.v_sum, width=36))]
        rows.append(("Примітка", ttk.Entry(f, textvariable=self.v_note, width=60)))
        for i, (label, w) in enumerate(rows):
            ttk.Label(f, text=label).grid(row=i, column=0, sticky="w", padx=(0, 10), pady=3)
            w.grid(row=i, column=1, sticky="ew", pady=3)
        if not self.stock:
            ttk.Checkbutton(f, text="Вже отримали (купили в магазині / привезли)", variable=self.v_got).grid(
                row=len(rows), column=1, sticky="w", pady=(4, 0))
            ttk.Label(f, text="Дати — у форматі 16.11.2026", foreground=C_MUTED, font=FONT_S).grid(
                row=len(rows) + 1, column=1, sticky="w")

        bar = ttk.Frame(self)
        bar.grid(row=2, column=0, sticky="ew", pady=(10, 14), **pad)
        self.status = ttk.Label(bar, text="", foreground=C_MUTED, wraplength=px(300))
        self.status.pack(side="left", fill="x", expand=True)
        ttk.Button(bar, text="Скасувати", command=self._cancel).pack(side="right", padx=(6, 0))
        ttk.Button(bar, text="Зберегти", style="Accent.TButton", command=self._save).pack(side="right")
        if self.record:
            ttk.Button(bar, text="Видалити позицію", command=self._delete).pack(side="right", padx=(0, 12))
        self.bind("<Return>", lambda e: self._save())
        self.bind("<Escape>", lambda e: self._cancel())

    def _fill(self):
        r = self.record
        src = r or self.order
        self.v_otype.set(src.get("order_type") or "запуск")
        self.v_fault.set(src.get("fault") or "")
        if not r:
            self.v_src.set(PRICE_SOURCES[0])
            return
        self.v_what.set(r.get("product_type") or "")
        self.v_qty.set(r.get("qty") or "")
        self.v_sup.set(r.get("supplier") or "")
        self.v_sum.set(fmt_money(r.get("sum_uah")) if r.get("sum_uah") is not None else "")
        self.v_src.set(r.get("price_source") or PRICE_SOURCES[0])
        self.v_ready.set(fmt_date(r.get("ready_date")))
        self.v_note.set(r.get("note") or "")
        self.v_got.set(bool(r.get("arrival_date")))

    def _values(self) -> Optional[dict]:
        what = self.v_what.get().strip()
        s = self.v_sum.get().strip()
        amount = parse_amount(s) if s else None
        err = None
        if not what:
            err = "Вкажіть, що саме."
        elif s and amount is None:
            err = "Не розумію суму. Приклад: 1 250"
        elif not self.stock and amount is None:
            err = "Вкажіть суму — без неї бухгалтерії нічого передати."
        elif self.v_otype.get() == "перезамовлення" and not self.v_fault.get().strip():
            err = "Вкажіть, за чий рахунок перезамовлення."
        elif not self.stock and try_date(self.v_ready.get()) == BAD_DATE:
            err = "Не розумію дату готовності. Приклад: 28.11.2026"
        if err:
            self.status.configure(text=err, foreground=C_RED)
            return None
        otype = self.v_otype.get()
        v = {"kind": self.kind, "product_type": what, "qty": self.v_qty.get().strip(), "sum_uah": amount,
             "note": self.v_note.get().strip(), "number": "",
             "order_type": "" if otype in ("", "запуск") else otype,
             "fault": self.v_fault.get().strip() if otype not in ("", "запуск") else ""}
        if self.stock:
            v.update({"supplier": "Склад", "price_source": "зі складу", "doc_type": "зі складу", "status": "прийнято",
                      "arrival_date": (self.record or {}).get("arrival_date") or today()})
        else:
            got = bool(self.v_got.get())
            old_arr = (self.record or {}).get("arrival_date")
            v.update({"supplier": self.v_sup.get().strip(), "price_source": self.v_src.get(), "doc_type": "без обратки",
                      "ready_date": parse_ui_date(self.v_ready.get()),
                      "arrival_date": (old_arr or today()) if got else None,
                      "status": "прийнято" if got else "в роботі"})
        return v

    def _save(self):
        v = self._values()
        if not v:
            return
        try:
            rec = service.save_item(self.app.ctx, self.deal, v, self.record)
        except OSError as e:
            self.status.configure(text=f"Не вдалося зберегти: {e}", foreground=C_RED)
            return
        self._close(rec)

    def _delete(self):
        if ask(self, "Видалити позицію?", "Позиція зникне з журналу й реєстру для бухгалтерії.",
               ("Так, видалити", "Скасувати")) != "Так, видалити":
            return
        self.record["replaced"] = True
        self.app.ctx.journal.save(self.record, self.app.ctx.user, "видалено")
        self._close(self.record)

    def _close(self, rec):
        self.grab_release()
        self.destroy()
        if self.on_done:
            self.on_done(rec)

    def _cancel(self):
        self._close(None)
