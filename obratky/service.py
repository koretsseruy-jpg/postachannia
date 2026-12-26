"""Що робить кнопка «Зберегти» і інші дії — без інтерфейсу, щоб можна було перевіряти окремо.

Порядок збереження обратки:
1. копія файлу на сервер (папка обраток);
2. запис у журнал — з цієї миті нічого не губиться, навіть якщо CRM недоступна;
3. KeyCRM: файл у вкладення, «Виробник» і «Номер замовлення» дописуються, дати;
4. перечитуємо угоду й перевіряємо, що записалося; результат — у записі журналу.
"""
import os
import time
from typing import Callable, List, Optional

from . import storage
from .crm import CARD_FIELDS, ORDER_FIELDS, CrmError, KeyCRM, merge_list, merge_numbers
from .deals import DealIndex
from .journal import Journal, new_record, today

Progress = Callable[[str], None]


class Context:
    def __init__(self, settings, journal: Journal, deals: DealIndex, crm: Optional[KeyCRM], suppliers: List[dict]):
        self.settings = settings
        self.journal = journal
        self.deals = deals
        self.crm = crm
        self.suppliers = suppliers

    @property
    def user(self) -> str:
        return self.settings.get("user") or "?"

    def supplier(self, name: str) -> Optional[dict]:
        for s in self.suppliers:
            if s["name"] == name:
                return s
        return None


def _fmap(deal: dict) -> dict:
    return CARD_FIELDS if deal["kind"] == "card" else ORDER_FIELDS


def build_record(ctx: Context, deal: Optional[dict], values: dict) -> dict:
    rec = new_record(launched_by=ctx.user)
    if deal:
        rec.update({
            "deal_key": deal["key"], "deal_kind": deal["kind"], "deal_id": deal["id"],
            "deal_title": deal["title"], "client": deal["client"], "manager": deal["manager"],
            "pipeline": deal["pipeline"], "deal_sum": deal.get("sum"),
            # дата прийняття — коли угоду перевели в запуск; якщо вже інший статус — дата запуску з CRM
            "accepted_date": ((deal.get("status_changed_at") or "")[:10] if "запуск" in (deal.get("status") or "").lower()
                              else (deal.get("fields") or {}).get("launch_date")),
        })
    else:
        rec.update({"deal_title": "Склад", "client": "Склад", "pipeline": "Склад"})
    rec.update(values)
    return rec


def precheck(ctx: Context, deal: Optional[dict], values: dict) -> List[str]:
    """Попередження до збереження (показуються у формі перевірки)."""
    warn = []
    if deal:
        sup = ctx.supplier(values.get("supplier", "")) or {}
        maker = sup.get("crm") or values.get("supplier")
        if maker and ctx.deals.deals and maker not in ctx.deals.known_makers():
            warn.append(f"«{maker}» немає у списку «Виробник» у CRM — завод у CRM не запишеться. "
                        f"Попросіть адміністратора KeyCRM додати його (файл і № запишуться).")
    for d in ctx.journal.duplicates(values.get("supplier", ""), str(values.get("number", ""))):
        warn.append(f"Така обратка вже є: {d.get('supplier')} № {d.get('number')} — {d.get('client') or d.get('deal_title')}, "
                    f"внесено {str(d.get('created_at'))[:10]} ({d.get('launched_by')}).")
    return warn


def save_obratka(ctx: Context, deal: Optional[dict], values: dict, files: List[dict], progress: Progress) -> dict:
    """files: [{path, sha256, name}] — файли однієї обратки (зазвичай один)."""
    rec = build_record(ctx, deal, values)
    year = int((rec.get("launch_date") or today())[:4])
    for f in files:
        progress(f"Копіюю «{f['name']}» у папку обраток…")
        dst = storage.store_file(ctx.settings["files_root"], rec["supplier"], rec["number"], rec["client"], f["path"], year)
        rec["files"].append({"name": f["name"], "server_path": dst, "sha256": f.get("sha256", ""), "crm_file_id": None})
    ctx.journal.save(rec, ctx.user, "внесено обратку")
    if deal:
        push_to_crm(ctx, rec, progress)
    return rec


def push_to_crm(ctx: Context, rec: dict, progress: Progress) -> dict:
    """Записує обратку в угоду KeyCRM. Можна викликати повторно — уже завантажені файли не дублюються."""
    errors = []
    if not ctx.crm:
        rec["crm"] = {"ok": False, "errors": ["Немає ключа KeyCRM — запис лише в журналі."], "file_ids": []}
        ctx.journal.save(rec, ctx.user, "CRM: немає ключа")
        return rec
    kind, did = rec["deal_kind"], rec["deal_id"]
    try:
        # 1. файли
        for f in rec["files"]:
            if f.get("crm_file_id"):
                continue
            src = f["server_path"] if os.path.isfile(f["server_path"]) else None
            if not src:
                errors.append(f"Файл «{f['name']}» не знайдено на сервері.")
                continue
            progress(f"Завантажую «{f['name']}» у KeyCRM…")
            ext = os.path.splitext(src)[1]
            up = ctx.crm.upload(src, storage.clean(f"{rec['number']} {rec['client']}") + ext)
            ctx.crm.attach(kind, did, up["id"])
            f["crm_file_id"] = up["id"]
        # 2. поля
        progress("Оновлюю поля угоди в KeyCRM…")
        deal = ctx.deals.refresh_one(ctx.crm, rec["deal_key"])
        fm = _fmap(deal)
        cur = deal["fields"]
        sup = ctx.supplier(rec["supplier"]) or {}
        maker = sup.get("crm") or rec["supplier"]
        values = {fm["maker"]: merge_list(cur.get("maker"), maker),
                  fm["number"]: merge_numbers(cur.get("number"), str(rec["number"]))}
        # дата запуску — найраніша, готовність — найпізніша серед обраток угоди
        recs = [r for r in ctx.journal.for_deal(rec["deal_key"]) if r["id"] != rec["id"]] + [rec]
        launches = sorted(r["launch_date"] for r in recs if r.get("launch_date"))
        if launches and not cur.get("launch_date"):
            values[fm["launch_date"]] = launches[0]
        key = "ready_date" if "ready_date" in fm else (
            "ready_glass" if "скл" in (rec.get("product_type") or "").lower() else "ready_fittings")
        readies = sorted([r["ready_date"] for r in recs if r.get("ready_date")] + ([cur[key]] if cur.get(key) else []))
        if readies and readies[-1] != cur.get(key):
            values[fm[key]] = readies[-1]
        ctx.crm.set_fields(kind, did, values)
        # 3. перевірка: KeyCRM застосовує зміни із затримкою — перечитуємо до ~15 с
        want_number = str(rec["number"])
        known = maker in ctx.deals.known_makers()
        number_ok = maker_ok = False
        for _ in range(8 if known else 3):
            time.sleep(3)
            deal = ctx.deals.refresh_one(ctx.crm, rec["deal_key"])
            number_ok = want_number in [p.strip() for p in str(deal["fields"].get("number") or "").split(",")]
            maker_ok = maker in (deal["fields"].get("maker") or [])
            if number_ok and maker_ok:
                break
        if not number_ok:
            errors.append("У полі «Номер замовлення» ще не видно № — перевірте угоду за хвилину.")
        if not maker_ok:
            errors.append(f"У полі «Виробник» не з’явився «{maker}»" + (
                ": такого значення немає у списку CRM. Попросіть адміністратора KeyCRM додати його або виправте назву в довіднику."
                if not known else " — перевірте угоду за хвилину."))
    except CrmError as e:
        errors.append(str(e))
    except OSError as e:
        errors.append(f"Помилка файлу: {e}")
    rec["crm"] = {"ok": not errors, "errors": errors, "file_ids": [f.get("crm_file_id") for f in rec["files"]]}
    ctx.journal.save(rec, ctx.user, "записано в KeyCRM" if not errors else "KeyCRM: " + "; ".join(errors))
    progress("Готово." if not errors else "Збережено в журналі, але з KeyCRM є проблеми: " + "; ".join(errors))
    return rec


def save_item(ctx: Context, deal: Optional[dict], values: dict, record: Optional[dict] = None) -> dict:
    """Позиція без обратки (ціна зі слів постачальника / з сайту / з чеку) або «взято зі складу».
    Іде в журнал і в реєстр для бухгалтерії; у KeyCRM нічого не пишемо — там немає № і заводу."""
    if record:
        record.update(values)
        return ctx.journal.save(record, ctx.user, "змінено вручну")
    rec = build_record(ctx, deal, values)
    rec["crm"] = {"ok": None, "errors": [], "file_ids": []}
    what = "взято зі складу" if values.get("kind") == "stock" else "внесено без обратки"
    return ctx.journal.save(rec, ctx.user, what)


def set_paint_stage(ctx: Context, rec: dict, stage: str) -> dict:
    """Фарбування: треба завезти → завезено → забрати → забрали (= готово, дата приходу)."""
    from .journal import PAINT_STAGES
    if stage not in PAINT_STAGES or stage == rec.get("paint_stage"):
        return rec
    rec["paint_stage"] = stage
    rec.setdefault("paint_dates", {})[stage] = today()
    if stage == PAINT_STAGES[-1]:
        rec["arrival_date"] = today()
        rec["status"] = "прийнято"
    else:
        rec["arrival_date"] = None
        rec["status"] = "в роботі"
    return ctx.journal.save(rec, ctx.user, f"фарбування: {stage}")


def set_direction(ctx: Context, deal: dict, direction: Optional[str]) -> dict:
    """Напрямок угоди обирає постачання (спільно для всіх ПК — у стані угоди в журналі)."""
    state = ctx.journal.deal_state(deal["key"])
    state.update({"direction": direction or None, "direction_by": ctx.user, "direction_at": today(),
                  "deal_title": deal["title"], "client": deal["client"], "pipeline": deal["pipeline"]})
    ctx.journal.save_deal_state(state, ctx.user, f"напрямок: {direction or 'не обрано'}")
    return state


def complete_deal(ctx: Context, deal: dict, progress: Progress) -> List[str]:
    """«По угоді запущено все»: статус «В роботі» в CRM + угода йде в реєстр для бухгалтерії."""
    from . import directions
    errors = []
    state = ctx.journal.deal_state(deal["key"])
    direction, _, _ = directions.of_deal(deal, state, ctx.journal.for_deal(deal["key"]))
    state.update({"all_launched": True, "all_launched_at": today(), "all_launched_by": ctx.user,
                  "deal_title": deal["title"], "client": deal["client"], "manager": deal["manager"],
                  "pipeline": deal["pipeline"], "direction_at_launch": direction})
    ctx.journal.save_deal_state(state, ctx.user, "запущено все")
    if ctx.crm:
        sid = ctx.deals.status_id(deal, "В роботі")
        if sid is None:
            errors.append("У воронці немає статусу «В роботі».")
        else:
            try:
                progress("Ставлю статус «В роботі» в KeyCRM…")
                ctx.crm.set_status(deal["kind"], deal["id"], sid)
                time.sleep(4)
                d = ctx.deals.refresh_one(ctx.crm, deal["key"])
                if d["status_id"] != sid:
                    errors.append("KeyCRM ще не показує статус «В роботі» — перевірте угоду за хвилину.")
            except CrmError as e:
                errors.append(str(e))
    else:
        errors.append("Немає ключа KeyCRM — статус не змінено.")
    return errors


def factory_answer(ctx: Context, rec: dict, text: str, new_ready: Optional[str]) -> dict:
    """«Перепитала завод»: що сказав завод (з датою й хто) і, якщо треба, нова дата готовності."""
    note = {"at": today(), "by": ctx.user, "text": text.strip(), "old_ready": rec.get("ready_date"),
            "new_ready": new_ready if new_ready and new_ready != rec.get("ready_date") else None}
    rec.setdefault("factory_notes", []).append(note)
    if note["new_ready"]:
        rec["ready_date"] = new_ready
    what = "перепитали завод: " + (note["text"] or "—") + (f"; нова готовність {new_ready}" if note["new_ready"] else "")
    return ctx.journal.save(rec, ctx.user, what)


def _arrival_comment(ctx: Context, rec: dict, date: str, what: str, progress: Progress) -> List[str]:
    """Кожен прихід — рядком у коментар угоди (у замовленні — коментар клієнта), як «[19.11] …» у CRM."""
    if not (rec.get("deal_key") and ctx.crm and rec.get("deal_id")):
        return []
    who = (rec.get("supplier") or "").strip()
    num = f" № {rec['number']}" if rec.get("number") else ""
    item = f" ({what_label_short(rec)})" if what_label_short(rec) else ""
    line = f"[{date[8:10]}.{date[5:7]}] Прихід: {who}{num}{item} — {what} ({ctx.user})"
    try:
        progress("Записую прихід в угоду в KeyCRM…")
        ctx.crm.add_comment(rec.get("deal_kind") or "card", int(rec["deal_id"]), line)
        return []
    except CrmError as e:
        msg = f"Прихід не записано в угоду: {e}"
        if getattr(ctx, "_warned", None) == msg:
            return []          # те саме попередження показуємо один раз за сеанс
        ctx._warned = msg
        return [msg]


def what_label_short(rec: dict) -> str:
    return rec.get("product_type") or ""


# етапи, з яких угоду можна перевести на «Продукт готовий» (лише вперед — пізніші етапи не чіпаємо)
_BEFORE_READY = ("в роботі", "запуск")


def mark_arrived(ctx: Context, rec: dict, date: str, short: bool = False, progress: Progress = lambda m: None,
                 missing: str = "") -> List[str]:
    """Логіст: «Прийшло» / «Недовіз». Коли приїхала ОСТАННЯ позиція угоди — у CRM «Дата приходу»
    (дата приходу останньої) і етап «Продукт готовий» (для карток; у замовлень такого етапу немає).
    Недовіз: дата приходу НЕ ставиться — замовлення лишається серед очікуваних, у примітці — чого бракує."""
    if short:
        rec["status"] = "недовіз"
        rec.setdefault("shortages", []).append({"at": date, "by": ctx.user, "missing": missing})
        if missing:
            rec["note"] = (f"недовіз {date[8:10]}.{date[5:7]}: {missing}. " + (rec.get("note") or "")).strip()
        ctx.journal.save(rec, ctx.user, f"недовіз {date}" + (f": {missing}" if missing else ""))
        return _arrival_comment(ctx, rec, date, f"недовіз ({missing or 'частина не приїхала'})", progress)
    rec["arrival_date"] = date
    rec["status"] = "на приході"
    ctx.journal.save(rec, ctx.user, f"прийшло {date}")
    errors = _arrival_comment(ctx, rec, date, "прийшло", progress)
    if rec.get("deal_key") and ctx.crm and not short:
        others = [r for r in ctx.journal.for_deal(rec["deal_key"]) if (r.get("kind") or "obratka") != "stock"]
        if all(r.get("arrival_date") for r in others):
            try:
                progress("Усе по угоді приїхало — ставлю дату приходу в KeyCRM…")
                deal = ctx.deals.refresh_one(ctx.crm, rec["deal_key"])
                fm = _fmap(deal)
                ctx.crm.set_fields(deal["kind"], deal["id"], {fm["arrival_date"]: max(r["arrival_date"] for r in others)})
                status = (deal.get("status") or "").lower()
                if deal["kind"] == "card" and any(s in status for s in _BEFORE_READY):
                    sid = ctx.deals.status_id(deal, "Продукт готовий")
                    if sid is None:
                        errors.append(f"У воронці «{deal['pipeline']}» немає етапу «Продукт готовий».")
                    else:
                        progress("Переводжу угоду на «Продукт готовий»…")
                        ctx.crm.set_status(deal["kind"], deal["id"], sid)
            except CrmError as e:
                errors.append(str(e))
    return errors
