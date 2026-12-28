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

from .folder_cache import JsonFolder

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
        # кеш папок: файл читається лише коли змінився; між запусками — знімок на цьому ПК
        self.records = JsonFolder.of(self.rec_dir)
        self.states = JsonFolder.of(self.deal_dir)

    # ---------- записи ----------
    @staticmethod
    def _filter_sort(recs: List[dict], include_replaced: bool) -> List[dict]:
        out = [r for r in recs if include_replaced or not r.get("replaced")]
        out.sort(key=lambda r: (r.get("launch_date") or "", r.get("created_at") or ""))
        return out

    def all(self, include_replaced: bool = False) -> List[dict]:
        """Перевірити сервер (у фоні або коли точно треба свіже) і повернути всі записи."""
        return self._filter_sort(self.records.scan(), include_replaced)

    def known(self, include_replaced: bool = False) -> List[dict]:
        """Записи без очікування сервера: з пам'яті / знімка (для відмальовування вкладок)."""
        return self._filter_sort(self.records.items(), include_replaced)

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
        self.records.write(rec["id"] + ".json", rec)
        return rec

    def save_many(self, recs: List[dict], by: str, what: str) -> None:
        for r in recs:
            self.save(r, by, what)

    def for_deal(self, deal_key: str) -> List[dict]:
        return [r for r in self.known() if r.get("deal_key") == deal_key]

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
    @staticmethod
    def _state_name(deal_key: str) -> str:
        return deal_key.replace(":", "_") + ".json"

    def deal_state(self, deal_key: str) -> dict:
        """Стан угоди з сервера (один файл) — перед зміною стану."""
        path = os.path.join(self.deal_dir, self._state_name(deal_key))
        if os.path.isfile(path):
            try:
                with open(path, encoding="utf-8") as f:
                    return json.load(f)
            except (OSError, ValueError):
                pass
        return {"deal_key": deal_key}

    def known_state(self, deal_key: str) -> dict:
        """Стан угоди з пам'яті — для показу."""
        return dict(self.states.get(self._state_name(deal_key)) or {"deal_key": deal_key})

    def all_deal_states(self) -> List[dict]:
        """Стани всіх угод з пам'яті (сервер перевіряється у фоні — scan_states)."""
        return self.states.items()

    def scan_states(self) -> List[dict]:
        return self.states.scan()

    def save_deal_state(self, state: dict, by: str, what: str) -> None:
        state["updated_at"] = now_iso()
        state.setdefault("history", []).append({"at": state["updated_at"], "by": by, "what": what})
        self.states.write(self._state_name(state["deal_key"]), state)

    def save_snapshots(self) -> None:
        self.records.save_snapshot()
        self.states.save_snapshot()

    # ---------- службове ----------
    @staticmethod
    def _write(path: str, data: dict) -> None:
        tmp = f"{path}.{uuid.uuid4().hex[:6]}.tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=1, default=str)
        from .folder_cache import replace_retry   # Google Диск на мить тримає файл
        replace_retry(tmp, path)
