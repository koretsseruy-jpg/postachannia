"""Збереження файлу обратки в папку на сервері — як зараз:
<корінь>\\<рік>\\Обратки з заводу\\<Постачальник>\\<№ замовлення> <Ім'я Прізвище замовника>.<розширення>
"""
import datetime
import hashlib
import os
import re
import shutil

BAD = re.compile(r'[<>:"/\\|?*\x00-\x1f]')


def clean(name: str) -> str:
    name = BAD.sub(" ", name or "").strip().strip(".")
    return re.sub(r"\s+", " ", name)[:120] or "без назви"


def _sha(path: str) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def target_path(root: str, supplier: str, number: str, client: str, src: str, year: int = None) -> str:
    year = year or datetime.date.today().year
    ext = os.path.splitext(src)[1].lower()
    base = clean(f"{number} {client}".strip()) if (number or client) else clean(os.path.splitext(os.path.basename(src))[0])
    return os.path.join(root, str(year), "Обратки з заводу", clean(supplier or "Без постачальника"), base + ext)


def store_file(root: str, supplier: str, number: str, client: str, src: str, year: int = None) -> str:
    """Копіює файл; якщо такий самий уже є — повертає його шлях; якщо інший з такою назвою — додає (2), (3)…"""
    dst = target_path(root, supplier, number, client, src, year)
    os.makedirs(os.path.dirname(dst), exist_ok=True)
    stem, ext = os.path.splitext(dst)
    src_sha = _sha(src)
    i = 1
    while os.path.exists(dst):
        if _sha(dst) == src_sha:
            return dst
        i += 1
        dst = f"{stem} ({i}){ext}"
    shutil.copy2(src, dst)
    return dst
