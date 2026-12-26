"""«Бухгалтерія»: реєстр угод, по яких запущено все (як було), і журнал таблицею — з усіма колонками,
фільтрами й експортом в Excel (той самий вигляд, що був у «Журналі» до блоків)."""
from tkinter import ttk

from .common import px
from .tabs import AccountingTab, JournalTab


class AccountingPage(ttk.Frame):
    def __init__(self, master, app):
        super().__init__(master, padding=px(12), style="Card.TFrame")
        self.app = app
        self.rowconfigure(0, weight=1)
        self.columnconfigure(0, weight=1)
        self.nb = ttk.Notebook(self)
        self.nb.grid(row=0, column=0, sticky="nsew")
        self.register = AccountingTab(self.nb, app)
        self.journal = JournalTab(self.nb, app)
        self.nb.add(self.register, text="  Реєстр  ")
        self.nb.add(self.journal, text="  Журнал (таблиця)  ")
        self.nb.bind("<<NotebookTabChanged>>", lambda e: self.refresh())

    def refresh(self):
        tab = self.nb.index(self.nb.select()) if self.nb.select() else 0
        (self.register if tab == 0 else self.journal).refresh()
