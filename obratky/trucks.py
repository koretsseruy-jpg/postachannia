"""Машини: оброблений відвантажувальний лист заводу + коли буде машина → підтверджений прихід на тиждень.

Машина — окремий файл <журнал>\\trucks\\<id>.json:
    {id, date (коли буде машина), supplier, source (з якого листа), record_ids, unknown (номери, яких немає
     в журналі), checklist {record_id: [{"text", "ok"}]}, done_at, history}
Чекліст комплектації: Марія відмічає, які конструкції приїхали; повністю — «прийшло», частково — «недовіз».
"""
import datetime
import json
import os
import uuid
from typing import Dict, List, Optional

from .folder_cache import JsonFolder
from .journal import now_iso

DAYS = ["Пн", "Вт", "Ср", "Чт", "Пт", "Сб", "Нд"]
DAYS_FULL = ["Понеділок", "Вівторок", "Середа", "Четвер", "П'ятниця", "Субота", "Неділя"]

# тип доставки: назва, колір смужки/крапки, тло картки
DELIVERY = {
    "warehouse": ("На склад", "#2e9d57", "#e3f4e8"),
    "address": ("Адресна доставка", "#2f6fd6", "#e4edfc"),
    "to_warehouse": ("Доставка на склад", "#e8822a", "#fdeedf"),
    "np": ("Нова пошта", "#d7262e", "#fbe5e6"),
    "sat": ("САТ", "#6f4fc9", "#eee8fb"),
}
CARRIERS = ("np", "sat")   # перевізники з ТТН


def delivery_of(t: dict) -> str:
    d = t.get("delivery") or "warehouse"
    return d if d in DELIVERY else "warehouse"


def time_label(t: dict) -> str:
    a, b = (t.get("time_from") or "").strip(), (t.get("time_to") or "").strip()
    return f"{a} – {b}" if a and b else (a or b)


def week_start(d: datetime.date) -> datetime.date:
    return d - datetime.timedelta(days=d.weekday())


def day_label(iso: str) -> str:
    d = datetime.date.fromisoformat(iso[:10])
    return f"{DAYS[d.weekday()]} {d:%d.%m}"


class Trucks:
    def __init__(self, journal_folder: str):
        self.dir = os.path.join(journal_folder, "trucks")
        os.makedirs(self.dir, exist_ok=True)

    def new(self, by: str, date: str, supplier: str, record_ids: List[str], source: str = "",
            unknown: Optional[List[str]] = None, **kw) -> dict:
        t = {"id": uuid.uuid4().hex[:12], "date": date, "supplier": supplier, "source": source,
             "record_ids": list(dict.fromkeys(record_ids)), "unknown": list(unknown or []), "checklist": {},
             "done_at": None, "created_at": now_iso(), "created_by": by, "history": [], "deleted": False,
             # тип доставки й подробиці: час, адреса й замовник (адресна), ТТН і на кого (Нова пошта / САТ)
             "delivery": "warehouse", "time_from": "", "time_to": "", "address": "", "customer": "",
             "ttn": "", "recipient": "", "note": ""}
        t.update(kw)
        return t

    def all(self, fresh: bool = False) -> List[dict]:
        """Машини з кешу; fresh=True — перевірити сервер (у фоні)."""
        jf = JsonFolder.of(self.dir)
        out = [t for t in (jf.scan() if fresh else jf.items()) if not t.get("deleted")]
        out.sort(key=lambda t: (t.get("date") or "", t.get("supplier") or ""))
        return out

    def get(self, truck_id: str) -> Optional[dict]:
        p = os.path.join(self.dir, truck_id + ".json")
        if not os.path.isfile(p):
            return None
        with open(p, encoding="utf-8") as f:
            return json.load(f)

    def save(self, t: dict, by: str, what: str) -> dict:
        t["updated_at"] = now_iso()
        t["updated_by"] = by
        t.setdefault("history", []).append({"at": t["updated_at"], "by": by, "what": what})
        JsonFolder.of(self.dir).write(t["id"] + ".json", t)
        return t

    def in_week(self, monday: datetime.date) -> List[dict]:
        a, b = monday.isoformat(), (monday + datetime.timedelta(days=6)).isoformat()
        return [t for t in self.all() if a <= (t.get("date") or "") <= b]

    def for_record(self, rec_id: str) -> List[dict]:
        return [t for t in self.all() if rec_id in t.get("record_ids", [])]


def default_positions(rec: dict, sizes: List[str]) -> List[Dict]:
    """Позиції чекліста: для скла — розміри з обратки, інакше — замовлення повністю."""
    if sizes:
        return [{"text": s, "ok": False} for s in sizes]
    what = rec.get("product_type") or "замовлення"
    return [{"text": f"{what} — повністю", "ok": False}]
