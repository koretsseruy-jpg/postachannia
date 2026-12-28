"""Головне вікно програми «Постачання»: бічне меню + сторінки. Тема — Sun Valley (вигляд Windows 11)."""
import ctypes
import datetime
import os
import tkinter as tk
import traceback
from tkinter import ttk

from .. import APP_NAME, EXE_NAME, __version__, directions, service
from ..config import APP_DIR, Settings
from ..crm import CrmError, KeyCRM
from ..deals import DealIndex
from ..folder_cache import JsonFolder
from ..journal import Journal
from ..recognize import load_suppliers
from . import theme
from .common import (C_LINE, C_SIDE_HOVER, C_SIDE_MARK, C_SIDE_MUTED, C_SIDE_SEL, C_SIDE_TEXT, C_SIDEBAR, FONT_ICON,
                     FONT_NAV, FONT_S, ICON_ICO, ICON_PNG, Worker, edit_support, info, init_scale, px)
from .launch_tab import LaunchTab
from .accounting_page import AccountingPage
from .arrivals_tab import ArrivalsTab
from .journal_cards import JournalCardsTab
from .tabs import AccountingTab, JournalTab, NotLaunchedTab, ReconcileTab, SettingsTab
from .paint_tab import PaintTab
from .pickup_tab import PickupTab
from .reorders_tab import ReordersTab
from .tracker_tab import TrackerTab

try:
    from tkinterdnd2 import TkinterDnD
except ImportError:
    TkinterDnD = None

# ключ, назва, підзаголовок, значок (шрифт Segoe MDL2 Assets — є в кожній Windows 10/11)
PAGES = [
    ("launch", "Запуск", "Знайдіть угоду, перетягніть файли обраток, перевірте — і «Зберегти».", ""),
    ("journal", "Журнал", "Усі обратки — замість Excel-звіту постачання.", ""),
    ("arrivals", "Приходи", "Що має приїхати з заводів і коли. Позначайте, що прийшло.", ""),
    ("pickup", "Самовивіз", "Конструкції, які клієнт забирає сам: готується → готово до видачі → видано.", "\uE7B8"),
    ("notlaunched", "Не запущено", "Угоди в статусі запуску без обраток — для зборів.", ""),
    ("reorders", "Перезамовлення", "Реєстр перезамовлень (за чий рахунок) і дозамовлень.", "\uE72C"),
    ("paint", "Фарбування", "Що веземо на фарбування: треба завезти → завезено → забрати → забрали.", "\uE790"),
    ("drawings", "Креслення скла", "Хто, де й що креслить — від «потрібно» до «передано на завод».", "\uE70F"),
    ("templates", "Шаблони перил", "Шаблони для скляних перил: хто знімає, коли виїзд, чи передано на завод.", "\uE7C3"),
    ("accounting", "Бухгалтерія", "Реєстр по угодах, де запущено все, — замість паперу.", ""),
    ("reconcile", "Звірка", "Порівняння з актом звірки постачальника.", ""),
    ("settings", "Налаштування", "Хто працює, папки, ключ KeyCRM, перенесення старого звіту.", ""),
]


class App:
    def __init__(self):
        try:
            ctypes.windll.shcore.SetProcessDpiAwareness(1)
        except (AttributeError, OSError):
            pass
        try:  # власна іконка на панелі задач, а не значок Python
            ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("Aneta." + EXE_NAME)
        except (AttributeError, OSError):
            pass
        self.root = TkinterDnD.Tk() if TkinterDnD else tk.Tk()
        self.root.title(f"{APP_NAME} — Aneta")
        init_scale(self.root)
        try:
            self.root.iconbitmap(default=ICON_ICO)
        except tk.TclError:
            pass
        self.root.geometry("1360x820")
        self.root.minsize(1100, 680)
        try:
            self.root.state("zoomed")
        except tk.TclError:
            pass
        self._style()
        self.worker = Worker(self.root)
        self._jcache = None
        self.settings = Settings()
        self._init_ctx()
        self._build()
        self.root.report_callback_exception = self._on_error
        self.root.after(300, self._startup)

    # ---------- стан ----------
    def _init_ctx(self):
        s = self.settings
        errors = []
        from .. import gdrive
        gdrive.set_custom_root(s.get("gdrive_root") or "")
        real = gdrive.resolve_journal(s["journal_dir"])
        if real != s["journal_dir"]:
            errors.append(f"Журнал тепер на Google Диску: {real}")
            s["journal_dir"] = real
            s.save()
        try:
            journal = Journal(s["journal_dir"])
        except OSError as e:
            errors.append(f"Папка журналу недоступна ({s['journal_dir']}): {e}. Працюю з локальною папкою.")
            journal = Journal(os.path.join(APP_DIR, "журнал-локально"))
        self.overrides_path = os.path.join(journal.folder, "suppliers_custom.json")
        self.team = directions.load_team(journal.folder)
        self.my_dirs = directions.mine(self.team, s.get("user") or "")
        crm = None
        if s.api_key():
            try:
                crm = KeyCRM(s.api_key())
            except CrmError as e:
                errors.append(str(e))
        self.ctx = service.Context(s, journal, DealIndex(), crm, load_suppliers(overrides_path=self.overrides_path))
        self._init_errors = errors

    def apply_settings(self):
        self._init_ctx()
        self._jcache = None
        self._refresh_header()
        self.refresh_current()
        if self.ctx.crm:
            self.sync()

    def reload_suppliers(self):
        self.ctx.suppliers = load_suppliers(overrides_path=self.overrides_path)

    def journal_cache(self):
        """Записи журналу з пам'яті (без очікування сервера; сервер перевіряється у фоні)."""
        if self._jcache is None:
            self._jcache = self.ctx.journal.known()
        return self._jcache

    def deal_states(self) -> dict:
        """Стани угод з пам'яті: {ключ угоди: стан}."""
        return {s.get("deal_key"): s for s in self.ctx.journal.all_deal_states()}

    # ---------- фонова перевірка сервера ----------
    def check_server(self):
        """У фоні перечитати змінені файли на сервері; якщо щось змінилося — перемалювати вкладку."""
        if getattr(self, "_checking", False):
            self._check_again = True
            return
        self._checking, self._check_again = True, False
        journal = self.ctx.journal

        def task(progress):
            journal.records.scan()
            journal.states.scan()
            return JsonFolder.scan_all()

        def done(version):
            self._checking = False
            if not getattr(self, "_offered", False):
                self._offered = True
                self.root.after(200, self._offer_report)
            if version != getattr(self, "_seen_version", 0):   # сканування знайшло зміни
                self._seen_version = version
                self._jcache = None
                self._render_current()
                self.ensure_mirror()   # звіт на Google Диску — одразу після будь-якої зміни журналу
            if self._check_again or JsonFolder.unscanned():
                self.check_server()

        def fail(e):
            self._checking = False
        self.worker.run(task, on_done=done, on_error=fail)

    # ---------- оновлення ----------
    def update_dir(self) -> str:
        from .. import updater
        return self.ctx.settings.get("update_dir") or updater.default_dir(self.ctx.journal.folder)

    def check_update(self, manual: bool = False):
        """У фоні подивитися папку оновлень; якщо є новіша версія — запропонувати встановити."""
        from .. import updater
        if updater.running_from_source() and not manual:
            return
        folder = self.update_dir()

        def done(found):
            if not found:
                if manual:
                    info(self.root, "Оновлення", f"У вас остання версія ({__version__}).")
                return
            if not manual and getattr(self, "_update_declined", None) == found["version"]:
                return
            from .common import ask
            text = (f"Є нова версія «{APP_NAME}»: {found['version']} (у вас {__version__}).\n\n"
                    + (found["notes"] + "\n\n" if found["notes"] else "")
                    + "Програма закриється приблизно на хвилину, встановить оновлення і відкриється знову. "
                      "Усе внесене вже збережено.")
            if ask(self.root, "Оновлення", text, ("Оновити зараз", "Пізніше")) == "Оновити зараз":
                self._install_update(found)
            else:
                self._update_declined = found["version"]
        self.worker.run(lambda p: updater.find(folder), on_done=done,
                        on_error=lambda e: manual and info(self.root, "Оновлення", f"Не вдалося перевірити: {e}"))

    def _install_update(self, found: dict):
        from .. import updater

        def task(progress):
            if found.get("url"):
                found["local"] = updater.download(found, progress)
            updater.install(found)

        def done(_):
            self.set_status("Встановлюю оновлення — програма відкриється знову за хвилину…")
            self.root.after(800, self.root.destroy)
        self.set_status(f"Завантажую оновлення {found['version']}…")
        self.worker.run(task, on_done=done, progress=self.set_status,
                        on_error=lambda e: info(self.root, "Не вдалося оновити", str(e)))

    def _update_tick(self):
        self.check_update()
        self.root.after(3600 * 1000, self._update_tick)

    def _offer_report(self):
        """Новий ПК: журнал і на сервері порожній — запропонувати перенести звіт постачання (один раз)."""
        s = self.ctx.settings
        if s.get("report_offer_done") or self.journal_cache():
            return
        from .common import ask
        s["report_offer_done"] = True
        s.save()
        if ask(self.root, "Журнал порожній", "На цьому ПК журнал постачання ще порожній.\n\nПеренести в нього звіт "
               "постачання (Excel)? Рядки аркуша «Запуск виправлено» стануть записами журналу; повторне "
               "перенесення не дублює.", ("Обрати звіт…", "Пізніше")) == "Обрати звіт…":
            self.show("settings")
            self.settings_tab.import_report(s.get("report_path", ""))

    def _tick(self):
        """Раз на хвилину — подивитися, що внесли інші ПК, і обмінятися з телефоном логіста."""
        self.check_server()
        self.sync_phone()
        self.root.after(60000, self._tick)

    def sync_phone(self, manual: bool = False):
        """Телефон логіста: записати logist.json на Google Диск і внести відмітки з marks.json."""
        folder = self.ctx.settings.get("mobile_dir")
        if not folder or getattr(self, "_phone_busy", False):
            return
        from .. import mobile_sync
        from ..trucks import Trucks
        from .pickup_tab import Pickups
        jf, user = self.ctx.journal.folder, self.ctx.user
        records = self.journal_cache()
        from .. import crm_links
        keys = {r["deal_key"] for r in records if r.get("deal_key")}
        for t in Trucks(jf).all():
            keys.update(t.get("deal_keys") or [])
        linked = {k: self.ctx.deals.get(k) for k in keys if self.ctx.deals.get(k)}
        pipes = {k: d.get("pipeline_id") for k, d in linked.items()}
        links = lambda key: crm_links.url_for(jf, key, pipes.get(key)) or ""
        self._phone_busy = True

        def task(progress):
            pk = Pickups(jf)
            n = mobile_sync.apply_marks(jf, mobile_sync.read_marks(folder), user, pk)
            mobile_sync.write(folder, mobile_sync.build(jf, records, pk.all(), links, linked))
            return n

        def done(n):
            self._phone_busy = False
            if n:
                self.set_status(f"З телефону логіста внесено відміток: {n}.")
                self.check_server()
            elif manual:
                self.set_status("Телефон логіста: дані оновлено.")

        def fail(e):
            self._phone_busy = False
            if manual:
                info(self.root, "Телефон логіста", f"Не вдалося записати в «{folder}»: {e}")
        self.worker.run(task, on_done=done, on_error=fail)

    def journal_changed(self):
        self._jcache = None
        self.refresh_current()
        self.schedule_mirror()

    # ---------- дубль звіту постачання в Excel ----------
    def schedule_mirror(self, delay_ms: int = 4000):
        """Після кожної зміни — перезаписати Excel-звіт з журналу (якщо ввімкнено в Налаштуваннях)."""
        s = self.ctx.settings
        if not (s.get("mirror_enabled") and s.get("mirror_path")):
            return
        if getattr(self, "_mirror_job", None):
            self.root.after_cancel(self._mirror_job)
        self._mirror_job = self.root.after(delay_ms, self.run_mirror)

    def ensure_mirror(self):
        """Звіт на Google Диску — щойно змінився журнал (з будь-якого ПК), а не лише після змін на цьому."""
        self.schedule_mirror(1500)

    def run_mirror(self, on_done=None):
        self._mirror_job = None
        path = self.ctx.settings.get("mirror_path")
        if not path:
            return
        journal, deals = self.ctx.journal, self.ctx.deals

        def task(progress):
            from .. import excel
            import tempfile
            from ..folder_cache import replace_retry
            # тимчасовий файл — на цьому ПК, не поруч зі звітом: Google Диск не синхронізує зайве
            tmp = os.path.join(tempfile.gettempdir(), f"obratky-report-{os.getpid()}.xlsx")
            excel.export_journal(journal.all(), deals, tmp)
            os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
            if os.path.exists(path):
                replace_retry(tmp, path)   # PermissionError лише якщо звіт відкритий в Excel
            else:
                import shutil
                shutil.move(tmp, path)
            return path

        def done(p):
            self.set_status(f"Звіт оновлено: {os.path.basename(p)} ({datetime.datetime.now():%H:%M})")
            if on_done:
                on_done(None)

        def fail(e):
            busy = isinstance(e, PermissionError) or "Permission" in str(e)
            self.set_status("Звіт відкритий в Excel — оновлю його, коли закриєте (спроба щохвилини)." if busy
                            else f"Не вдалося оновити звіт: {e}")
            if busy:
                self.schedule_mirror(60000)
            if on_done:
                on_done(e)
        self.worker.run(task, on_done=done, on_error=fail)

    # ---------- вигляд ----------
    def _style(self):
        theme.apply(self.root)
        edit_support(self.root)

    def _build(self):
        self.root.columnconfigure(1, weight=1)
        self.root.rowconfigure(0, weight=1)

        # ---- бічне меню (темно-зелене, як у KeyCRM — темне) ----
        side = tk.Frame(self.root, bg=C_SIDEBAR, width=px(232))
        side.grid(row=0, column=0, sticky="ns")
        side.grid_propagate(False)
        side.columnconfigure(0, weight=1)
        brand = tk.Frame(side, bg=C_SIDEBAR)
        brand.grid(row=0, column=0, sticky="ew", padx=px(14), pady=(px(16), px(20)))
        self._logo = self._load_logo(px(40))
        if self._logo:
            tk.Label(brand, image=self._logo, bg=C_SIDEBAR).pack(side="left", padx=(0, px(10)))
        names = tk.Frame(brand, bg=C_SIDEBAR)
        names.pack(side="left", fill="x")
        tk.Label(names, text=APP_NAME, bg=C_SIDEBAR, fg="#ffffff", font=("Segoe UI", 16, "bold")).pack(anchor="w")
        tk.Label(names, text="Aneta", bg=C_SIDEBAR, fg=C_SIDE_MUTED, font=FONT_S).pack(anchor="w")
        self.v_page = tk.StringVar(value="launch")
        self._nav = {}
        for i, (key, title, _, icon) in enumerate(PAGES):
            self._nav[key] = self._nav_item(side, key, title, icon)
            self._nav[key].grid(row=1 + i, column=0, sticky="ew", padx=px(8), pady=1)
        side.rowconfigure(1 + len(PAGES), weight=1)
        tk.Label(side, text=f"версія {__version__}", bg=C_SIDEBAR, fg=C_SIDE_MUTED, font=FONT_S).grid(
            row=2 + len(PAGES), column=0, sticky="w", padx=px(16), pady=(0, px(12)))

        # ---- права частина: біла шапка + сторінка на світлому тлі ----
        body = ttk.Frame(self.root, style="Page.TFrame")
        body.grid(row=0, column=1, sticky="nsew")
        body.columnconfigure(0, weight=1)
        body.rowconfigure(2, weight=1)
        top = ttk.Frame(body, style="Top.TFrame", padding=(px(20), px(10), px(16), px(10)))
        top.grid(row=0, column=0, sticky="ew")
        top.columnconfigure(0, weight=1)
        self.p_title = ttk.Label(top, text="", style="Title.TLabel")
        self.p_title.grid(row=0, column=0, sticky="w")
        self.p_sub = ttk.Label(top, text="", style="Sub.TLabel")
        self.p_sub.grid(row=1, column=0, sticky="w")
        who = ttk.Frame(top, style="Top.TFrame")
        who.grid(row=0, column=1, rowspan=2, sticky="e", padx=(16, 16))
        self.h_user = ttk.Label(who, text="", style="Top.TLabel", font=("Segoe UI", 11, "bold"), anchor="e")
        self.h_user.pack(anchor="e")
        self.h_sync = ttk.Label(who, text="", style="Sub.TLabel", anchor="e")
        self.h_sync.pack(anchor="e")
        btn = ttk.Button(top, text="⟳  Оновити з CRM", command=self.sync)
        btn.grid(row=0, column=2, rowspan=2, sticky="e")
        top.bind("<Configure>", lambda e: self.p_sub.configure(
            wraplength=max(px(200), e.width - who.winfo_reqwidth() - btn.winfo_reqwidth() - px(80))), add="+")
        tk.Frame(body, bg=C_LINE, height=1).grid(row=1, column=0, sticky="ew")

        stack = ttk.Frame(body, style="Page.TFrame", padding=(px(16), px(14), px(16), 0))
        stack.grid(row=2, column=0, sticky="nsew")
        stack.columnconfigure(0, weight=1)
        stack.rowconfigure(0, weight=1)
        self.launch = LaunchTab(stack, self)
        self.journal_tab = JournalCardsTab(stack, self)
        self.arrivals = ArrivalsTab(stack, self)
        self.pickup = PickupTab(stack, self)
        self.notlaunched = NotLaunchedTab(stack, self)
        self.reorders = ReordersTab(stack, self)
        self.paint = PaintTab(stack, self)
        self.drawings = TrackerTab(stack, self, "drawings")
        self.templates = TrackerTab(stack, self, "templates")
        self.accounting = AccountingPage(stack, self)
        self.reconcile = ReconcileTab(stack, self)
        self.settings_tab = SettingsTab(stack, self)
        self.pages = {"launch": self.launch, "journal": self.journal_tab, "arrivals": self.arrivals, "pickup": self.pickup,
                      "notlaunched": self.notlaunched, "reorders": self.reorders, "paint": self.paint, "drawings": self.drawings, "templates": self.templates,
                      "accounting": self.accounting, "reconcile": self.reconcile, "settings": self.settings_tab}
        for p in self.pages.values():
            p.grid(row=0, column=0, sticky="nsew")

        self.statusbar = ttk.Label(body, text="", style="Page.TLabel", padding=(24, 6, 24, 8))
        self.statusbar.grid(row=3, column=0, sticky="ew")
        self._refresh_header()
        self.show("launch")

    def _load_logo(self, size: int):
        try:
            from PIL import Image, ImageTk
            return ImageTk.PhotoImage(Image.open(ICON_PNG).resize((size, size), Image.LANCZOS))
        except Exception:
            return None

    def _nav_item(self, parent, key: str, title: str, icon: str) -> tk.Frame:
        f = tk.Frame(parent, bg=C_SIDEBAR, cursor="hand2")
        bar = tk.Frame(f, bg=C_SIDEBAR, width=px(3), height=px(18))
        bar.pack(side="left", padx=(0, px(8)), pady=px(6))
        ico = tk.Label(f, text=icon, bg=C_SIDEBAR, fg=C_SIDE_MUTED, font=FONT_ICON, width=2)
        ico.pack(side="left", padx=(0, px(6)))
        lbl = tk.Label(f, text=title, bg=C_SIDEBAR, fg=C_SIDE_TEXT, font=FONT_NAV, anchor="w")
        lbl.pack(side="left", fill="x", expand=True, pady=px(5))
        f.bar, f.ico, f.lbl = bar, ico, lbl
        for w in (f, bar, ico, lbl):
            w.bind("<Button-1>", lambda e, k=key: self.show(k))
            w.bind("<Enter>", lambda e, k=key: self._nav_paint(k, hover=True))
            w.bind("<Leave>", lambda e, k=key: self._nav_paint(k))
        return f

    def _nav_paint(self, key: str, hover: bool = False):
        f = self._nav[key]
        sel = self.v_page.get() == key
        bg = C_SIDE_SEL if sel else (C_SIDE_HOVER if hover else C_SIDEBAR)
        for w in (f, f.ico, f.lbl):
            w.configure(bg=bg)
        f.bar.configure(bg=C_SIDE_MARK if sel else bg)
        f.ico.configure(fg=C_SIDE_MARK if sel else ("#ffffff" if hover else C_SIDE_MUTED))
        f.lbl.configure(font=("Segoe UI", 12, "bold") if sel else FONT_NAV,
                        fg="#ffffff" if (sel or hover) else C_SIDE_TEXT)

    def show(self, key: str):
        self.v_page.set(key)
        for k in self._nav:
            self._nav_paint(k)
        for k, title, sub, _ in PAGES:
            if k == key:
                self.p_title.configure(text=title)
                self.p_sub.configure(text=sub)
        self.pages[key].tkraise()
        self.refresh_current()

    def _refresh_header(self):
        s = self.ctx.settings
        self.h_user.configure(text=s.get("user") or "Хто працює? → Налаштування")
        synced = self.ctx.deals.synced_to
        if synced:
            t = datetime.datetime.strptime(synced, "%Y-%m-%d %H:%M:%S") + (datetime.datetime.now() - datetime.datetime.utcnow())
            self.h_sync.configure(text=f"CRM: {len(self.ctx.deals.deals)} угод · {t:%d.%m %H:%M}")
        else:
            self.h_sync.configure(text="Угоди з CRM ще не завантажено")
        self.set_status(f"Журнал: {self.ctx.journal.folder}")

    def set_status(self, text: str):
        self.statusbar.configure(text=text or "")

    def refresh_current(self):
        """Миттєво показати те, що вже в пам'яті, а сервер перевірити у фоні."""
        self._jcache = None
        self._render_current()
        self.check_server()

    def _render_current(self):
        key = self.v_page.get()
        tab = self.pages.get(key)
        if tab is self.launch:
            self.launch.refresh_list()
            self.launch.reload_deal()
        elif hasattr(tab, "refresh"):
            tab.refresh()

    # ---------- «в CRM» ----------
    def open_in_crm(self, deal_key: str):
        """Відкрити угоду / замовлення KeyCRM у браузері."""
        import webbrowser
        from .. import crm_links
        if not deal_key:
            return
        d = self.ctx.deals.get(deal_key) or {}
        url = crm_links.url_for(self.ctx.journal.folder, deal_key, d.get("pipeline_id"))
        if not url and crm_links.load(self.ctx.journal.folder).get(deal_key.split(":", 1)[0]):
            info(self.root, "в CRM", "Угоди немає в копії CRM на цьому ПК — натисніть «Оновити з CRM».")
            return
        if not url:
            kind = deal_key.split(":", 1)[0]
            if not self.ask_crm_link(kind):
                return
            url = crm_links.url_for(self.ctx.journal.folder, deal_key, d.get("pipeline_id"))
            if not url:
                return
        webbrowser.open(url)

    def ask_crm_link(self, kind: str = "card") -> bool:
        """Один раз: вставити посилання на будь-яку угоду (замовлення) з браузера — програма зрозуміє формат."""
        from .. import crm_links
        from .forms_link import LinkDialog
        what = "замовлення" if kind == "order" else "угоду"
        url = LinkDialog(self.root, what).result
        if not url:
            return False
        tpl = crm_links.template_from_example(url)
        if not tpl:
            info(self.root, "Не розумію посилання", "Скопіюйте адресу з браузера, коли відкрито угоду в KeyCRM, — "
                                                     "вона починається з https:// і містить номер угоди.")
            return False
        data = crm_links.load(self.ctx.journal.folder)
        got = crm_links.kind_of(url)
        data[got] = tpl
        try:
            crm_links.save(self.ctx.journal.folder, data)
        except OSError as e:
            info(self.root, "Не вдалося зберегти", str(e))
            return False
        if got != kind:
            info(self.root, "Посилання збережено", f"Це посилання на {'замовлення' if got == 'order' else 'угоду'}. "
                                                    f"Для кнопки «в CRM» тут потрібне посилання на {what}.")
            return False
        self.set_status("Формат посилань KeyCRM збережено для всіх ПК.")
        return True

    def open_deal(self, key: str):
        d = self.ctx.deals.get(key)
        if d:
            self.show("launch")
            self.launch.show_deal(d)

    # ---------- CRM ----------
    def _startup(self):
        for e in self._init_errors:
            info(self.root, "Увага", e)
        if not self.ctx.settings.get("user"):
            self.show("settings")
            info(self.root, "Вітаю!", "Вкажіть у «Налаштуваннях», хто працює на цьому ПК, і перевірте папки. "
                                      "Ключ KeyCRM вводиться один раз.")
        if not self.ctx.journal.records.cached():
            self.set_status("Перше читання журналу з сервера на цьому ПК — може тривати до хвилини, "
                            "далі програма відкриватиметься миттєво.")
        self.refresh_current()
        self.root.after(60000, self._tick)
        self.root.after(8000, self._update_tick)
        if self.ctx.crm:
            self.sync()
        else:
            self.set_status("Немає ключа KeyCRM — угоди не завантажуються (Налаштування → Ключ KeyCRM).")

    def sync(self):
        if not self.ctx.crm:
            info(self.root, "KeyCRM", "Вкажіть ключ KeyCRM у налаштуваннях.")
            return
        if getattr(self, "_syncing", False):
            return
        self._syncing = True
        first = not self.ctx.deals.synced_to
        self.set_status("Оновлюю угоди з KeyCRM…" + (" Перше завантаження — до 2 хв." if first else ""))

        def task(progress):
            return self.ctx.deals.sync(self.ctx.crm, self.ctx.settings["pipelines"], self.ctx.settings.get("sync_days", 180), progress)

        def done(n):
            self._syncing = False
            self._refresh_header()
            self.set_status(f"Угоди оновлено ({n} змінених).")
            self.refresh_current()

        def fail(e):
            self._syncing = False
            self.set_status(f"Не вдалося оновити угоди: {e}")
        self.worker.run(task, on_done=done, on_error=fail, progress=self.set_status)

    # ---------- помилки ----------
    def _on_error(self, exc, val, tb):
        text = "".join(traceback.format_exception(exc, val, tb))
        try:
            os.makedirs(APP_DIR, exist_ok=True)
            with open(os.path.join(APP_DIR, "errors.log"), "a", encoding="utf-8") as f:
                f.write(f"\n--- {datetime.datetime.now()}\n{text}")
        except OSError:
            pass
        info(self.root, "Помилка", f"{val}\n\nПодробиці записано в {os.path.join(APP_DIR, 'errors.log')}")

    def run(self):
        self.root.mainloop()


def main():
    App().run()


if __name__ == "__main__":
    main()
