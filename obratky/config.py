"""Налаштування програми на цьому ПК (%APPDATA%\\Obratky\\settings.json).

Ключ KeyCRM зберігається зашифрованим засобами Windows (DPAPI): розшифрувати його
може лише цей користувач на цьому ПК. У файлі відкритим текстом ключа немає.
"""
import base64
import ctypes
import ctypes.wintypes as wt
import json
import os
from typing import Optional

APP_DIR = os.path.join(os.environ.get("APPDATA") or os.path.expanduser("~"), "Obratky")
SETTINGS_PATH = os.path.join(APP_DIR, "settings.json")

# Тестові папки за замовчуванням — поки невідомий шлях до сервера.
_DEFAULT_ROOT = os.path.join(os.path.expanduser("~"), "Documents", "Обратки (тест)")

DEFAULTS = {
    "user": "",
    "journal_dir": os.path.join(_DEFAULT_ROOT, "_журнал"),
    "files_root": _DEFAULT_ROOT,
    "accounting_dir": os.path.join(_DEFAULT_ROOT, "_бухгалтерія"),
    "sync_days": 180,
    # воронки, з якими працює постачання (без соцмереж, бази, найму, лендінгу)
    "pipelines": [1, 2, 3, 4, 5, 17, 18, 20, 22, 23],
    "crm_key": "",          # зашифрований DPAPI, base64
    "users": ["Валерія", "Катерина Д.", "Тетяна Б.", "Марія Д."],
}


class _Blob(ctypes.Structure):
    _fields_ = [("cbData", wt.DWORD), ("pbData", ctypes.POINTER(ctypes.c_char))]


def _blob(data: bytes) -> _Blob:
    buf = ctypes.create_string_buffer(data, len(data))
    return _Blob(len(data), ctypes.cast(buf, ctypes.POINTER(ctypes.c_char)))


def _dpapi(data: bytes, protect: bool) -> bytes:
    src, dst = _blob(data), _Blob()
    fn = ctypes.windll.crypt32.CryptProtectData if protect else ctypes.windll.crypt32.CryptUnprotectData
    ok = fn(ctypes.byref(src), None, None, None, None, 0x01, ctypes.byref(dst))  # UI_FORBIDDEN
    if not ok:
        raise OSError("DPAPI не спрацював")
    try:
        return ctypes.string_at(dst.pbData, dst.cbData)
    finally:
        ctypes.windll.kernel32.LocalFree(dst.pbData)


def protect(text: str) -> str:
    return base64.b64encode(_dpapi(text.encode("utf-8"), True)).decode("ascii")


def unprotect(blob: str) -> str:
    return _dpapi(base64.b64decode(blob), False).decode("utf-8")


class Settings(dict):
    def __init__(self):
        super().__init__(DEFAULTS)
        if os.path.isfile(SETTINGS_PATH):
            try:
                with open(SETTINGS_PATH, encoding="utf-8") as f:
                    self.update(json.load(f))
            except (OSError, ValueError):
                pass

    def save(self) -> None:
        os.makedirs(APP_DIR, exist_ok=True)
        tmp = SETTINGS_PATH + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(dict(self), f, ensure_ascii=False, indent=1)
        os.replace(tmp, SETTINGS_PATH)

    # ----- ключ KeyCRM -----
    def set_api_key(self, key: str) -> None:
        self["crm_key"] = protect(key.strip()) if key.strip() else ""
        self.save()

    def api_key(self) -> Optional[str]:
        env = os.environ.get("KEYCRM_API_KEY")
        if env:
            return env.strip()
        if self.get("crm_key"):
            try:
                return unprotect(self["crm_key"])
            except OSError:
                return None
        return _dev_key()

    def has_api_key(self) -> bool:
        return bool(self.api_key())


def _dev_key() -> Optional[str]:
    """Ключ з .env проєкту звітів по менеджерах — лише на ПК розробки."""
    path = os.path.join(os.path.expanduser("~"), "Documents", "keycrm-manager-trends", ".env")
    if not os.path.isfile(path):
        return None
    with open(path, encoding="utf-8") as f:
        for line in f:
            if line.strip().startswith("KEYCRM_API_KEY"):
                return line.split("=", 1)[1].strip().strip("'\"")
    return None


def app_dir(*parts) -> str:
    p = os.path.join(APP_DIR, *parts)
    os.makedirs(os.path.dirname(p) if parts else p, exist_ok=True)
    return p
