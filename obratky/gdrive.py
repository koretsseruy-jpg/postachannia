"""Google Диск на ПК (програма «Google Drive для комп'ютера»): знайти папку «Мій диск».

Звіт постачання і папка бухгалтерії, покладені в «Мій диск», самі синхронізуються в Google Диск — бухгалтерія
й керівник бачать їх з будь-якого комп'ютера чи телефону (drive.google.com), без доступу до мережевого диска.
"""
import os
import string
from typing import List

NAMES = ("My Drive", "Мій диск", "Мой диск", "Meine Ablage", "Mon Drive", "Mi unidad", "Moja dysk", "Mój dysk")
_custom = ""   # папку обрано вручну в Налаштуваннях (якщо Диск стоїть не там, де шукаємо)


def set_custom_root(path: str) -> None:
    global _custom
    _custom = path or ""


def _looks_like_drive(name: str) -> bool:
    n = name.lower()
    return n in {x.lower() for x in NAMES} or n.endswith(" drive") or n.endswith(" диск")


def roots() -> List[str]:
    """Папки «Мій диск» на цьому ПК (зазвичай G:\\Мій диск). Обрана вручну — першою."""
    out = []
    if _custom and os.path.isdir(_custom):
        out.append(_custom)
    for letter in string.ascii_uppercase[3:]:
        base = f"{letter}:\\"
        try:
            if not os.path.isdir(base):
                continue
            # Google Drive для комп'ютера: диск, у корені якого «Мій диск» (і часто «.shortcut-targets-by-id»)
            for n in os.listdir(base):
                if _looks_like_drive(n) and os.path.isdir(os.path.join(base, n)):
                    out.append(os.path.join(base, n))
        except OSError:
            continue
    home = os.path.expanduser("~")
    for rel in ("Google Drive", "My Drive", "Мій диск", "Google Диск", os.path.join("Google Drive", "My Drive"),
                os.path.join("Google Drive", "Мій диск")):
        p = os.path.join(home, rel)
        if os.path.isdir(p):
            out.append(p)
    seen, uniq = set(), []
    for p in out:
        k = os.path.normcase(os.path.abspath(p))
        if k not in seen:
            seen.add(k)
            uniq.append(p)
    return uniq


def default_folder() -> str:
    r = roots()
    return os.path.join(r[0], "Постачання") if r else ""


# ---------- журнал на Google Диску (без сервера) ----------
JOURNAL_REL = os.path.join("Постачання", "Журнал")
POINTER = "_ПЕРЕНЕСЕНО на Google Диск.json"


def journal_folder() -> str:
    """Де лежить (або ляже) журнал на Google Диску цього ПК: «Мій диск\\Постачання\\Журнал»."""
    r = roots()
    return os.path.join(r[0], JOURNAL_REL) if r else ""


def _has_journal(path: str) -> bool:
    return bool(path) and os.path.isdir(os.path.join(path, "records"))


def resolve_journal(path: str) -> str:
    """Куди насправді дивитися журнал. Якщо його перенесли на Google Диск (у старій папці лежить вказівник)
    або стара папка (сервер) недоступна, а на Google Диску цього ПК журнал уже є — повертаємо Google Диск."""
    target = journal_folder()
    try:
        moved = os.path.isfile(os.path.join(path, POINTER))
    except OSError:
        moved = False
    if moved and _has_journal(target):
        return target
    if not os.path.isdir(path or "") and _has_journal(target):
        return target
    return path


def move_journal(src: str, dst: str, progress=None) -> int:
    """Скопіювати журнал на Google Диск (усі підпапки й файли), потім лишити в старій папці вказівник,
    щоб інші ПК самі перейшли на Google Диск. → скільки файлів скопійовано."""
    import json
    import shutil
    files = []
    for base, dirs, names in os.walk(src):
        dirs[:] = [d for d in dirs if not d.startswith("_оновлення")]
        for n in names:
            if n.endswith(".tmp") or n == POINTER or ".tmp." in n:
                continue
            files.append(os.path.join(base, n))
    for i, f in enumerate(files):
        rel = os.path.relpath(f, src)
        out = os.path.join(dst, rel)
        os.makedirs(os.path.dirname(out), exist_ok=True)
        if not (os.path.isfile(out) and os.path.getsize(out) == os.path.getsize(f)
                and os.path.getmtime(out) >= os.path.getmtime(f)):
            shutil.copy2(f, out)
        if progress and i % 50 == 0:
            progress(f"Копіюю журнал на Google Диск: {i} з {len(files)}…")
    with open(os.path.join(src, POINTER), "w", encoding="utf-8") as fh:
        json.dump({"google_drive": JOURNAL_REL, "note": "Журнал перенесено на Google Диск. Програма «Постачання» "
                   "сама відкриє його там, якщо на ПК стоїть Google Drive для комп'ютера."}, fh, ensure_ascii=False, indent=1)
    return len(files)
