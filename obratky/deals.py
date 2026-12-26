"""Локальна копія угод KeyCRM для швидкого пошуку.

API KeyCRM не шукає угоди за прізвищем, тому програма раз на запуск (і за кнопкою)
довантажує змінені угоди воронок постачання та замовлення і шукає по копії.
Файл копії: %APPDATA%\\Obratky\\deals.json.
"""
import datetime
import json
import os
import re
from typing import Callable, Dict, List, Optional

from .config import APP_DIR
from .crm import CARD_FIELDS, ORDER_FIELDS, KeyCRM, field_value

CACHE = os.path.join(APP_DIR, "deals.json")
META = os.path.join(APP_DIR, "crm_meta.json")
FMT = "%Y-%m-%d %H:%M:%S"


def _now_utc() -> datetime.datetime:
    return datetime.datetime.utcnow().replace(microsecond=0)


def _digits(s: str) -> str:
    return re.sub(r"\D", "", s or "")


def clean_text(s) -> str:
    """У KeyCRM в іменах трапляються невидимі символи напряму тексту (U+2068/2069) — прибираємо."""
    s = re.sub(r"[​-‏‪-‮⁦-⁩﻿]", "", str(s or ""))
    return re.sub(r"\s+", " ", s).strip()


class DealIndex:
    def __init__(self):
        self.deals: Dict[str, dict] = {}
        self.synced_to: Optional[str] = None
        self.meta = {"pipelines": {}, "statuses": {}, "order_statuses": {}, "users": {}, "loaded": None}
        self._load()

    # ---------- файли ----------
    def _load(self):
        for path, attr in ((CACHE, None), (META, "meta")):
            if os.path.isfile(path):
                try:
                    with open(path, encoding="utf-8") as f:
                        data = json.load(f)
                    if attr:
                        self.meta.update(data)
                    else:
                        self.deals = data.get("deals", {})
                        self.synced_to = data.get("synced_to")
                        for d in self.deals.values():
                            d["title"], d["client"] = clean_text(d.get("title")), clean_text(d.get("client"))
                except (OSError, ValueError):
                    pass

    def _save(self):
        os.makedirs(APP_DIR, exist_ok=True)
        deals = {k: {kk: vv for kk, vv in d.items() if kk != "_hay"} for k, d in list(self.deals.items())}
        for path, data in ((CACHE, {"synced_to": self.synced_to, "deals": deals}), (META, self.meta)):
            tmp = path + ".tmp"
            with open(tmp, "w", encoding="utf-8") as f:
                json.dump(data, f, ensure_ascii=False, default=str)
            os.replace(tmp, path)

    # ---------- синхронізація ----------
    def load_meta(self, crm: KeyCRM, pipeline_ids: List[int]) -> None:
        self.meta["pipelines"] = {str(p["id"]): p.get("title") for p in crm.pipelines()}
        statuses = {}
        for pid in pipeline_ids:
            for s in crm.pipeline_statuses(pid):
                statuses[str(s["id"])] = {"title": s.get("title") or s.get("name"), "pipeline_id": pid,
                                          "final": bool(s.get("is_final"))}
        self.meta["statuses"] = statuses
        self.meta["order_statuses"] = {str(s["id"]): {"title": s.get("title") or s.get("name"),
                                                      "group_id": s.get("group_id")} for s in crm.order_statuses()}
        self.meta["users"] = {str(u["id"]): u.get("full_name") or f"{u.get('first_name', '')} {u.get('last_name', '')}".strip()
                              for u in crm.users()}
        self.meta["loaded"] = _now_utc().strftime(FMT)

    def sync(self, crm: KeyCRM, pipeline_ids: List[int], days: int = 180,
             progress: Callable[[str], None] = lambda s: None) -> int:
        now = _now_utc()
        if not self.meta.get("loaded") or not self.meta.get("statuses") or \
                (now - datetime.datetime.strptime(self.meta["loaded"], FMT)).days >= 1:
            progress("Завантажую воронки, статуси й менеджерів…")
            self.load_meta(crm, pipeline_ids)
        if self.synced_to:
            start = datetime.datetime.strptime(self.synced_to, FMT) - datetime.timedelta(hours=2)
        else:
            start = now - datetime.timedelta(days=days)
        frm, to = start.strftime(FMT), now.strftime(FMT)
        n = 0
        # працюємо з копією й підміняємо в кінці: вікно в цей час шукає по старій копії, а не по словнику,
        # що змінюється з іншого потоку
        self_deals = dict(self.deals)
        for pid in pipeline_ids:
            name = self.meta["pipelines"].get(str(pid), pid)
            for c in crm.cards(pid, frm, to):
                self_deals[f"card:{c['id']}"] = self._from_card(c)
                n += 1
                if n % 50 == 0:
                    progress(f"Оновлено угод: {n} («{name}»)…")
        progress("Завантажую замовлення…")
        for o in crm.orders(frm, to):
            self_deals[f"order:{o['id']}"] = self._from_order(o)
            n += 1
        self.deals = self_deals
        self.synced_to = to
        self._save()
        progress(f"Готово: оновлено {n} угод.")
        return n

    def refresh_one(self, crm: KeyCRM, key: str) -> dict:
        kind, did = key.split(":")
        d = self._from_card(crm.card(int(did))) if kind == "card" else self._from_order(crm.order(int(did)))
        self.deals[key] = d
        self._save()
        return d

    # ---------- перетворення ----------
    def _fields(self, cfs, mapping) -> dict:
        return {k: field_value(cfs, uuid_) for k, uuid_ in mapping.items()}

    def _from_card(self, c: dict) -> dict:
        contact = c.get("contact") or {}
        client = contact.get("client") or {}
        st = self.meta["statuses"].get(str(c.get("status_id")), {})
        return {
            "key": f"card:{c['id']}", "kind": "card", "id": c["id"],
            "title": clean_text(c.get("title")),
            "client": clean_text(client.get("full_name") or contact.get("full_name")),
            "phone": client.get("phone") or contact.get("phone") or "",
            "pipeline_id": c.get("pipeline_id"),
            "pipeline": self.meta["pipelines"].get(str(c.get("pipeline_id")), ""),
            "status_id": c.get("status_id"), "status": st.get("title", ""), "final": st.get("final", False),
            "status_changed_at": c.get("status_changed_at"),
            "manager_id": c.get("manager_id"), "manager": self.meta["users"].get(str(c.get("manager_id")), ""),
            "sum": c.get("products_total") or 0,
            "created_at": c.get("created_at"), "updated_at": c.get("updated_at"),
            "fields": self._fields(c.get("custom_fields"), CARD_FIELDS),
            "products": [{"name": p.get("name"), "price": p.get("price"), "quantity": p.get("quantity")}
                         for p in c.get("products") or []],
            "finished": bool(c.get("is_finished")),
        }

    def _from_order(self, o: dict) -> dict:
        buyer = o.get("buyer") or {}
        st = self.meta["order_statuses"].get(str(o.get("status_id")), {})
        return {
            "key": f"order:{o['id']}", "kind": "order", "id": o["id"],
            "title": f"Замовлення №{o['id']}",
            "client": clean_text(buyer.get("full_name")),
            "phone": buyer.get("phone") or "",
            "pipeline_id": None, "pipeline": "Замовлення",
            "status_id": o.get("status_id"), "status": st.get("title", ""),
            "final": st.get("group_id") in (5, 6) if st else False,
            "status_changed_at": o.get("status_changed_at"),
            "manager_id": o.get("manager_id"), "manager": self.meta["users"].get(str(o.get("manager_id")), ""),
            "sum": o.get("grand_total") or 0,
            "created_at": o.get("created_at"), "updated_at": o.get("updated_at"),
            "fields": self._fields(o.get("custom_fields"), ORDER_FIELDS),
            "products": [{"name": (p.get("name") or (p.get("offer") or {}).get("name")), "price": p.get("price_sold") or p.get("price"),
                          "quantity": p.get("quantity")} for p in o.get("products") or []],
            "finished": False,
        }

    # ---------- пошук ----------
    def search(self, query: str, limit: int = 200) -> List[dict]:
        q = (query or "").strip().lower()
        if not q:
            return self.waiting_launch()
        digits = _digits(q)
        words = q.split()
        out = []
        for d in list(self.deals.values()):
            hay = d.get("_hay")
            if hay is None:   # рядок для пошуку рахуємо один раз на угоду, а не на кожну літеру
                hay = d["_hay"] = " ".join(str(x) for x in (d["title"], d["client"], d["pipeline"], d["status"],
                                                            d["manager"], (d["fields"] or {}).get("number") or "")).lower()
            if digits and len(digits) >= 3 and (digits == str(d["id"]) or digits in _digits(d["phone"])
                                                or digits in _digits(str((d["fields"] or {}).get("number") or ""))):
                out.append(d)
            elif all(w in hay for w in words):
                out.append(d)
        out.sort(key=lambda d: d.get("updated_at") or "", reverse=True)
        return out[:limit]

    def waiting_launch(self) -> List[dict]:
        out = [d for d in self.deals.values() if "запуск" in (d.get("status") or "").lower() and not d.get("final")]
        out.sort(key=lambda d: d.get("status_changed_at") or "")
        return out

    def by_number(self, number: str) -> List[dict]:
        n = number.strip()
        return [d for d in self.deals.values()
                if n and n in [p.strip() for p in str((d["fields"] or {}).get("number") or "").split(",")]]

    def status_id(self, deal: dict, title: str) -> Optional[int]:
        title = title.lower()
        if deal["kind"] == "card":
            for sid, s in self.meta["statuses"].items():
                if s["pipeline_id"] == deal["pipeline_id"] and (s["title"] or "").strip().lower() == title:
                    return int(sid)
        else:
            for sid, s in self.meta["order_statuses"].items():
                if (s["title"] or "").strip().lower() == title:
                    return int(sid)
        return None

    def get(self, key: str) -> Optional[dict]:
        return self.deals.get(key)

    def known_makers(self) -> set:
        """Значення списку «Виробник», які точно є в CRM (бачили в угодах).
        API не віддає варіанти списку, а невідоме значення KeyCRM мовчки відкидає."""
        out = set()
        for d in self.deals.values():
            out.update((d.get("fields") or {}).get("maker") or [])
        return out
