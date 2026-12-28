"""Швидке читання папок з JSON-файлами на сервері (журнал, стани угод, машини, креслення, самовивіз).

Чому програма висла: кожне оновлення екрана наново відкривало сотні файлів на мережевому диску,
і робило це в головному потоці, поки вікно чекало. Тепер:
  • кожен файл читається один раз, далі — лише коли змінилися його дата або розмір;
  • вміст папки запам'ятовується на диску цього ПК (%APPDATA%\\Obratky\\cache), тож після запуску
    програма показує дані миттєво, а сервер перевіряє у фоні;
  • свої зміни програма кладе в пам'ять одразу після запису, не перечитуючи папку.
Один об'єкт на папку (JsonFolder.of), тож усі вкладки користуються тим самим кешем.
"""
import hashlib
import json
import os
import threading
from typing import Dict, List, Optional, Tuple

from .config import APP_DIR

CACHE_DIR = os.path.join(APP_DIR, "cache")


class JsonFolder:
    _registry: Dict[str, "JsonFolder"] = {}
    _reg_lock = threading.Lock()

    @classmethod
    def of(cls, folder: str) -> "JsonFolder":
        key = os.path.normcase(os.path.abspath(folder))
        with cls._reg_lock:
            jf = cls._registry.get(key)
            if jf is None:
                jf = cls._registry[key] = cls(folder)
            return jf

    def __init__(self, folder: str):
        self.folder = folder
        self._lock = threading.RLock()
        self._files: Dict[str, Tuple[float, int, dict]] = {}   # ім'я файлу → (mtime, size, дані)
        self._scanned = False   # чи вже перевіряли сервер у цьому запуску
        self._dirty = False
        self.version = 0        # +1 щоразу, коли скан знайшов зміни
        h = hashlib.sha1(os.path.normcase(os.path.abspath(folder)).encode("utf-8")).hexdigest()[:16]
        self._snap = os.path.join(CACHE_DIR, f"{h}.json")
        self._load_snapshot()

    # ---------- знімок на диску цього ПК ----------
    def _load_snapshot(self):
        try:
            with open(self._snap, encoding="utf-8") as f:
                data = json.load(f)
            if data.get("folder") == self.folder:
                self._files = {k: (v[0], v[1], v[2]) for k, v in data.get("files", {}).items()}
        except (OSError, ValueError, TypeError, IndexError):
            self._files = {}

    def save_snapshot(self):
        with self._lock:
            if not self._dirty:
                return
            data = {"folder": self.folder, "files": {k: list(v) for k, v in self._files.items()}}
            self._dirty = False
        try:
            os.makedirs(CACHE_DIR, exist_ok=True)
            tmp = self._snap + ".tmp"
            with open(tmp, "w", encoding="utf-8") as f:
                json.dump(data, f, ensure_ascii=False, separators=(",", ":"), default=str)
            os.replace(tmp, self._snap)
        except OSError:
            pass

    # ---------- читання ----------
    def scan(self) -> List[dict]:
        """Перевірити папку на сервері: прочитати лише нові й змінені файли. Повільно лише вперше."""
        with self._lock:
            seen = set()
            changed = False
            try:
                entries = list(os.scandir(self.folder))
            except OSError:
                return self.cached()
            for entry in entries:
                name = entry.name
                if not name.endswith(".json"):
                    continue
                seen.add(name)
                try:
                    st = entry.stat()
                    old = self._files.get(name)
                    if old and old[0] == st.st_mtime and old[1] == st.st_size:
                        continue
                    with open(entry.path, encoding="utf-8") as f:
                        data = json.load(f)
                    self._files[name] = (st.st_mtime, st.st_size, data)
                    changed = True
                except (OSError, ValueError):
                    continue
            for name in [n for n in self._files if n not in seen]:
                del self._files[name]
                changed = True
            self._scanned = True
            if changed:
                self._dirty = True
                self.version += 1
            return self.cached()

    def cached(self) -> List[dict]:
        """Те, що вже відомо, без звернення до сервера."""
        with self._lock:
            return [v[2] for v in self._files.values()]

    def items(self) -> List[dict]:
        """Дані без очікування: з пам'яті / знімка. На новому ПК спершу порожньо — сервер читається у фоні."""
        return self.cached()

    @classmethod
    def scan_all(cls) -> int:
        """Перевірити на сервері всі папки, які програма вже читала, і зберегти знімки. → «версія» всього."""
        with cls._reg_lock:
            folders = list(cls._registry.values())
        total = 0
        for jf in folders:
            jf.scan()
            jf.save_snapshot()
            total += jf.version
        return total

    @classmethod
    def unscanned(cls) -> bool:
        """Чи є папки, які ще жодного разу не перевіряли на сервері (з'явилися під час фонової перевірки)."""
        with cls._reg_lock:
            return any(not jf._scanned for jf in cls._registry.values())

    @property
    def scanned(self) -> bool:
        return self._scanned

    # ---------- запис ----------
    def write(self, name: str, data: dict) -> None:
        """Записати файл (через тимчасовий, щоб інший ПК не прочитав половину) і одразу оновити кеш."""
        import uuid
        path = os.path.join(self.folder, name)
        tmp = f"{path}.{uuid.uuid4().hex[:6]}.tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=1, default=str)
        replace_retry(tmp, path)
        try:
            st = os.stat(path)
            with self._lock:
                self._files[name] = (st.st_mtime, st.st_size, json.loads(json.dumps(data, default=str)))
                self._dirty = True
        except OSError:
            pass

    def get(self, name: str) -> Optional[dict]:
        with self._lock:
            v = self._files.get(name)
            return v[2] if v else None


def replace_retry(tmp: str, path: str, tries: int = 8) -> None:
    """os.replace з повторами: Google Диск (і антивірус) на мить тримає щойно записаний файл.
    Якщо замінити так і не вдалося — пишемо поверх напряму, тимчасовий файл прибираємо."""
    import shutil
    import time
    for i in range(tries):
        try:
            os.replace(tmp, path)
            return
        except PermissionError:
            time.sleep(0.15 * (i + 1))
        except OSError:
            break          # інший диск (WinError 17: C: → G: Google Диск) — лише копіювати
    copy_retry(tmp, path)
    try:
        os.remove(tmp)
    except OSError:
        pass


def copy_retry(src: str, dst: str, tries: int = 8) -> None:
    """Записати копію поверх dst (працює й між дисками, напр. C: → G: Google Диск); повтори, поки файл зайнятий.
    PermissionError після всіх спроб — файл відкритий (напр. в Excel)."""
    import shutil
    import time
    for i in range(tries):
        try:
            shutil.copyfile(src, dst)
            break
        except PermissionError:
            if i == tries - 1:
                raise
            time.sleep(0.2 * (i + 1))
    try:
        os.remove(src)
    except OSError:
        pass
