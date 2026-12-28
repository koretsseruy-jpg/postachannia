"""Заповнити журнал за рік: зі старого звіту постачання і з папки обраток на сервері.

1. Старий звіт (аркуш «Запуск виправлено»): рядки, у яких запуск / прийняття цього року, — у журнал
   (той самий перенос, що й «Перенести звіт у журнал», лише з фільтром за роком; повтор не дублює).
2. Папка обраток <корінь>\\<рік>\\Обратки з заводу\\<Постачальник>\\<№> <Клієнт>.<розширення>:
   кожен файл, якого ще немає в журналі (той самий постачальник і номер), стає записом журналу —
   номер і клієнт з назви файлу (або з самого документа), сума й дата з документа, угода KeyCRM
   за номером замовлення (позначки TR24-, 01-, 45- не заважають) або за клієнтом.
3. Угоди KeyCRM, запущені цього року, для яких після цього в журналі нічого немає, — окремий список
   «без обратки», щоб людина подивилася їх вручну.

У KeyCRM нічого не пишеться. Усе внесене позначено fill_batch — «Скасувати останнє заповнення» ховає ці записи.
"""
import datetime
import hashlib
import os
import re
import uuid
from typing import Callable, Dict, List, Optional

from . import excel, loads
from .journal import Journal, new_record, now_iso

DOC_EXT = {".pdf", ".xlsx", ".xls", ".xlsm", ".docx", ".jpg", ".jpeg", ".png", ".tif", ".tiff", ".bmp", ".heic"}
NAME_RX = re.compile(r"^\s*№?\s*([A-Za-zА-Яа-яІіЇїЄє]{0,4}\d{0,4}-?\d{3,}[\w\-/]*)\s*(.*)$")
COPY_RX = re.compile(r"\s*\(\d+\)\s*$")


def _year_of(*vals) -> Optional[int]:
    for v in vals:
        if v and re.match(r"\d{4}-", str(v)):
            return int(str(v)[:4])
    return None


def _norm(s: str) -> str:
    return re.sub(r"[^0-9a-zа-яіїєґ]", "", (s or "").lower())


def parse_name(filename: str):
    """«165886 Скиба Ігор.pdf» → ("165886", "Скиба Ігор"); «Рахунок 15.pdf» → ("", "")."""
    stem = COPY_RX.sub("", os.path.splitext(os.path.basename(filename))[0])
    m = NAME_RX.match(stem)
    if not m:
        return "", ""
    return m.group(1).strip(" .-_"), m.group(2).strip(" .-_")


def scan_files(files_root: str, year: int) -> List[dict]:
    """Файли обраток за рік: [{path, supplier, number, client}]."""
    base = os.path.join(files_root, str(year), "Обратки з заводу")
    out = []
    if not os.path.isdir(base):
        return out
    for sup in sorted(os.listdir(base)):
        sdir = os.path.join(base, sup)
        if not os.path.isdir(sdir):
            continue
        for root, _dirs, names in os.walk(sdir):
            for n in sorted(names):
                if os.path.splitext(n)[1].lower() not in DOC_EXT or n.startswith("~$"):
                    continue
                number, client = parse_name(n)
                out.append({"path": os.path.join(root, n), "supplier": sup, "number": number, "client": client})
    return out


class Index:
    """Що вже є в журналі: (постачальник, основний номер), шляхи файлів, угоди."""

    def __init__(self, records: List[dict]):
        self.keys, self.paths, self.deals = set(), set(), set()
        for r in records:
            for f in loads._forms(r):
                c = loads.core_number(f)
                if c:
                    self.keys.add((_norm(r.get("supplier")), c))
                    self.keys.add(("", c))
            for f in r.get("files") or []:
                if f.get("server_path"):
                    self.paths.add(os.path.normcase(os.path.abspath(f["server_path"])))
            if r.get("deal_key"):
                self.deals.add(r["deal_key"])

    def has(self, supplier: str, number: str) -> bool:
        c = loads.core_number(number)
        return bool(c) and ((_norm(supplier), c) in self.keys)

    def add(self, rec: dict) -> None:
        for f in loads._forms(rec):
            c = loads.core_number(f)
            if c:
                self.keys.add((_norm(rec.get("supplier")), c))
        for f in rec.get("files") or []:
            self.paths.add(os.path.normcase(os.path.abspath(f["server_path"])))
        if rec.get("deal_key"):
            self.deals.add(rec["deal_key"])


def match_deal(number: str, client: str, deals) -> Optional[dict]:
    """Угода KeyCRM за номером замовлення (з позначками заводу), інакше — за точним клієнтом, якщо одна."""
    all_deals = list(deals.deals.values()) if deals else []
    if number:
        found = loads.find_in_crm([number], all_deals).get(number) or []
        if len(found) == 1:
            return found[0]
        if len(found) > 1 and client:
            same = [d for d in found if _norm(d.get("client")) == _norm(client)]
            if len(same) == 1:
                return same[0]
    if client and len(_norm(client)) >= 5:
        same = [d for d in all_deals if _norm(d.get("client")) == _norm(client)]
        if len(same) == 1:
            return same[0]
    return None


def _deal_fields(d: dict) -> dict:
    return {"deal_key": d["key"], "deal_kind": d["kind"], "deal_id": d["id"], "deal_title": d.get("title") or "",
            "client": d.get("client") or "", "manager": d.get("manager") or "", "pipeline": d.get("pipeline") or "",
            "deal_sum": d.get("sum")}


def record_from_file(item: dict, deals, suppliers: List[dict], supplier_names: List[str], batch: str,
                     recognize: bool = True) -> dict:
    path = item["path"]
    number, client = item["number"], item["client"]
    sum_uah = doc_date = None
    number_full = number
    currency = sum_foreign = None
    product_type = ""
    sha = ""
    warn = []
    if recognize:
        try:
            from .recognize import recognize_file
            r = recognize_file(path, suppliers)
            sha = r.sha256
            if not number and r.number.value:
                number, number_full = str(r.number.value), r.number_full or str(r.number.value)
            sum_uah = r.sum_uah.value
            doc_date = r.date.value.isoformat() if isinstance(r.date.value, datetime.date) else r.date.value
            currency, sum_foreign = r.currency, r.sum_foreign
            product_type = r.product_type or ""
        except Exception as e:   # нечитабельний файл — запис усе одно буде, без суми
            warn.append(f"документ не прочитано: {e}")
    supplier = excel._norm_supplier(item["supplier"], supplier_names)
    mtime = datetime.date.fromtimestamp(os.path.getmtime(path)).isoformat()
    launch = doc_date if doc_date and str(doc_date)[:4] == mtime[:4] else mtime
    rec = new_record(
        id="fs-" + hashlib.sha1(os.path.normcase(os.path.abspath(path)).encode("utf-8")).hexdigest()[:12],
        source="з папки обраток", launched_by="", created_at=now_iso(), supplier=supplier, product_type=product_type,
        number=number, number_full=number_full, client=client, deal_title=client, sum_uah=sum_uah,
        currency=currency, sum_foreign=sum_foreign, doc_date=doc_date, launch_date=launch, accepted_date=launch,
        status="в роботі", fill_batch=batch,
        note="внесено автоматично з папки обраток — перевірте статус і прихід" + ("; " + "; ".join(warn) if warn else ""),
        files=[{"name": os.path.basename(path), "server_path": path, "sha256": sha, "crm_file_id": None}],
    )
    d = match_deal(number, client, deals)
    if d:
        rec.update(_deal_fields(d))
        if not rec["client"]:
            rec["client"] = d.get("client") or ""
    return rec


def deal_launch_year(d: dict) -> Optional[int]:
    f = d.get("fields") or {}
    return _year_of(f.get("launch_date"), d.get("status_changed_at") if "запуск" in (d.get("status") or "").lower() else None,
                    d.get("created_at"))


def without_obratka(year: int, deals, index: Index) -> List[dict]:
    """Угоди, запущені цього року, яких немає в журналі."""
    out = []
    for d in (deals.deals.values() if deals else []):
        if d["key"] in index.deals or deal_launch_year(d) != year:
            continue
        status = (d.get("status") or "").lower()
        f = d.get("fields") or {}
        if not (f.get("launch_date") or f.get("number") or "запуск" in status):
            continue   # ще не запускали — обратки й не буде
        out.append(d)
    out.sort(key=lambda d: (d.get("fields") or {}).get("launch_date") or d.get("created_at") or "")
    return out


def run(year: int, journal: Journal, deals, files_root: str, report_path: str, suppliers: List[dict], by: str,
        write: bool, progress: Callable[[str], None] = lambda m: None, use_report: bool = True,
        use_files: bool = True, recognize: bool = True) -> dict:
    """write=False — лише порахувати (нічого не записується). → підсумок і списки."""
    batch = f"{datetime.datetime.now():%Y%m%d-%H%M}-{uuid.uuid4().hex[:4]}"
    names = [s["name"] for s in suppliers]
    res = {"batch": batch, "year": year, "report": None, "files_total": 0, "files_new": [], "files_known": 0,
           "linked": 0, "no_deal": 0, "no_obratka": []}
    if use_report and report_path and os.path.isfile(report_path):
        progress("Старий звіт: читаю рядки за рік…")
        res["report"] = excel.import_report(report_path, journal, deals, names, by, progress, year=year, write=write,
                                            batch=batch)
    records = journal.all(include_replaced=True)
    if not write and res["report"]:
        records = records + res["report"].get("preview", [])
    index = Index(records)
    if use_files and files_root:
        progress("Папка обраток: шукаю файли…")
        items = scan_files(files_root, year)
        res["files_total"] = len(items)
        for i, it in enumerate(items):
            if i % 25 == 0:
                progress(f"Папка обраток: {i} з {len(items)}…")
            key = os.path.normcase(os.path.abspath(it["path"]))
            if key in index.paths or (it["number"] and index.has(it["supplier"], it["number"])):
                res["files_known"] += 1
                continue
            rec = record_from_file(it, deals, suppliers, names, batch, recognize=recognize and write)
            if rec["number"] and index.has(rec["supplier"], rec["number"]):
                res["files_known"] += 1
                continue
            index.add(rec)
            res["files_new"].append(rec)
            res["linked" if rec.get("deal_key") else "no_deal"] += 1
            if write:
                journal.save(rec, by, "внесено з папки обраток (заповнення журналу)")
    res["no_obratka"] = without_obratka(year, deals, index)
    progress("Готово.")
    return res


def undo(journal: Journal, batch: str, by: str) -> int:
    """Сховати записи, внесені заповненням batch (позначаються «замінено», файли й угоди не чіпаються)."""
    n = 0
    for r in journal.all(include_replaced=True):
        if r.get("fill_batch") == batch and not r.get("replaced"):
            r["replaced"] = True
            r["note"] = (r.get("note") or "") + " | скасовано заповнення журналу"
            journal.save(r, by, "скасовано заповнення журналу")
            n += 1
    return n
