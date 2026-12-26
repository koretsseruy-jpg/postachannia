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
