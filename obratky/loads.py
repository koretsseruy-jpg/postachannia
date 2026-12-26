"""Підвантажувальні листи заводів: «що до нас їде» → чиє це замовлення.

Завод надсилає PDF, Excel, фото, скріншот або просто список номерів. Програма читає текст (фото — Tesseract),
шукає в ньому № кожної запущеної обратки (обраного заводу або всіх) як окреме число — не частину суми чи коду —
і повертає розшифровку: № → замовник / угода, що це, розміри скла з файлу обратки, готовність.
Номери з листа, яких немає в журналі, показуються окремо — їх варто перепитати.
"""
import json
import os
import re
from collections import Counter
from typing import Dict, List, Optional

from .config import APP_DIR
from .reader import read_document
from .recognize import normalize_number

# 2110×670, 2110 x 670, 2110*670, 2110х670 (кирилична х)
SIZE_RX = re.compile(r"(?<![\d.,])(\d{3,4})\s*[xхХX×*]\s*(\d{3,4})(?![\d])")
# кандидат у № замовлення: 5–8 цифр, не частина суми («4785,00», «-64 243») чи довшого коду
TOKEN_RX = re.compile(r"(?<![\d.,\-])\d{5,8}(?![\d]|[.,]\d|\s\d{3}(?!\d))")
# у документах і фото «невідомими» вважаємо лише номери після «№» або на початку рядка (так пишуть заводи) —
# інакше в список потрапляють суми й коди товарів
STRICT_RX = re.compile(r"(?:^|№|\bN[oо°]?\.?)\s*[:#]?\s*(\d{5,8})(?![\d]|[.,]\d)", re.M)
# номер із заводською позначкою: TR24-165886, 01-165886, 45-165886, НФ-165886 → група 2 — основний номер
PREFIXED_RX = re.compile(r"(?<![\w-])([A-Za-zА-Яа-яІіЇїЄє]{0,4}\d{0,4})-0*(\d{5,8})(?![\d]|[.,]\d)")
SIZES_CACHE = os.path.join(APP_DIR, "sizes_cache.json")


def core_number(raw) -> str:
    """Основний номер замовлення без заводської позначки й нулів спереду:
    «TR24-165886», «01-165886», «45-165886», «№ 0165886» → «165886». Короткі хвости («1470-330») не чіпаємо."""
    s = str(raw or "").strip().lstrip("№#").strip().strip(".,;|/")
    m = re.fullmatch(r"[A-Za-zА-Яа-яІіЇїЄє]{0,4}\d{0,4}-0*(\d{4,})", s)
    if m:
        return m.group(1)
    m = re.fullmatch(r"[A-Za-zА-Яа-яІіЇїЄє]+0*(\d+)", s)
    if m:
        return m.group(1)
    m = re.fullmatch(r"0*(\d+)[A-Za-zА-Яа-яІіЇїЄє]*", s)
    if m:
        return m.group(1)
    return s


def crm_numbers(deal: dict) -> List[str]:
    """Номери замовлень заводу з поля угоди KeyCRM (через кому, з позначками на кшталт TR24-)."""
    raw = str((deal.get("fields") or {}).get("number") or "")
    return [p.strip() for p in re.split(r"[,;/\n]+|\s{2,}", raw) if p.strip()]


def find_in_crm(numbers: List[str], deals: List[dict]) -> Dict[str, List[dict]]:
    """Номери, яких немає в журналі, → угоди KeyCRM, у полі «№ замовлення» яких є такий самий основний номер
    (позначки заводу TR24-, 01-, 45- не враховуються). {номер з листа: [угоди]}"""
    want = {}
    for n in numbers:
        c = core_number(n)
        if len(c) >= 4:
            want.setdefault(c, []).append(n)
    out: Dict[str, List[dict]] = {}
    if not want:
        return out
    for d in deals:
        for num in crm_numbers(d):
            c = core_number(num)
            for n in want.get(c, []):
                lst = out.setdefault(n, [])
                if d not in lst:
                    lst.append(d)
    return out


def read_text(path: str) -> dict:
    """Текст листа заводу: {"text", "ocr", "errors"}."""
    doc = read_document(path, use_ocr=True)
    return {"text": doc.text or "", "ocr": doc.ocr_used, "errors": list(doc.errors)}


def _forms(rec: dict) -> List[str]:
    out = []
    for raw in (str(rec.get("number") or ""), str(rec.get("number_full") or "")):
        for part in re.split(r"[,;/ ]+", raw):
            part = part.strip().lstrip("№").strip()
            if not part:
                continue
            for f in (part, normalize_number(part), core_number(part)):
                if f and f not in out:
                    out.append(f)
    return out


def _found(form: str, text: str) -> bool:
    if len(re.sub(r"\D", "", form)) < 3:
        return False
    rx = re.compile(r"(?<![\d.,])0*" + re.escape(form) + r"(?![\d]|[.,]\d)", re.I)
    return bool(rx.search(text))


def match(text: str, records: List[dict], supplier: Optional[str] = None, typed: bool = False) -> dict:
    """→ {"rows": [{"record", "number", "other_supplier"}], "unknown": [номери з листа, яких немає в журналі]}.
    Шукаємо серед запущених обраток (не стік-позицій); якщо обрано завод — спершу серед його, потім серед інших
    (такі позначаються, бо, можливо, обрано не той завод)."""
    # OCR інколи розриває номер пробілом («390 548») — додаємо варіант тексту без пробілів між цифрами
    joined = re.sub(r"(?<=\d) (?=\d{3}\b)", "", text)
    hay = text + "\n" + joined
    cands = [r for r in records if (r.get("kind") or "obratka") == "obratka" and (r.get("number") or r.get("number_full"))]
    rows, seen = [], set()
    own = [r for r in cands if not supplier or r.get("supplier") == supplier]
    other = [r for r in cands if supplier and r.get("supplier") != supplier]
    for group, flag in ((own, False), (other, True)):
        for r in group:
            if r["id"] in seen:
                continue
            for f in _forms(r):
                if len(f) < 4 and (flag or not supplier):
                    continue   # короткі номери шукаємо лише серед обраток обраного заводу
                if _found(f, hay):
                    rows.append({"record": r, "number": f, "other_supplier": flag})
                    seen.add(r["id"])
                    break
    matched = {re.sub(r"\D", "", x["number"]).lstrip("0") for x in rows}
    unknown = []
    # лише з оригінального тексту — склеєні пробіли дають «номери» із сум
    toks = TOKEN_RX.findall(text) if typed else STRICT_RX.findall(text)
    # номери з позначкою заводу (TR24-165886) — окремо: TOKEN_RX їх не бере через дефіс
    toks += [f"{a}-{b}" if a else b for a, b in PREFIXED_RX.findall(text)]
    for tok in toks:
        t = core_number(tok).lstrip("0")
        if t not in matched and not any(t in m or m in t for m in matched if len(m) >= 5) and tok not in unknown \
                and not any(core_number(u) == t for u in unknown):
            unknown.append(tok)
    rows.sort(key=lambda x: (x["other_supplier"], x["record"].get("supplier") or "", str(x["number"])))
    return {"rows": rows, "unknown": unknown[:60]}


# ---------- розміри скла з файлу обратки ----------
def _load_cache() -> Dict[str, list]:
    try:
        with open(SIZES_CACHE, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return {}


def _save_cache(cache: Dict[str, list]) -> None:
    try:
        os.makedirs(APP_DIR, exist_ok=True)
        tmp = SIZES_CACHE + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(cache, f, ensure_ascii=False)
        os.replace(tmp, SIZES_CACHE)
    except OSError:
        pass


def sizes_from_text(text: str) -> List[str]:
    c = Counter(f"{a}×{b}" for a, b in SIZE_RX.findall(text or "") if 200 <= int(a) <= 3500 and 200 <= int(b) <= 3500)
    return [f"{s} ({n} шт)" if n > 1 else s for s, n in c.most_common(20)]


def sizes_for(records: List[dict], progress=lambda m: None) -> Dict[str, List[str]]:
    """Розміри (ширина×висота) з файлів обраток — для скла: {id запису: ["2110×670 (2 шт)", …]}.
    Результат кешується за хешем файлу, тож повторне відкриття того самого листа миттєве."""
    cache, out, dirty = _load_cache(), {}, False
    for i, r in enumerate(records):
        sizes = []
        for f in r.get("files") or []:
            key = f.get("sha256") or f.get("server_path")
            if key in cache:
                sizes += cache[key]
                continue
            path = f.get("server_path")
            if not path or not os.path.isfile(path):
                continue
            progress(f"Читаю обратку {r.get('number')} ({i + 1}/{len(records)})…")
            try:
                found = sizes_from_text(read_document(path, use_ocr=True).text)
            except Exception:
                found = []
            cache[key] = found
            dirty = True
            sizes += found
        if sizes:
            out[r["id"]] = sizes
    if dirty:
        _save_cache(cache)
    return out
