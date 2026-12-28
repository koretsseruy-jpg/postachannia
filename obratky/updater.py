"""Оновлення програми без zip-архівів.

Основне джерело — GitHub: після кожної зміни в main GitHub сам збирає Postachannia-Setup-<версія>.exe і
викладає його в Releases (публічний репозиторій — пароль не потрібен). Програма раз на годину дивиться
останній реліз і, якщо він новіший, пропонує «Оновити зараз» — завантажує інсталятор і ставить його.
Запасне джерело (без інтернету до GitHub) — папка оновлень, як описано нижче.

Як це працює:
  • нову версію збирає GitHub (Actions) — виходить один файл Postachannia-Setup-<версія>.exe;
  • адміністратор один раз кладе його в папку оновлень (типово — <папка журналу>\\_оновлення, вона й так
    спільна для всіх ПК) кнопкою «Налаштування → Опублікувати оновлення…»; поруч записується version.json;
  • кожна «Постачання» при запуску (і раз на годину) у фоні дивиться version.json; якщо там новіша версія —
    пропонує «Оновити»: інсталятор запускається тихо, закриває програму, ставить нову і запускає її знову.
Налаштування, ключ KeyCRM і кеш лежать у %APPDATA%\\Obratky і при оновленні не змінюються.
"""
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from typing import Optional, Tuple

from . import __version__

INFO = "version.json"
GITHUB_REPO = "koretsseruy-jpg/postachannia"
LATEST_URL = f"https://api.github.com/repos/{GITHUB_REPO}/releases/latest"


def default_dir(journal_folder: str) -> str:
    return os.path.join(journal_folder, "_оновлення")


def parse_version(v: str) -> Tuple[int, ...]:
    return tuple(int(x) for x in re.findall(r"\d+", v or "")[:4]) or (0,)


def newer(a: str, b: str) -> bool:
    """Чи версія a новіша за b."""
    return parse_version(a) > parse_version(b)


def available(update_dir: str) -> Optional[dict]:
    """{"version", "file" (повний шлях), "notes"} — якщо в папці оновлень є новіша версія, інакше None."""
    try:
        with open(os.path.join(update_dir, INFO), encoding="utf-8") as f:
            info = json.load(f)
    except (OSError, ValueError):
        return None
    ver, name = str(info.get("version") or ""), str(info.get("file") or "")
    path = os.path.join(update_dir, os.path.basename(name))
    if not ver or not name or not newer(ver, __version__) or not os.path.isfile(path):
        return None
    return {"version": ver, "file": path, "notes": info.get("notes") or ""}


def version_from_name(path: str) -> Optional[str]:
    m = re.search(r"(\d+\.\d+(?:\.\d+){0,2})", os.path.basename(path))
    return m.group(1) if m else None


def publish(setup_path: str, update_dir: str, notes: str = "", by: str = "") -> str:
    """Покласти інсталятор у папку оновлень і записати version.json. → версія."""
    ver = version_from_name(setup_path)
    if not ver:
        raise ValueError("У назві файлу немає номера версії (очікую Postachannia-Setup-0.5.0.exe).")
    os.makedirs(update_dir, exist_ok=True)
    dst = os.path.join(update_dir, os.path.basename(setup_path))
    if os.path.abspath(dst) != os.path.abspath(setup_path):
        tmp = dst + ".part"
        shutil.copyfile(setup_path, tmp)
        os.replace(tmp, dst)
    tmp = os.path.join(update_dir, INFO + ".tmp")
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump({"version": ver, "file": os.path.basename(dst), "notes": notes, "published_by": by},
                  f, ensure_ascii=False, indent=1)
    os.replace(tmp, os.path.join(update_dir, INFO))
    return ver


def from_github(timeout: float = 10) -> Optional[dict]:
    """Останній реліз на GitHub, якщо він новіший: {"version", "url", "name", "notes"}; інакше None."""
    import urllib.request
    req = urllib.request.Request(LATEST_URL, headers={"Accept": "application/vnd.github+json",
                                                      "User-Agent": "Postachannia-updater"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            rel = json.loads(r.read().decode("utf-8"))
    except Exception:
        return None
    ver = (rel.get("tag_name") or "").lstrip("vV")
    asset = next((a for a in rel.get("assets") or []
                  if a.get("name", "").lower().startswith("postachannia-setup") and a["name"].lower().endswith(".exe")), None)
    if not ver or not asset or not newer(ver, __version__):
        return None
    return {"version": ver, "url": asset["browser_download_url"], "name": asset["name"],
            "notes": (rel.get("body") or "").strip()[:600]}


def find(update_dir: str) -> Optional[dict]:
    """Найновіше з двох джерел: GitHub і папка оновлень."""
    found = [x for x in (from_github(), available(update_dir)) if x]
    if not found:
        return None
    return max(found, key=lambda x: parse_version(x["version"]))


def download(info: dict, progress=None) -> str:
    """Завантажити інсталятор з GitHub у тимчасову папку. → шлях."""
    import urllib.request
    local = os.path.join(tempfile.gettempdir(), info.get("name") or f"Postachannia-Setup-{info['version']}.exe")
    req = urllib.request.Request(info["url"], headers={"User-Agent": "Postachannia-updater"})
    with urllib.request.urlopen(req, timeout=60) as r, open(local + ".part", "wb") as f:
        total = int(r.headers.get("Content-Length") or 0)
        done = 0
        while True:
            chunk = r.read(1 << 20)
            if not chunk:
                break
            f.write(chunk)
            done += len(chunk)
            if progress and total:
                progress(f"Завантажую оновлення {info['version']}: {done * 100 // total}%")
    os.replace(local + ".part", local)
    return local


def install(info: dict) -> None:
    """Скопіювати інсталятор на цей ПК (мережа може зникнути посеред встановлення) і запустити тихо.
    Інсталятор сам закриє програму, встановить нову версію і запустить її. Після виклику — вийти з програми."""
    if info.get("local"):
        local = info["local"]
    else:
        local = os.path.join(tempfile.gettempdir(), os.path.basename(info["file"]))
        shutil.copyfile(info["file"], local)
    flags = ["/SILENT", "/SUPPRESSMSGBOXES", "/NORESTART", "/CLOSEAPPLICATIONS"]
    creation = getattr(subprocess, "DETACHED_PROCESS", 0) | getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)
    subprocess.Popen([local] + flags, close_fds=True, creationflags=creation)


def running_from_source() -> bool:
    """Запущено з Python (розробка), а не встановлену програму — оновлення не пропонуємо."""
    return not getattr(sys, "frozen", False)
