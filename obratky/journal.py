"""Спільний журнал постачання на сервері (замість Excel).

Кожна обратка — окремий файл records\\<id>.json, тож чотири ПК можуть зберігати
одночасно без конфліктів. Стан угоди («запущено все», «передано в бухгалтерію») —
deals\\<ключ угоди>.json. Кожна зміна дописується в історію запису.
"""
import datetime
import json
import os
import uuid
from typing import Dict, List, Optional

STATUSES = ["в роботі", "очікує оплату", "уточнення", "обратка на погодженні", "перезаміри", "креслення",
            "дороблюють ремонт", "на приході", "недовіз", "прийнято"]
RED_STATUSES = {"уточнення", "обратка на погодженні", "перезаміри", "креслення", "дороблюють ремонт"}


def now_iso() -> str:
    return datetime.datetime.now().replace(microsecond=0).isoformat(sep=" ")


def today() -> str:
    return datetime.date.today().isoformat()


def new_record(**kw) -> dict:
    rec = {
        "id": uuid.uuid4().hex[:12], "source": "програма",
        "deal_key": None, "deal_kind": None, "deal_id": None, "deal_title": "", "client": "", "manager": "",
        "pipeline": "", "deal_sum": None, "accepted_date": None,
        "created_at": now_iso(), "launched_by": "",
        # kind: obratka — рахунок/розрахунок заводу; no_doc — без обратки, лише ціна; stock — взято зі складу
        "kind": "obratka", "price_source": "", "qty": "",
        # order_type: "" — звичайний запуск; «перезамовлення» (чиясь помилка) / «дозамовлення»; fault — за чий рахунок
        "order_type": "", "fault": "",
        "supplier": "", "product_type": "", "number": "", "number_full": "", "doc_type": "", "doc_date": None,
        "sum_uah": None, "currency": None, "sum_foreign": None, "rate": None,
        "launch_date": today(), "ready_date": None, "arrival_date": None,
        "status": "в роботі", "note": "", "important": False, "delivery": "",
        "files": [], "replaced": False,
        "crm": {"ok": None, "errors": [], "file_ids": []},
        "history": [], "updated_at": None, "updated_by": "",
    }
    rec.update(kw)
    return rec


PRICE_SOURCES = ["ціна від постачальника (рахунку немає)", "ціна з сайту — орієнтовно", "за чеком"]
ORDER_TYPES = ["запуск", "перезамовлення", "дозамовлення"]
PAINTERS = ["Фарбування Радіон", "Фарбування ЛСТМ", "Фарбування Бондарчук"]
# етапи фарбування (останній — забрали: позиція готова, як «прийшло»)
PAINT_STAGES = ["треба завезти на фарбування", "завезено на фарбування", "забрати з фарбування", "забрали"]
FAULTS = ["менеджер запуску", "менеджер угоди", "монтажники", "замірник", "завод", "клієнт", "фірма"]


def order_label(rec: dict) -> str:
    """«↻ перезамовлення · монтажники» / «+ дозамовлення» / "" для звичайного запуску."""
    t = rec.get("order_type") or ""
    if not t or t == "запуск":
        return ""
    mark = "↻ " if t == "перезамовлення" else "+ "
    return mark + t + (f" · {rec['fault']}" if rec.get("fault") else "")


def doc_label(rec: dict) -> str:
    """Що показувати в колонці «№»: номер обратки або звідки позиція."""
    kind = rec.get("kind") or "obratka"
    if kind == "stock":
        return "зі складу"
    if kind == "paint":
        return "фарбування"
    if kind == "no_doc":
        return "без обратки"
    return str(rec.get("number") or "")


def what_label(rec: dict) -> str:
    """«Тип товару» + кількість (для складу й позицій без обратки)."""
    parts = [p for p in (rec.get("product_type"), rec.get("qty")) if p]
    return " · ".join(parts)


def record_color(rec: dict) -> str:
    """червоний — обратки ще немає / не запущено; зелений — у роботі, не приїхало; чорний — приїхало."""
    if rec.get("kind") == "stock":
        return "black"
    if rec.get("kind") == "paint":
        return "black" if rec.get("arrival_date") else "green"
    if (rec.get("status") or "").lower() in RED_STATUSES or not (rec.get("number") or rec.get("sum_uah")):
        return "red"
    if not rec.get("arrival_date"):
        return "green"
    return "black"


class Journal:
    def __init__(self, folder: str):
        self.folder = folder
        self.rec_dir = os.path.join(folder, "records")
        self.deal_dir = os.path.join(folder, "deals")
        os.makedirs(self.rec_dir, exist_ok=True)
        os.makedirs(self.deal_dir, exist_ok=True)
        self._cache: Dict[str, tuple] = {}   # шлях → (mtime, size, record)

    # ---------- записи ----------
    def all(self, include_replaced: bool = False) -> List[dict]:
        out, seen = [], set()
        # scandir віддає дату й розмір файлу разом зі списком папки (на Windows — без окремого запиту
        # на кожен файл), тож 2500 записів читаються за кілька мілісекунд, а з сервера — без сотень звернень
        for entry in os.scandir(self.rec_dir):
            if not entry.name.endswith(".json"):
                continue
            path = entry.path
            seen.add(path)
            try:
                st = entry.stat()
                cached = self._cache.get(path)
                if cached and cached[0] == st.st_mtime and cached[1] == st.st_size:
                    rec = cached[2]
                else:
                    with open(path, encoding="utf-8") as f:
                        rec = json.load(f)
                    self._cache[path] = (st.st_mtime, st.st_size, rec)
            except (OSError, ValueError):
                continue
            if include_replaced or not rec.get("replaced"):
                out.append(rec)
        for p in list(self._cache):
            if p not in seen:
                del self._cache[p]
        out.sort(key=lambda r: (r.get("launch_date") or "", r.get("created_at") or ""))
        return out

    def get(self, rec_id: str) -> Optional[dict]:
        path = os.path.join(self.rec_dir, rec_id + ".json")
        if not os.path.isfile(path):
            return None
        with open(path, encoding="utf-8") as f:
            return json.load(f)

    def save(self, rec: dict, by: str, what: str) -> dict:
        rec["updated_at"] = now_iso()
        rec["updated_by"] = by
        rec.setdefault("history", []).append({"at": rec["updated_at"], "by": by, "what": what})
        self._write(os.path.join(self.rec_dir, rec["id"] + ".json"), rec)
        return rec

    def save_many(self, recs: List[dict], by: str, what: str) -> None:
        for r in recs:
            self.save(r, by, what)

    def for_deal(self, deal_key: str) -> List[dict]:
        return [r for r in self.all() if r.get("deal_key") == deal_key]

    def duplicates(self, supplier: str, number: str, sha256: str = "", exclude_id: str = "") -> List[dict]:
        out = []
        for r in self.all():
            if r["id"] == exclude_id:
                continue
            same_doc = supplier and number and r.get("supplier") == supplier and str(r.get("number")) == str(number)
            same_file = sha256 and any(f.get("sha256") == sha256 for f in r.get("files", []))
            if same_doc or same_file:
                out.append(r)
        return out

    # ---------- стан угоди ----------
    def deal_state(self, deal_key: str) -> dict:
        path = os.path.join(self.deal_dir, deal_key.replace(":", "_") + ".json")
        if os.path.isfile(path):
            try:
                with open(path, encoding="utf-8") as f:
                    return json.load(f)
            except (OSError, ValueError):
                pass
        return {"deal_key": deal_key}

    def all_deal_states(self) -> List[dict]:
        out = []
        for name in os.listdir(self.deal_dir):
            if name.endswith(".json"):
                try:
                    with open(os.path.join(self.deal_dir, name), encoding="utf-8") as f:
                        out.append(json.load(f))
                except (OSError, ValueError):
                    pass
        return out

    def save_deal_state(self, state: dict, by: str, what: str) -> None:
        state["updated_at"] = now_iso()
        state.setdefault("history", []).append({"at": state["updated_at"], "by": by, "what": what})
        self._write(os.path.join(self.deal_dir, state["deal_key"].replace(":", "_") + ".json"), state)

    # ---------- службове ----------
    @staticmethod
    def _write(path: str, data: dict) -> None:
        tmp = f"{path}.{uuid.uuid4().hex[:6]}.tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=1, default=str)
        os.replace(tmp, path)
