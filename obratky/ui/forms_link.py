"""Діалог: вставити посилання на угоду / замовлення KeyCRM (для кнопки «в CRM»)."""
import tkinter as tk
from tkinter import ttk

from .common import C_MUTED, FONT_H, FONT_S, px


class LinkDialog(tk.Toplevel):
    def __init__(self, parent, what: str = "угоду"):
        super().__init__(parent)
        self.result = None
        self.title("Посилання на KeyCRM")
        self.transient(parent)
        self.resizable(False, False)
        ttk.Label(self, text=f"Вставте посилання на будь-яку {what}", font=FONT_H).pack(
            anchor="w", padx=px(16), pady=(px(14), px(4)))
        ttk.Label(self, text=f"Відкрийте в браузері будь-яку {what} в KeyCRM, скопіюйте адресу з адресного рядка "
                             "(Ctrl+L, Ctrl+C) і вставте сюди (Ctrl+V). Це потрібно один раз — далі кнопка «в CRM» "
                             "працюватиме на всіх ПК.", foreground=C_MUTED, font=FONT_S, wraplength=px(520),
                  justify="left").pack(anchor="w", padx=px(16))
        self.v = tk.StringVar()
        e = ttk.Entry(self, textvariable=self.v, width=70)
        e.pack(fill="x", padx=px(16), pady=px(10))
        bar = ttk.Frame(self)
        bar.pack(anchor="e", padx=px(16), pady=(0, px(14)))
        ttk.Button(bar, text="Скасувати", command=self.destroy).pack(side="right", padx=(6, 0))
        ttk.Button(bar, text="Зберегти", style="Accent.TButton", command=self._ok).pack(side="right")
        self.bind("<Return>", lambda ev: self._ok())
        self.bind("<Escape>", lambda ev: self.destroy())
        e.focus_set()
        self.grab_set()
        self.wait_window()

    def _ok(self):
        self.result = self.v.get().strip() or None
        self.destroy()
