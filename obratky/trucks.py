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

from .journal import now_iso

DAYS = ["Пн", "Вт", "Ср", "Чт", "Пт", "Сб", "Нд"]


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
            unknown: Optional[List[str]] = None) -> dict:
        return {"id": uuid.uuid4().hex[:12], "date": date, "supplier": supplier, "source": source,
                "record_ids": list(dict.fromkeys(record_ids)), "unknown": list(unknown or []), "checklist": {},
                "done_at": None, "created_at": now_iso(), "created_by": by, "history": [], "deleted": False}

    def all(self) -> List[dict]:
        out = []
        for e in os.scandir(self.dir):
            if e.name.endswith(".json"):
                try:
                    with open(e.path, encoding="utf-8") as f:
                        t = json.load(f)
                except (OSError, ValueError):
                    continue
                if not t.get("deleted"):
                    out.append(t)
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
        path = os.path.join(self.dir, t["id"] + ".json")
        tmp = f"{path}.{uuid.uuid4().hex[:6]}.tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(t, f, ensure_ascii=False, indent=1)
        os.replace(tmp, path)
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
