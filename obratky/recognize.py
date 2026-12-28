"""Розпізнавання обратки: постачальник, тип документа, №, сума, валюта, курс, дата.

Спершу правила конкретного постачальника з довідника, потім загальні правила.
Кожне поле має пояснення «звідки взято», щоб працівник бачив, що перевіряти.
Нічого не записує — лише пропонує значення для форми перевірки.
"""
import datetime
import json
import os
import re
from dataclasses import dataclass, field, asdict
from typing import List, Optional

from .amounts import parse_amount, parse_date
from .reader import Document, read_document

NUM = r"\d[\d   ]*(?:[.,]\d+)?"
FLAGS = re.IGNORECASE

SUPPLIERS_PATH = os.path.join(os.path.dirname(__file__), "data", "suppliers.json")

# Тип документа — за першим збігом.
DOC_TYPES = [
    ("Рахунок на оплату", r"Рахунок на оплату|Сч[её]т на оплату|Рахунок-фактура"),
    ("Видаткова накладна", r"Видаткова накладна|Расходная накладная"),
    ("Рахунок на підтвердження", r"Рахунок на підтвердження"),
    ("Специфікація", r"Специфікація\s*№"),
    ("Замовлення покупця", r"Замовлення покупця|Заказ покупателя"),
    ("Комерційна пропозиція", r"Комерційна пропозиція|КОММЕРЧЕСКОЕ ПРЕДЛОЖЕНИЕ"),
    ("Розрахунок WinCalc", r"WinCalc"),
    ("Замовлення", r"Замовлення\s*№|№\s*замовлення"),
]

GENERIC_NUMBER = re.compile(
    r"(?:Рахунок на оплату|Рахунок на підтвердження|Рахунок-фактура|Видаткова накладна|Замовлення покупця"
    r"|Специфікація|Комерційна пропозиція|КОММЕРЧЕСКОЕ ПРЕДЛОЖЕНИЕ|Сч[её]т на оплату|Расходная накладная"
    r"|Заказ покупателя|Рахунок|Замовлення|Сч[её]т|Заказ)\s*№\s*\|?\s*([0-9A-Za-zА-Яа-яІіЇїЄє][\w\-/]*)",
    FLAGS,
)

# Сума: «на суму 1 707,00 UAH» — рядок, який 1С пише під кожним документом; далі — підсумкові підписи.
GENERIC_ON_SUM = re.compile(
    r"[нНH][аa]\s+сумм?[уиy]\s*:?\s+(" + NUM + r")\s*(грн|UAH|USD|EUR|[уy]\.?\s?[оo]\.?|\$|€)", FLAGS)  # OCR: «Ha суму»
GENERIC_TOTALS = [
    r"До оплати", r"Всього зі знижкою", r"Всього з ПДВ", r"Разом з ПДВ", r"ЗАГАЛОМ",
    r"Вартість замовлення", r"Всьог\s?о", r"Разом", r"Итого",   # «Всьог о» — WinCalc розриває слово
]
CURRENCY_WORDS = {"грн": "UAH", "uah": "UAH", "usd": "USD", "$": "USD", "eur": "EUR", "€": "EUR"}
GENERIC_RATE = re.compile(r"Курс(?:\s*USD|\s*1\$|\s*\$)?\s*[:=]?\s*\|?\s*(\d+(?:[.,]\d+)?)", FLAGS)
CODES = re.compile(r"(?:ЄДРПОУ|ІПН|Код)\D{0,20}?(\d{8}|\d{10})\b", FLAGS)


@dataclass
class Field:
    value: object = None
    how: str = ""          # звідки взято — показуємо працівнику


@dataclass
class Recognition:
    file: str
    kind: str
    sha256: str
    supplier: Field = field(default_factory=Field)
    supplier_crm: Optional[str] = None
    product_type: Optional[str] = None
    doc_type: Field = field(default_factory=Field)
    number: Field = field(default_factory=Field)       # у форматі звіту
    number_full: Optional[str] = None                   # як у документі
    date: Field = field(default_factory=Field)
    sum_uah: Field = field(default_factory=Field)
    currency: Optional[str] = None
    sum_foreign: Optional[float] = None
    rate: Optional[float] = None
    codes: List[str] = field(default_factory=list)
    needs_ocr: bool = False
    ocr_used: bool = False
    warnings: List[str] = field(default_factory=list)

    def to_dict(self) -> dict:
        d = asdict(self)
        if isinstance(self.date.value, datetime.date):
            d["date"]["value"] = self.date.value.isoformat()
        return d


def load_suppliers(path: str = SUPPLIERS_PATH, overrides_path: Optional[str] = None) -> List[dict]:
    """Довідник з програми + спільні правки з папки журналу (suppliers_custom.json):
    назва в CRM, тип товару, вивчені «відбитки» (ЄДРПОУ), нові постачальники."""
    with open(path, encoding="utf-8") as f:
        data = json.load(f)
    over = {}
    if overrides_path and os.path.isfile(overrides_path):
        try:
            with open(overrides_path, encoding="utf-8") as f:
                over = json.load(f)
        except (OSError, ValueError):
            over = {}
    out, names = [], set()
    for s in data["suppliers"]:
        s = dict(s)
        o = over.get(s["name"], {})
        for k in ("crm", "type"):
            if o.get(k):
                s[k] = o[k]
        s["match"] = list(s.get("match", [])) + [re.escape(c) for c in o.get("codes", [])]
        out.append(s)
        names.add(s["name"])
    for name, o in over.items():
        if name not in names and not name.startswith("_"):
            out.append({"name": name, "crm": o.get("crm"), "type": o.get("type"),
                        "match": [re.escape(c) for c in o.get("codes", [])]})
    for s in out:
        s["_match"] = [re.compile(p, FLAGS) for p in s.get("match", [])]
    return out


def save_override(overrides_path: str, name: str, crm: Optional[str] = None, type_: Optional[str] = None,
                  codes: Optional[List[str]] = None) -> None:
    """Запам’ятати для всіх ПК: назву в CRM, тип товару, ЄДРПОУ, за яким впізнавати постачальника."""
    over = {}
    if os.path.isfile(overrides_path):
        try:
            with open(overrides_path, encoding="utf-8") as f:
                over = json.load(f)
        except (OSError, ValueError):
            over = {}
    o = over.setdefault(name, {})
    if crm is not None:
        o["crm"] = crm
    if type_:
        o["type"] = type_
    own = set(over.get("_own_codes", []))
    if codes:
        o["codes"] = sorted((set(o.get("codes", [])) | set(codes)) - own)
    # код, що трапився в документах двох різних постачальників, — це наш код (покупця), не відбиток
    seen = {}
    for n, v in over.items():
        if not n.startswith("_"):
            for c in v.get("codes", []):
                seen.setdefault(c, set()).add(n)
    shared = {c for c, ns in seen.items() if len(ns) > 1}
    if shared:
        over["_own_codes"] = sorted(own | shared)
        for n, v in over.items():
            if not n.startswith("_") and v.get("codes"):
                v["codes"] = [c for c in v["codes"] if c not in shared]
    tmp = overrides_path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(over, f, ensure_ascii=False, indent=1)
    from .folder_cache import replace_retry   # Google Диск на мить тримає файл
    replace_retry(tmp, overrides_path)


def _rx(pattern: str) -> re.Pattern:
    return re.compile(pattern.replace("{NUM}", NUM), FLAGS)


def normalize_number(raw: str) -> str:
    """№ у форматі звіту: TR24-157090 → 157090, НФ-5641 → 5641, СД000001426 → 1426, 812498AL → 812498.
    Номери виду 45-183300 чи 1470-330 лишаються як є."""
    s = raw.strip().strip(".,;|/")
    m = re.fullmatch(r"[A-Za-zА-Яа-яІіЇїЄє]+\d*-0*(\d+)", s)
    if m:
        return m.group(1)
    m = re.fullmatch(r"[A-Za-zА-Яа-яІіЇїЄє]+0*(\d+)", s)
    if m:
        return m.group(1)
    m = re.fullmatch(r"0*(\d+)[A-Za-zА-Яа-яІіЇїЄє]+", s)
    if m:
        return m.group(1)
    return s


def _detect_supplier(flat: str, suppliers: List[dict]):
    best, best_score, hits = None, 0, []
    for s in suppliers:
        found = [p.pattern for p in s["_match"] if p.search(flat)]
        if len(found) > best_score:
            best, best_score, hits = s, len(found), found
    return best, hits


def _first(patterns, text):
    for p in patterns:
        m = _rx(p).search(text)
        if m:
            return m
    return None


def recognize_document(doc: Document, suppliers: Optional[List[dict]] = None) -> Recognition:
    suppliers = suppliers if suppliers is not None else load_suppliers()
    r = Recognition(file=doc.name, kind=doc.kind, sha256=doc.sha256, needs_ocr=doc.needs_ocr,
                    ocr_used=doc.ocr_used)
    r.warnings.extend(doc.errors)
    if doc.ocr_used:
        r.warnings.append("Текст розпізнано з картинки — перевірте № і суму уважно.")
    text = doc.flat
    if not text:
        if doc.needs_ocr:
            r.warnings.append("Це зображення або скан — потрібне розпізнавання тексту (OCR). Поки введіть дані вручну.")
        _number_from_filename(r, doc.name)
        return r

    # постачальник
    sup, hits = _detect_supplier(text, suppliers)
    if sup:
        pretty = [re.sub(r"\\[bdsw]|\\s\*|[\\^$()?+|\[\]{}]", "", h).replace("*", "") for h in hits]
        r.supplier = Field(sup["name"], "впізнано за: " + ", ".join(pretty))
        r.supplier_crm = sup.get("crm")
        r.product_type = sup.get("type")
        if sup.get("crm") is None:
            r.warnings.append(f"Назву «{sup['name']}» у полі CRM «Виробник» ще не звірено.")
    else:
        r.warnings.append("Постачальника не впізнано — оберіть зі списку, програма запам’ятає.")
    r.codes = sorted(set(CODES.findall(text)))

    # тип документа
    for title, pat in DOC_TYPES:
        if re.search(pat, text, FLAGS):
            r.doc_type = Field(title, "за заголовком документа")
            break

    # номер
    m = _rx(sup["number"]).search(text) if sup and sup.get("number") else None
    if m:
        r.number = Field(m.group(1), "правило постачальника")
        r.number_full = m.group(0)
    else:
        m = GENERIC_NUMBER.search(text)
        if m:
            r.number = Field(normalize_number(m.group(1)), "загальне правило")
            r.number_full = m.group(1)
        else:
            _number_from_filename(r, doc.name)

    # дата
    d = parse_date(text)
    if d:
        r.date = Field(d, "з документа")

    # валюта й курс
    foreign = (sup or {}).get("foreign") or {}
    if foreign.get("rate"):
        m = _rx(foreign["rate"]).search(text)
        if m:
            r.rate = parse_amount(m.group(1))
    if foreign.get("sum"):
        m = _rx(foreign["sum"]).search(text)
        if m:
            r.sum_foreign = parse_amount(m.group(1))
            r.currency = foreign.get("currency", "USD")
    if r.rate is None:
        m = GENERIC_RATE.search(text)
        if m:
            r.rate = parse_amount(m.group(1))

    # сума в гривнях
    if sup and sup.get("sum"):
        m = _first(sup["sum"], text)
        if m:
            r.sum_uah = Field(parse_amount(m.group(1)), "правило постачальника")
    if r.sum_uah.value is None:
        for m in GENERIC_ON_SUM.finditer(text):
            cur = CURRENCY_WORDS.get(m.group(2).lower().replace(" ", ""), "USD")
            amount = parse_amount(m.group(1))
            if cur == "UAH":
                r.sum_uah = Field(amount, "рядок «на суму … грн»")
                break
            if r.sum_foreign is None:
                r.sum_foreign, r.currency = amount, cur
    if r.sum_uah.value is None and not (sup and sup.get("sum") == []):
        for label in GENERIC_TOTALS:
            m = re.search(label + r"\s*:?\s*\|?\s*(" + NUM + r")\s*(грн|UAH|USD|у\.?\s?о|\$)?", text, FLAGS)
            if m and parse_amount(m.group(1)):
                if m.group(2) and m.group(2).lower() not in ("грн", "uah"):
                    if r.sum_foreign is None:
                        r.sum_foreign, r.currency = parse_amount(m.group(1)), "USD"
                    continue
                r.sum_uah = Field(parse_amount(m.group(1)), f"підсумок «{label}»")
                break
    if r.sum_uah.value is None and r.sum_foreign and r.rate:
        r.sum_uah = Field(round(r.sum_foreign * r.rate, 2),
                          f"пораховано: {r.sum_foreign} {r.currency or 'у.о.'} × курс {r.rate} — перевірте")
    if r.sum_foreign and not r.currency:
        r.currency = "USD"
    if r.sum_uah.value is None:
        r.warnings.append("Суму не знайдено — введіть вручну.")
    if r.number.value is None:
        r.warnings.append("Номер не знайдено — введіть вручну.")
    return r


def _number_from_filename(r: Recognition, name: str) -> None:
    m = re.search(r"№\s*([0-9A-Za-zА-Яа-яІіЇїЄє][\w\-]*)", name) or re.match(r"([A-Za-zА-Яа-яІіЇїЄє]*\d[\w\-]*)", name)
    if m:
        r.number = Field(normalize_number(m.group(1)), "з назви файлу — перевірте")


def recognize_file(path: str, suppliers: Optional[List[dict]] = None) -> Recognition:
    return recognize_document(read_document(path), suppliers)
