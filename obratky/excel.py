"""Excel: експорт журналу у вигляді звіту постачання, реєстр для бухгалтерії, список «не запущено»,
перенесення старого звіту в журнал, звірка з актом постачальника."""
import datetime
import hashlib
import os
import re
from typing import Callable, Dict, List, Optional

from .amounts import parse_amount
from .journal import Journal, new_record, record_color
from .reader import read_document
from .recognize import normalize_number

RED, GREEN, BLACK = "C62828", "2E7D32", "000000"
MOUNTED_FILL = "F4B084"

REPORT_COLUMNS = [
    ("Дата прийняття", 13), ("Статус угоди", 14), ("Дата принесення файлу в роботу", 14), ("Менеджер замовлення", 16),
    ("Менеджер запуск", 14), ("Воронка", 16), ("Сума угоди", 12), ("Угода / замовник", 40), ("Постачальник", 16),
    ("Тип товару", 16), ("Номер замовлення", 16), ("Сума закупки", 13), ("Дата запуску", 12),
    ("Дата орієнтовної готовності", 13), ("Дата приходу", 12), ("Примітка", 40), ("Доставка/монтаж", 16),
    ("Валюта", 18), ("CRM", 8),
]


def _d(iso):
    if not iso:
        return None
    try:
        return datetime.date.fromisoformat(str(iso)[:10])
    except ValueError:
        return str(iso)


def is_mounted(rec: dict, deals) -> bool:
    d = deals.get(rec["deal_key"]) if (deals and rec.get("deal_key")) else None
    if d:
        m = (d.get("fields") or {}).get("mount_date")
        return bool(m) and str(m)[:10] <= datetime.date.today().isoformat()
    return bool(rec.get("mounted_hint"))


def _sheet(wb, title, columns):
    from openpyxl.styles import Alignment, Font, PatternFill
    ws = wb.create_sheet(title)
    for i, (name, width) in enumerate(columns, 1):
        c = ws.cell(row=1, column=i, value=name)
        c.font = Font(bold=True)
        c.fill = PatternFill("solid", fgColor="DDE3F3")
        c.alignment = Alignment(wrap_text=True, vertical="center")
        ws.column_dimensions[c.column_letter].width = width
    ws.freeze_panes = "A2"
    return ws


def export_journal(records: List[dict], deals, path: str) -> str:
    from openpyxl import Workbook
    from openpyxl.styles import Font, PatternFill
    wb = Workbook()
    wb.remove(wb.active)
    # аркуш як у звіті постачання (його ж читає «Перенести звіт»); остання колонка — службовий id запису,
    # щоб повторне перенесення цього файлу не задвоювало записи
    ws = _sheet(wb, "Запуск виправлено", REPORT_COLUMNS + [("ID запису (службове)", 16)])
    seen_deal = set()
    for r in records:
        first = r.get("deal_key") not in seen_deal
        seen_deal.add(r.get("deal_key"))
        cur = ""
        if r.get("sum_foreign"):
            cur = f"{r['sum_foreign']} {r.get('currency') or ''} × {r.get('rate') or ''}".strip()
        crm = (r.get("crm") or {}).get("ok")
        row = [_d(r.get("accepted_date")), r.get("status"), _d((r.get("created_at") or "")[:10]), r.get("manager"),
               r.get("launched_by"), r.get("pipeline"), r.get("deal_sum") if (first and r.get("deal_key")) else None,
               r.get("deal_title") if r.get("client") in ("", None, r.get("deal_title")) else f"{r.get('client')} · {r.get('deal_title')}",
               r.get("supplier"), r.get("product_type"), r.get("number"), r.get("sum_uah"), _d(r.get("launch_date")),
               _d(r.get("ready_date")), _d(r.get("arrival_date")), r.get("note"), r.get("delivery"), cur,
               "✓" if crm else ("!" if crm is False else ""), r.get("id")]
        ws.append(row)
        n = ws.max_row
        color = {"red": RED, "green": GREEN}.get(record_color(r), BLACK)
        ws.cell(row=n, column=8).font = Font(color=color, bold=color != BLACK)
        if r.get("important"):
            ws.cell(row=n, column=16).font = Font(color=RED)
        if is_mounted(r, deals):
            for c in range(1, len(REPORT_COLUMNS) + 1):
                ws.cell(row=n, column=c).fill = PatternFill("solid", fgColor=MOUNTED_FILL)
        for c in (1, 3, 13, 14, 15):
            ws.cell(row=n, column=c).number_format = "DD.MM.YYYY"
        for c in (7, 12):
            ws.cell(row=n, column=c).number_format = "#,##0.00"
    ws.auto_filter.ref = ws.dimensions
    legend = wb.create_sheet("Легенда")
    for line in ["Назва угоди: червона — не запущено / немає обратки; зелена — у роботі на заводі; чорна — приїхало на склад.",
                 "Заливка рядка — угоду змонтовано (за полем «Дата монтажу» в CRM).",
                 "Червона примітка — важливо.", "CRM: ✓ записано в KeyCRM, ! — є зауваження.",
                 f"Сформовано програмою «Постачання» {datetime.datetime.now():%d.%m.%Y %H:%M}."]:
        legend.append([line])
    legend.column_dimensions["A"].width = 110
    wb.save(path)
    return path


def export_accounting(items: List[dict], deals, path: str) -> str:
    """items: [{state, records}] — угоди, по яких запущено все."""
    from openpyxl import Workbook
    from openpyxl.styles import Font
    wb = Workbook()
    wb.remove(wb.active)
    from .journal import doc_label, order_label, what_label
    ws = _sheet(wb, "Закупка", [("Угода / замовник", 40), ("Менеджер", 18), ("Воронка", 22), ("Запущено все", 13),
                                ("Постачальник", 18), ("Що", 18), ("№ обратки / звідки", 18), ("Сума закупки, грн", 16),
                                ("Валюта / ціна", 24), ("Дата запуску", 13), ("Хто запустив", 14)])
    ws2 = _sheet(wb, "Продаж (з CRM)", [("Угода / замовник", 40), ("Менеджер", 18), ("Позиція", 40), ("К-сть", 8),
                                         ("Ціна", 14), ("Сума", 14), ("Сума угоди", 14)])
    total = 0.0
    for it in items:
        st, recs = it["state"], it["records"]
        title = f"{st.get('client') or ''} · {st.get('deal_title') or ''}".strip(" ·")
        from .directions import of_state
        direction = of_state(st)
        deal_total = 0.0
        for r in recs:
            cur = f"{r['sum_foreign']} {r.get('currency') or ''} × {r.get('rate') or ''}" if r.get("sum_foreign") else ""
            if (r.get("kind") or "obratka") != "obratka":
                cur = r.get("price_source") or cur
            what = " · ".join(x for x in (order_label(r), what_label(r)) if x)
            ws.append([title, st.get("manager"), direction, _d(st.get("all_launched_at")), r.get("supplier"),
                       what, doc_label(r), r.get("sum_uah"), cur, _d(r.get("launch_date")), r.get("launched_by")])
            deal_total += r.get("sum_uah") or 0
        ws.append([title, "", "", "", "Разом закупка", "", "", deal_total])
        ws.cell(row=ws.max_row, column=5).font = Font(bold=True)
        ws.cell(row=ws.max_row, column=8).font = Font(bold=True)
        ws.append([])
        total += deal_total
        d = deals.get(st["deal_key"]) if deals else None
        if d:
            for p in d.get("products") or []:
                qty, price = p.get("quantity") or 1, p.get("price") or 0
                ws2.append([title, d.get("manager"), p.get("name"), qty, price, qty * price, d.get("sum")])
                if "монтаж" in (p.get("name") or "").lower():
                    ws2.cell(row=ws2.max_row, column=3).font = Font(bold=True)
            ws2.append([])
    ws.append(["УСЬОГО ЗАКУПКА", "", "", "", "", "", "", total])
    ws.cell(row=ws.max_row, column=1).font = Font(bold=True)
    for sh in (ws, ws2):
        for row in sh.iter_rows(min_row=2):
            for c in row:
                if isinstance(c.value, float) or (isinstance(c.value, int) and c.column > 4):
                    c.number_format = "#,##0.00"
                if isinstance(c.value, datetime.date):
                    c.number_format = "DD.MM.YYYY"
    wb.save(path)
    return path


def export_rows(columns: List[tuple], rows: List[list], path: str, title: str = "Аркуш") -> str:
    from openpyxl import Workbook
    wb = Workbook()
    wb.remove(wb.active)
    ws = _sheet(wb, title, columns)
    for r in rows:
        ws.append(r)
    ws.auto_filter.ref = ws.dimensions
    wb.save(path)
    return path


# ---------- перенесення старого звіту ----------
SUPPLIER_ALIASES = {"вікнарьов": "Вікнарьоф", "вікнарьоф": "Вікнарьоф", "інші": "Інше", "інше!!!": "Інше",
                    "інше": "Інше", "інші з пром юа": "Інше", "aft": "АФТ", "леся плюс": "Леся плюс",
                    "глас-тех": "Glass Tech", "глас тех": "Glass Tech", "контракт": "Контракт 61",
                    "м.с.елемент": "МС Елемент", "мс елемент": "МС Елемент", "одф": "ODF", "сф": "SF"}
STATUS_ALIASES = {"обратка на погодження": "обратка на погодженні"}


def _norm_supplier(raw: str, names: List[str]) -> str:
    t = re.sub(r"\s+", " ", (raw or "").strip())
    low = t.lower()
    if low in SUPPLIER_ALIASES:
        return SUPPLIER_ALIASES[low]
    for n in names:
        if n.lower() == low:
            return n
    return t


def _num_from_report(raw) -> (str, str):
    s = str(raw or "").replace("\xa0", " ").strip()
    if not s or re.fullmatch(r"№?\s*0+", s):
        return "", s
    m = re.search(r"№\s*([0-9A-Za-zА-Яа-яІіЇїЄє][\w\-/]*)", s)
    if m:
        return m.group(1), s
    m = re.fullmatch(r"[\d\- /]+", s)
    return (s.replace(" ", "") if m else ""), s


def _date_any(v) -> Optional[str]:
    d = None
    if isinstance(v, datetime.datetime):
        d = v.date()
    elif isinstance(v, datetime.date):
        d = v
    else:
        m = re.fullmatch(r"(\d{1,2})[.,](\d{1,2})[.,](\d{4})", str(v or "").strip())
        if m:
            try:
                d = datetime.date(int(m.group(3)), int(m.group(2)), int(m.group(1)))
            except ValueError:
                d = None
    if d and 2015 <= d.year <= 2035:   # «07.01.1900» у звіті — це не дата
        return d.isoformat()
    return None


def _clean(v) -> str:
    s = re.sub(r"_x[0-9A-Fa-f]{4}_", "", str(v or ""))          # службові коди Excel
    s = re.sub(r"[\x00-\x1f\x7f​-‏‪-‮⁦-⁩﻿-]", " ", s)  # невидимі й керівні символи
    return re.sub(r"\s+", " ", s.replace("\xa0", " ")).strip()


def import_report(path: str, journal: Journal, deals, supplier_names: List[str], by: str,
                  progress: Callable[[str], None] = lambda s: None, sheet: str = "Запуск виправлено",
                  year: Optional[int] = None, write: bool = True, batch: str = "") -> Dict[str, int]:
    """year — лише рядки, де запуск (або прийняття, або створення) цього року; write=False — лише порахувати
    (записи для перегляду — у stats["preview"]); batch — позначка заповнення журналу (щоб можна було скасувати)."""
    import openpyxl
    progress("Відкриваю звіт…")
    wb = openpyxl.load_workbook(path, data_only=True)
    ws = wb[sheet] if sheet in wb.sheetnames else wb.worksheets[0]
    existing = {r["id"] for r in journal.all(include_replaced=True)}
    by_number: Dict[str, List[dict]] = {}
    for d in (deals.deals.values() if deals else []):
        for n in str((d.get("fields") or {}).get("number") or "").split(","):
            n = n.strip()
            if n:
                by_number.setdefault(n, []).append(d)
    stats = {"rows": 0, "new": 0, "skipped": 0, "linked": 0, "other_year": 0, "preview": []}
    for row in ws.iter_rows(min_row=2, max_col=20):
        vals = [c.value for c in row]
        if not any(str(vals[i] or "").strip() for i in (7, 8, 10)):
            continue
        stats["rows"] += 1
        if len(vals) > 19 and vals[19] and str(vals[19]) in existing:
            stats["skipped"] += 1        # рядок із дубля звіту, який зробила сама програма
            continue
        vals = vals[:17]
        row = row[:17]
        rid = "imp-" + hashlib.sha1(("|".join(str(v) for v in vals)).encode("utf-8")).hexdigest()[:12]
        if rid in existing:
            stats["skipped"] += 1
            continue
        number, number_full = _num_from_report(vals[10])
        lraw = str(vals[11] or "")
        amount = parse_amount(vals[11]) if vals[11] not in (None, "") else None
        fm = re.search(r"\(([\d\s.,]+)\s*(\$|євро|eur)", lraw, re.I)
        ready = _date_any(vals[13])
        note = _clean(vals[15])
        if vals[13] and not ready:
            note = (note + f" | Готовність: {vals[13]}").strip(" |")
        h, p = row[7], row[15]
        fill = h.fill.fgColor.rgb if (h.fill and h.fill.fill_type) else None
        pfont = p.font.color.rgb if (p.font and p.font.color is not None and p.font.color.type == "rgb") else None
        rec = new_record(
            id=rid, source="імпорт зі звіту",
            accepted_date=_date_any(vals[0]), status=STATUS_ALIASES.get(str(vals[1] or "").strip().lower(),
                                                                        str(vals[1] or "").strip().lower()),
            created_at=(_date_any(vals[2]) or ""), manager=_clean(vals[3]), launched_by=_clean(vals[4]),
            pipeline=_clean(vals[5]), deal_sum=parse_amount(vals[6]) if vals[6] not in (None, "") else None,
            deal_title=_clean(vals[7]), client="",
            supplier=_norm_supplier(_clean(vals[8]), supplier_names), product_type=_clean(vals[9]),
            number=number, number_full=number_full, sum_uah=amount,
            currency=("USD" if fm and fm.group(2) == "$" else ("EUR" if fm else None)),
            sum_foreign=parse_amount(fm.group(1)) if fm else None,
            launch_date=_date_any(vals[12]), ready_date=ready, arrival_date=_date_any(vals[14]),
            note=note, important=pfont == "FFFF0000", delivery=_clean(vals[16]),
            mounted_hint=fill == "FFC65911", crm={"ok": None, "errors": [], "file_ids": []},
        )
        if not rec["status"]:
            rec["status"] = "на приході" if rec["arrival_date"] else "в роботі"
        if year:
            y = next((d[:4] for d in (rec["launch_date"], rec["accepted_date"], rec["created_at"]) if d), "")
            if y != str(year):
                stats["other_year"] += 1
                continue
        if batch:
            rec["fill_batch"] = batch
        cands = by_number.get(number) if number else None
        if cands and len(cands) == 1:
            d = cands[0]
            rec.update({"deal_key": d["key"], "deal_kind": d["kind"], "deal_id": d["id"], "client": d["client"]})
            stats["linked"] += 1
        if write:
            journal.save(rec, by, "перенесено зі звіту постачання")
        else:
            stats["preview"].append(rec)
        stats["new"] += 1
        if stats["new"] % 200 == 0:
            progress(f"Перенесено {stats['new']} рядків…")
    progress(f"Готово: нових {stats['new']}, уже були {stats['skipped']}, прив’язано до угод CRM {stats['linked']}.")
    return stats


# ---------- звірка з актом постачальника ----------
# суми в рядку акту: «1 935,00», «726», «22654.02»; не частини дат і номерів (поруч «-», «.», літери)
NUM_RX = re.compile(r"(?<![\w.\-/])\d{1,3}(?:[  ]\d{3})*(?:[.,]\d{1,2})?(?![\w.\-/])|(?<![\w.\-/])\d+(?:[.,]\d{1,2})?(?![\w.\-/])")
DOC_RX = re.compile(r"(?:№\s*|\(\s*)([A-Za-zА-Яа-яІіЇїЄє]{0,4}-?\d{3,}[\w\-/]*)")


def reconcile(act_path: str, supplier: str, records: List[dict], date_from: Optional[str], date_to: Optional[str]) -> dict:
    doc = read_document(act_path)
    lines = [l for l in doc.text.splitlines() if l.strip()]
    recs = [r for r in records if r.get("supplier") == supplier and r.get("number")
            and (not date_from or (r.get("launch_date") or "") >= date_from)
            and (not date_to or (r.get("launch_date") or "") <= date_to)]
    ok, diff, missing = [], [], []
    used_lines = set()
    for r in recs:
        n = str(r["number"])
        rx = re.compile(r"(?<![\d])0*" + re.escape(n) + r"(?![\d])")
        hit = [i for i, l in enumerate(lines) if rx.search(l)]
        if not hit:
            missing.append(r)
            continue
        used_lines.update(hit)
        amounts = [parse_amount(a) for i in hit for a in NUM_RX.findall(lines[i])]
        if r.get("sum_uah") is not None and any(a is not None and abs(a - r["sum_uah"]) < 0.01 for a in amounts):
            ok.append(r)
        else:
            diff.append({"record": r, "act_amounts": [a for a in amounts if a is not None], "line": lines[hit[0]]})
    numbers = {str(r["number"]) for r in recs}
    extra = []
    for i, l in enumerate(lines):
        if i in used_lines:
            continue
        docs = DOC_RX.findall(l)
        amounts = [a for a in NUM_RX.findall(l)]
        if docs and amounts:
            n = normalize_number(docs[0])
            if n not in numbers:
                extra.append({"number": n, "line": l.strip()[:160], "amounts": [parse_amount(a) for a in amounts]})
    return {"ok": ok, "diff": diff, "missing": missing, "extra": extra, "ocr": doc.ocr_used, "errors": doc.errors}
