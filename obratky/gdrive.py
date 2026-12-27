"""Google Диск на ПК (програма «Google Drive для комп'ютера»): знайти папку «Мій диск».

Звіт постачання і папка бухгалтерії, покладені в «Мій диск», самі синхронізуються в Google Диск — бухгалтерія
й керівник бачать їх з будь-якого комп'ютера чи телефону (drive.google.com), без доступу до мережевого диска.
"""
import os
import string
from typing import List

NAMES = ("My Drive", "Мій диск", "Мой диск", "Mein Ablage", "Моя папка")


def roots() -> List[str]:
    """Папки «Мій диск» на цьому ПК (зазвичай G:\\Мій диск)."""
    out = []
    for letter in string.ascii_uppercase[3:]:
        for n in NAMES:
            p = f"{letter}:\\{n}"
            if os.path.isdir(p):
                out.append(p)
    home = os.path.expanduser("~")
    for p in (os.path.join(home, "Google Drive"), os.path.join(home, "My Drive"), os.path.join(home, "Google Диск")):
        if os.path.isdir(p):
            out.append(p)
    return out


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
