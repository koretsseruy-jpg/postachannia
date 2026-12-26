"""Розбір сум і дат з тексту документів."""
import datetime
import re
from typing import Optional

NUM_RE = r"-?\d[\d   ]*(?:[.,]\d+)?"

MONTHS = {
    # українська
    "січня": 1, "лютого": 2, "березня": 3, "квітня": 4, "травня": 5, "червня": 6,
    "липня": 7, "серпня": 8, "вересня": 9, "жовтня": 10, "листопада": 11, "грудня": 12,
    # російська (деякі заводи пишуть так)
    "января": 1, "февраля": 2, "марта": 3, "апреля": 4, "мая": 5, "июня": 6,
    "июля": 7, "августа": 8, "сентября": 9, "октября": 10, "ноября": 11, "декабря": 12,
}


def parse_amount(value) -> Optional[float]:
    """«4 514,00» → 4514.0; «78878.468773728» → 78878.47; 1935 → 1935.0."""
    if value is None:
        return None
    if isinstance(value, (int, float)):
        return round(float(value), 2)
    s = str(value).replace(" ", " ").replace(" ", " ").strip()
    m = re.search(NUM_RE, s)
    if not m:
        return None
    t = m.group().replace(" ", "")
    if "," in t and "." in t:
        # останній роздільник — десятковий
        if t.rfind(",") > t.rfind("."):
            t = t.replace(".", "").replace(",", ".")
        else:
            t = t.replace(",", "")
    elif "," in t:
        t = t.replace(",", ".")
    try:
        return round(float(t), 2)
    except ValueError:
        return None


def parse_date(text: str) -> Optional[datetime.date]:
    """Перша дата документа: «від 27 жовтня 2026 р.», «від 20.10.2026», «Дата: 02.07.2026»."""
    m = re.search(r"(?:від|от)\s+(\d{1,2})\s+([А-Яа-яІіЇїЄє']+)\s+(\d{4})", text)
    if m and m.group(2).lower() in MONTHS:
        try:
            return datetime.date(int(m.group(3)), MONTHS[m.group(2).lower()], int(m.group(1)))
        except ValueError:
            pass
    # «від 20.10.2026», «Дата: 02.07.2026», а якщо підпису немає — перша дата в тексті
    for pattern in (r"(?:від|от|Дата:?)\s*\|?\s*(\d{1,2})[.](\d{1,2})[.](\d{4})",
                    r"(?<![\d.])(\d{1,2})[.](\d{1,2})[.](\d{4})(?![\d.])"):
        m = re.search(pattern, text)
        if m:
            try:
                return datetime.date(int(m.group(3)), int(m.group(2)), int(m.group(1)))
            except ValueError:
                pass
    return None
