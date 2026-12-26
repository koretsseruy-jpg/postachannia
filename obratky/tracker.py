"""Облік етапів для скла: креслення скла і шаблони скляних перил (знімає монтажний відділ).

Кожен запис — окремий файл <журнал>\\<вид>\\<id>.json (як обратки), тож кілька ПК не заважають одне одному.
Файли (креслення, фото шаблону) копіюються в <папка обраток>\\<рік>\\<Креслення скла | Шаблони перил>\\<угода>\\.
"""
import datetime
import json
import os
import shutil
import uuid
from typing import Dict, List, Optional

from .journal import now_iso, today
from .storage import clean

KINDS: Dict[str, dict] = {
    "drawings": {
        "title": "Креслення скла",
        "stages": ["Потрібно", "Креслиться", "На погодженні в клієнта", "Погоджено", "Передано на завод"],
        "what": "Що креслимо", "who": "Хто креслить", "where": "Де креслять",
        "cols": ("Що креслимо", "Хто креслить", "Де"),
        "where_values": ["Свій кресляр", "Завод"],
        "overdue_days": 3,
    },
    "templates": {
        "title": "Шаблони перил",
        "stages": ["Потрібно зняти", "Знято", "Передано на завод", "Завод отримав"],
        "what": "Що (сходи, перила)", "who": "Хто знімає (монтажник)", "where": "Дата виїзду",
        "cols": ("Що", "Хто знімає", "Виїзд"),
        "where_values": [],
        "overdue_days": 3,
    },
}


def _date(s: Optional[str]) -> Optional[datetime.date]:
    try:
        return datetime.date.fromisoformat((s or "")[:10])
    except ValueError:
        return None


class Tracker:
    def __init__(self, journal_folder: str, kind: str):
        self.kind = kind
        self.cfg = KINDS[kind]
        self.dir = os.path.join(journal_folder, kind)
        os.makedirs(self.dir, exist_ok=True)

    # ---------- записи ----------
    def new(self, by: str, **kw) -> dict:
        first = self.cfg["stages"][0]
        item = {"id": uuid.uuid4().hex[:12], "kind": self.kind, "deal_key": None, "deal_title": "", "client": "",
                "what": "", "who": "", "where": "", "visit_date": None, "stage": first, "stage_dates": {first: today()},
                "files": [], "note": "", "created_at": now_iso(), "created_by": by, "history": [], "deleted": False}
        item.update(kw)
        return item

    def all(self) -> List[dict]:
        out = []
        for name in os.listdir(self.dir):
            if name.endswith(".json"):
                try:
                    with open(os.path.join(self.dir, name), encoding="utf-8") as f:
                        it = json.load(f)
                except (OSError, ValueError):
                    continue
                if not it.get("deleted"):
                    out.append(it)
        out.sort(key=lambda it: it.get("created_at") or "")
        return out

    def for_deal(self, deal_key: str) -> List[dict]:
        return [it for it in self.all() if it.get("deal_key") == deal_key]

    def save(self, item: dict, by: str, what: str) -> dict:
        item["updated_at"] = now_iso()
        item["updated_by"] = by
        item.setdefault("history", []).append({"at": item["updated_at"], "by": by, "what": what})
        path = os.path.join(self.dir, item["id"] + ".json")
        tmp = f"{path}.{uuid.uuid4().hex[:6]}.tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(item, f, ensure_ascii=False, indent=1)
        os.replace(tmp, path)
        return item

    def set_stage(self, item: dict, stage: str, by: str) -> dict:
        if stage != item.get("stage"):
            item["stage"] = stage
            item.setdefault("stage_dates", {})[stage] = today()
            self.save(item, by, f"етап: {stage}")
        return item

    def next_stage(self, item: dict) -> Optional[str]:
        st = self.cfg["stages"]
        i = st.index(item["stage"]) if item.get("stage") in st else -1
        return st[i + 1] if i + 1 < len(st) else None

    # ---------- стан ----------
    def done(self, item: dict) -> bool:
        return item.get("stage") == self.cfg["stages"][-1]

    def days_on_stage(self, item: dict) -> Optional[int]:
        d = _date((item.get("stage_dates") or {}).get(item.get("stage")))
        return (datetime.date.today() - d).days if d else None

    def overdue(self, item: dict) -> bool:
        if self.done(item):
            return False
        if self.kind == "templates" and item.get("stage") == self.cfg["stages"][0] and item.get("visit_date"):
            v = _date(item["visit_date"])
            return bool(v and datetime.date.today() > v)
        days = self.days_on_stage(item)
        return days is not None and days > self.cfg["overdue_days"]

    # ---------- файли ----------
    def store_file(self, files_root: str, item: dict, src: str) -> str:
        folder = os.path.join(files_root, str(datetime.date.today().year), self.cfg["title"],
                              clean(item.get("deal_title") or item.get("client") or "Без угоди"))
        os.makedirs(folder, exist_ok=True)
        stem, ext = os.path.splitext(os.path.basename(src))
        dst, i = os.path.join(folder, clean(stem) + ext), 1
        while os.path.exists(dst):
            i += 1
            dst = os.path.join(folder, f"{clean(stem)} ({i}){ext}")
        shutil.copy2(src, dst)
        return dst
