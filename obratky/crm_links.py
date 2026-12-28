"""Посилання «в CRM»: відкрити угоду чи замовлення KeyCRM у браузері.

Адреса кабінету KeyCRM у кожної фірми своя, тому формат посилання програма бере з прикладу:
один раз вставте посилання на будь-яку угоду (і, якщо треба, на будь-яке замовлення) з браузера.
Номер у ньому замінюється на {id}. Зберігається в папці журналу (crm_links.json) — спільно для всіх ПК.
"""
import json
import os
import re
from typing import Optional

FILE = "crm_links.json"


def _path(journal_folder: str) -> str:
    return os.path.join(journal_folder, FILE)


def load(journal_folder: str) -> dict:
    try:
        with open(_path(journal_folder), encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return {}


def save(journal_folder: str, data: dict) -> None:
    p = _path(journal_folder)
    tmp = p + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=1)
    from .folder_cache import replace_retry   # Google Диск на мить тримає файл
    replace_retry(tmp, p)


def template_from_example(url: str) -> Optional[str]:
    """«https://aneta.keycrm.app/app/leads/view/46492?x=1» → «https://aneta.keycrm.app/app/leads/view/{id}».
    Номер угоди — останнє число в адресі."""
    url = (url or "").strip()
    if not re.match(r"https?://", url):
        return None
    base = url.split("#")[0]
    path = base.split("?")[0]
    nums = list(re.finditer(r"(?<![\w.])(\d{2,})(?![\w.])", path))
    if not nums:
        return None
    m = nums[-1]
    tpl = path[:m.start()] + "{id}" + path[m.end():]
    # посилання з номером воронки (…/pipelines/3/…) — воронку теж підставляємо з угоди
    return re.sub(r"(/pipelines?/)\d+(?=/)", r"\1{pipeline}", tpl)


def kind_of(url: str) -> str:
    """З якого розділу посилання: замовлення чи угода (воронки)."""
    return "order" if re.search(r"/orders?\b", url or "") else "card"


def url_for(journal_folder: str, deal_key: str, pipeline_id=None) -> Optional[str]:
    """Посилання на угоду «card:46492» / замовлення «order:1923» або None, якщо формат ще не задано."""
    if not deal_key or ":" not in deal_key:
        return None
    kind, did = deal_key.split(":", 1)
    tpl = load(journal_folder).get(kind)
    if not tpl:
        return None
    if "{pipeline}" in tpl:
        if not pipeline_id:
            return None
        tpl = tpl.replace("{pipeline}", str(pipeline_id))
    return tpl.replace("{id}", did)
