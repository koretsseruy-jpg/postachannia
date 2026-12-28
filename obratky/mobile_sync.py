"""Версія для логіста на телефоні: обмін через папку на Google Диску.

Один ПК (той, де ввімкнено «Телефон логіста» в Налаштуваннях і стоїть Google Drive для комп'ютера):
  • раз на хвилину пише <папка>\\logist.json — машини за 3 тижні (минулий, цей, наступний), самовивіз;
  • читає <папка>\\marks.json — що логіст відмітив на телефоні (прийнято, ТТН, на кого, час, примітка,
    самовивіз «видано») — і вносить у журнал від імені «<ім’я> (телефон)». Відмітки, що вже внесені,
    повторно не застосовуються (id відмітки запам’ятовується в самій машині).
Телефон відкриває вебзастосунок Google Apps Script (папка mobile/ у репозиторії), який читає і пише ці два файли.
"""
import datetime
import json
import os
from typing import Dict, List

from .journal import now_iso, today
from .trucks import DELIVERY, Trucks, delivery_of, time_label, week_start

OUT, MARKS = "logist.json", "marks.json"


def _rec_view(r: dict) -> dict:
    return {"number": str(r.get("number") or ""), "client": r.get("client") or r.get("deal_title") or "",
            "what": r.get("product_type") or "", "arrived": r.get("arrival_date") or "",
            "deal_key": r.get("deal_key") or ""}


def build(journal_folder: str, records: List[dict], pickups: List[dict], crm_url=None, deals=None) -> dict:
    """deals — {ключ угоди: угода} для угод CRM, прив'язаних до відправок НП / САТ."""
    recs = {r["id"]: r for r in records}
    monday = week_start(datetime.date.today())
    trucks = []
    store = Trucks(journal_folder)
    for k in (-7, 0, 7):
        trucks += store.in_week(monday + datetime.timedelta(days=k))
    out = []
    for t in sorted(trucks, key=lambda t: (t["date"], t.get("time_from") or "99")):
        kind = delivery_of(t)
        orders = [_rec_view(recs[i]) for i in t.get("record_ids", []) if i in recs]
        orders += [{"number": n, "client": "", "what": "", "arrived": "", "deal_key": ""} for n in t.get("unknown") or []]
        for key in t.get("deal_keys") or []:
            d = (deals or {}).get(key) or {}
            orders.append({"number": str((d.get("fields") or {}).get("number") or ""), "client": d.get("client") or d.get("title") or key,
                           "what": d.get("status") or "", "arrived": "", "deal_key": key})
        if crm_url:
            for o in orders:
                o["crm"] = crm_url(o["deal_key"]) if o["deal_key"] else ""
        out.append({"id": t["id"], "date": t["date"], "kind": kind, "kind_name": DELIVERY[kind][0],
                    "color": DELIVERY[kind][1], "supplier": t.get("supplier") or "", "time": time_label(t),
                    "customer": t.get("customer") or "", "address": t.get("address") or "", "ttn": t.get("ttn") or "",
                    "recipient": t.get("recipient") or "", "note": t.get("note") or "",
                    "done": t.get("done_at") or "", "orders": orders})
    pk = [{"id": p["id"], "client": p.get("client") or "", "phone": p.get("phone") or "", "what": p.get("what") or "",
           "place": p.get("place") or "", "pickup_date": p.get("pickup_date") or "", "stage": p.get("stage") or "",
           "who_picks": p.get("who_picks") or ""} for p in pickups if p.get("stage") != "видано"]
    return {"updated_at": now_iso(), "kinds": {k: [v[0], v[1]] for k, v in DELIVERY.items()}, "trucks": out,
            "pickups": pk}


def write(folder: str, data: dict) -> None:
    os.makedirs(folder, exist_ok=True)
    tmp = os.path.join(folder, OUT + ".tmp")
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False)
    from .folder_cache import replace_retry   # Google Диск на мить тримає файл
    replace_retry(tmp, os.path.join(folder, OUT))


def read_marks(folder: str) -> List[dict]:
    try:
        with open(os.path.join(folder, MARKS), encoding="utf-8") as f:
            data = json.load(f)
    except (OSError, ValueError):
        return []
    return data.get("marks", []) if isinstance(data, dict) else []


TRUCK_FIELDS = ("ttn", "recipient", "time_from", "time_to", "note")


def apply_marks(journal_folder: str, marks: List[dict], user: str, pickups_store=None) -> int:
    """Внести відмітки з телефону. → скільки внесено."""
    store, n = Trucks(journal_folder), 0
    by = f"{user or 'логіст'} (телефон)"
    for m in marks:
        mid = m.get("mid")
        if not mid:
            continue
        if m.get("type") == "pickup" and pickups_store is not None:
            p = pickups_store.get(m.get("id") or "")
            if not p or mid in p.get("phone_marks", []) or m.get("stage") != "видано":
                continue
            p.update(stage="видано", issued_at=today(), issued_by=by, issued_to=m.get("issued_to") or "")
            p.setdefault("phone_marks", []).append(mid)
            pickups_store.save(p, by, "видано (з телефону)")
            n += 1
            continue
        t = store.get(m.get("id") or "")
        if not t or mid in t.get("phone_marks", []):
            continue
        what = []
        if m.get("done") and not t.get("done_at"):
            t["done_at"] = today()
            what.append("прийнято")
        for k in TRUCK_FIELDS:
            if k in m and (m[k] or "") != (t.get(k) or ""):
                t[k] = m[k]
                what.append(k)
        t.setdefault("phone_marks", []).append(mid)
        store.save(t, by, "з телефону: " + (", ".join(what) or "без змін"))
        n += 1
    return n
