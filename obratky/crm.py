"""Клієнт KeyCRM (OpenAPI v1). Лише стандартна бібліотека Python.

Перевірено на тестовій картці 46492 (17.11.2026):
  POST /storage/upload (multipart; назва файлу — сирим UTF-8) → id файлу
  POST /pipelines/cards/{id}/attachment/{file_id}
  GET  /storage/attachment/pipelines/{id} — файли картки
  PUT  /pipelines/cards/{id} {custom_fields:[{uuid,value}]} / {status_id} → 202, застосовується за кілька секунд
"""
import json
import mimetypes
import os
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid
from typing import Dict, Iterator, List, Optional

API = "https://openapi.keycrm.app/v1"

# Поля карток (lead) і замовлень (order) у KeyCRM Aneta.
CARD_FIELDS = {
    "maker": "LD_1003",        # Виробник (список, кілька значень)
    "number": "LD_1011",       # Номер замовлення (текст, через кому)
    "launch_date": "LD_1006",  # Дата запуску
    "ready_date": "LD_1007",   # Дата орієнтовної готовності
    "ready_glass": "LD_1050",
    "ready_fittings": "LD_1049",
    "arrival_date": "LD_1008", # Дата приходу
    "mount_date": "LD_1010",   # Дата монтажу
    "product_type": "LD_1004",
}
ORDER_FIELDS = {
    "maker": "OR_1056",
    "number": "OR_1068",
    "launch_date": "OR_1062",
    "ready_glass": "OR_1064",
    "ready_fittings": "OR_1063",
    "arrival_date": "OR_1065",
    "mount_date": "OR_1066",
    "product_type": "OR_1057",
}


class CrmError(Exception):
    pass


class KeyCRM:
    def __init__(self, api_key: str, min_gap: float = 1.2):
        if not api_key:
            raise CrmError("Не вказано ключ KeyCRM (Налаштування → Ключ KeyCRM).")
        self._key = api_key
        self._gap = min_gap
        self._last = 0.0
        self._lock = threading.Lock()

    # ---------- транспорт ----------
    def _wait(self):
        with self._lock:
            delta = time.time() - self._last
            if delta < self._gap:
                time.sleep(self._gap - delta)
            self._last = time.time()

    def request(self, method: str, path: str, params: Optional[dict] = None, body=None,
                raw: Optional[bytes] = None, content_type: Optional[str] = None):
        url = API + path
        if params:
            url += ("&" if "?" in url else "?") + urllib.parse.urlencode(params, doseq=True)
        data, headers = None, {"Authorization": f"Bearer {self._key}", "Accept": "application/json"}
        if body is not None:
            data = json.dumps(body, ensure_ascii=False).encode("utf-8")
            headers["Content-Type"] = "application/json; charset=utf-8"
        elif raw is not None:
            data = raw
            headers["Content-Type"] = content_type
        for attempt in range(4):
            self._wait()
            req = urllib.request.Request(url, data=data, method=method, headers=headers)
            try:
                with urllib.request.urlopen(req, timeout=60) as resp:
                    text = resp.read().decode("utf-8")
                    return json.loads(text) if text.strip() else {}
            except urllib.error.HTTPError as e:
                text = e.read().decode("utf-8", "ignore")
                if e.code == 429 or e.code >= 500:
                    time.sleep(20 * (attempt + 1))
                    continue
                if e.code == 401:
                    raise CrmError("KeyCRM не прийняв ключ (401). Перевірте ключ у налаштуваннях.")
                try:
                    msg = json.loads(text).get("message", text)
                except ValueError:
                    msg = text
                raise CrmError(f"KeyCRM {e.code} на {path}: {msg[:300]}")
            except urllib.error.URLError as e:
                if attempt == 3:
                    raise CrmError(f"Немає зв’язку з KeyCRM: {e.reason}")
                time.sleep(5)
        raise CrmError(f"KeyCRM не відповідає на {path}")

    def pages(self, path: str, params: Optional[dict] = None, limit: int = 50) -> Iterator[dict]:
        page = 1
        while True:
            p = dict(params or {})
            p.update({"limit": limit, "page": page})
            r = self.request("GET", path, p)
            if isinstance(r, list):
                yield from r
                return
            for item in r.get("data", []):
                yield item
            if not r.get("next_page_url"):
                return
            page += 1

    # ---------- довідники ----------
    def pipelines(self) -> List[dict]:
        return list(self.pages("/pipelines"))

    def pipeline_statuses(self, pipeline_id: int) -> List[dict]:
        return list(self.pages(f"/pipelines/{pipeline_id}/statuses"))

    def order_statuses(self) -> List[dict]:
        return list(self.pages("/order/status"))

    def users(self) -> List[dict]:
        return list(self.pages("/users"))

    # ---------- угоди ----------
    def cards(self, pipeline_id: int, updated_from: str, updated_to: str) -> Iterator[dict]:
        return self.pages("/pipelines/cards", {
            "include": "contact.client,custom_fields,products",
            "filter[pipeline_id]": pipeline_id,
            "filter[updated_between]": f"{updated_from},{updated_to}",
        })

    def orders(self, updated_from: str, updated_to: str) -> Iterator[dict]:
        return self.pages("/order", {
            "include": "buyer,custom_fields,products",
            "filter[updated_between]": f"{updated_from},{updated_to}",
        })

    def card(self, card_id: int) -> dict:
        return self.request("GET", f"/pipelines/cards/{card_id}",
                            {"include": "contact.client,custom_fields,products,status"})

    def order(self, order_id: int) -> dict:
        return self.request("GET", f"/order/{order_id}", {"include": "buyer,custom_fields,products,attachments"})

    def card_files(self, card_id: int) -> List[dict]:
        r = self.request("GET", f"/storage/attachment/pipelines/{card_id}")
        return r.get("data", r) if isinstance(r, dict) else r

    # ---------- запис ----------
    def upload(self, path: str, name: Optional[str] = None) -> dict:
        """Завантажує файл у сховище KeyCRM. Назву передаємо сирим UTF-8 — інакше KeyCRM її псує."""
        name = (name or os.path.basename(path)).replace('"', "'")
        mime = mimetypes.guess_type(name)[0] or "application/octet-stream"
        boundary = "----obratky" + uuid.uuid4().hex
        with open(path, "rb") as f:
            payload = f.read()
        body = (f"--{boundary}\r\nContent-Disposition: form-data; name=\"file\"; filename=\"{name}\"\r\n"
                f"Content-Type: {mime}\r\n\r\n").encode("utf-8") + payload + f"\r\n--{boundary}--\r\n".encode("utf-8")
        r = self.request("POST", "/storage/upload", raw=body, content_type=f"multipart/form-data; boundary={boundary}")
        if not r.get("id"):
            raise CrmError("KeyCRM не повернув id файлу після завантаження.")
        return r

    def attach(self, kind: str, deal_id: int, file_id: int) -> dict:
        path = f"/pipelines/cards/{deal_id}/attachment/{file_id}" if kind == "card" else f"/order/{deal_id}/attachment/{file_id}"
        return self.request("POST", path)

    def set_fields(self, kind: str, deal_id: int, values: Dict[str, object]) -> None:
        if not values:
            return
        body = {"custom_fields": [{"uuid": k, "value": v} for k, v in values.items()]}
        path = f"/pipelines/cards/{deal_id}" if kind == "card" else f"/order/{deal_id}"
        self.request("PUT", path, body=body)

    def set_status(self, kind: str, deal_id: int, status_id: int) -> None:
        path = f"/pipelines/cards/{deal_id}" if kind == "card" else f"/order/{deal_id}"
        self.request("PUT", path, body={"status_id": status_id})

    # Куди писати приходи (перевірено 23.11.2026 на тестових угоді 46492 і замовленні 1923):
    #  • угода (картка): «Замітка» — читається як manager_comment, а ЗАПИСУЄТЬСЯ ключем "note"
    #    (PUT з "manager_comment" KeyCRM приймає, але не застосовує);
    #  • замовлення: «Коментар клієнта» — buyer_comment (= client_comment).
    # KeyCRM не дає очистити поле до порожнього, тому лише дописуємо.
    def add_comment(self, kind: str, deal_id: int, line: str) -> None:
        """Дописує рядок у кінець (наявний текст не чіпаємо; той самий рядок двічі не пишемо)."""
        if kind == "order":
            cur = self.order(deal_id).get("buyer_comment") or ""
            if line not in cur:
                self.request("PUT", f"/order/{deal_id}", body={"buyer_comment": (cur.rstrip() + "\n" + line).strip()})
            return
        cur = self.card(deal_id).get("manager_comment") or ""
        if line not in cur:
            self.request("PUT", f"/pipelines/cards/{deal_id}", body={"note": (cur.rstrip() + "\n" + line).strip()})


def field_value(custom_fields: List[dict], uuid_: str):
    for f in custom_fields or []:
        if f.get("uuid") == uuid_:
            return f.get("value")
    return None


def merge_list(current, new: str) -> List[str]:
    """«Виробник»: дописати завод, не дублюючи."""
    items = list(current) if isinstance(current, list) else ([current] if current else [])
    if new and new not in items:
        items.append(new)
    return items


def merge_numbers(current: Optional[str], new: str) -> str:
    """«Номер замовлення»: дописати № через кому, не дублюючи."""
    parts = [p.strip() for p in (current or "").split(",") if p.strip()]
    if new and new not in parts:
        parts.append(new)
    return ", ".join(parts)
