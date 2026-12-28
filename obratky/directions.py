"""Воронка угоди для запуску й бухгалтерії (Р Вікна, Р скло, Опт двері мет…) і хто з постачання що запускає.

Воронки CRM здебільшого збігаються з воронками постачання, але три спільні («Р. ПВХ, двері металеві та ворота»,
«Опт вікна і двері», «Опт ІНШЕ») діляться на кілька. Там воронку обирає постачання (зберігається в стані
угоди в журналі — однаково на всіх ПК); для решти вона підставляється відразу, але її можна змінити
(наприклад, «Замовлення» інколи — «Р Вікна», а не «Р скло»).

Розподіл «хто що запускає» — у папці журналу (team.json), щоб був спільним для всіх ПК.
"""
import json
import os
from collections import Counter
from typing import Dict, List, Optional, Tuple

# перелік від постачання (18.11.2026) — назви як у звітах
VORONKY = ["Р Вікна", "Р Міжкімнатка", "Р скло", "Р ворота", "Р двері мет", "Р Сонцезахист",
           "Опт Вікна", "Опт міжкімнатка", "Опт скло", "Опт ворота", "Опт двері мет", "Опт Сонцезахист",
           "Доп. Продажи", "Прозоро", "Рекламація", "Регулювання"]
DIRECTIONS = VORONKY          # стара назва — для сумісності
ALL = "усе"

# воронка CRM → воронки постачання (перша — за замовчуванням, якщо вибір не обов’язковий)
PIPELINE_VORONKY = {
    "Р. ПВХ, двері металеві та ворота": ["Р Вікна", "Р ворота", "Р двері мет"],
    "Р. Міжкімнатні": ["Р Міжкімнатка"],
    "Р. Скло": ["Р скло"],
    "Замовлення": ["Р скло", "Р Вікна"],
    "Р. Сонцезахист": ["Р Сонцезахист"],
    "Опт вікна і двері": ["Опт Вікна", "Опт ворота", "Опт двері мет"],
    "Опт ІНШЕ": ["Опт міжкімнатка", "Опт скло", "Опт ворота", "Опт Сонцезахист"],
    "Допродаж (інше, москітні сітки)": ["Доп. Продажи"],
    "Прозоро": ["Прозоро"],
    "Рекламації": ["Рекламація"],
    "Регулювання": ["Регулювання"],
    "Соц. мережі ПВХ": ["Р Вікна"],
    "Соц.мережі скло": ["Р скло"],
}
# спільні воронки CRM, де постачання обов’язково обирає воронку
SHARED_PIPELINES = {"Р. ПВХ, двері металеві та ворота", "Опт вікна і двері", "Опт ІНШЕ"}

# вид товару (для здогадки) → воронка в роздробі / опті
KIND_VORONKA = {
    "вікна": ("Р Вікна", "Опт Вікна"), "двері": ("Р двері мет", "Опт двері мет"), "ворота": ("Р ворота", "Опт ворота"),
    "скло": ("Р скло", "Опт скло"), "міжкімнатка": ("Р Міжкімнатка", "Опт міжкімнатка"),
    "сонцезахист": ("Р Сонцезахист", "Опт Сонцезахист"),
}
# старі значення «напрямку» (версія 0.2.0) → вид товару
OLD_DIRECTION = {"ПВХ": "вікна", "Двері металеві": "двері", "Ворота": "ворота", "Скло": "скло",
                 "Міжкімнатка": "міжкімнатка", "Сонцезахист": "сонцезахист"}

# значення поля CRM «Тип продукції» → вид товару
CRM_TYPE = {
    "пвх": "вікна", "двері металеві": "двері", "ворота": "ворота", "скло": "скло", "міжкімнатка": "міжкімнатка",
    "сонцезахист": "сонцезахист", "душова": "скло", "тераса": "скло", "перила": "скло", "скло інше": "скло",
    "скляні двері": "скло", "міжкімнатна перегородка": "скло", "дашки": "скло",
}
# тип товару в обратці → вид товару (лише однозначні)
PRODUCT_TYPE = {
    "ПВХ": "вікна", "Двері ПВХ": "вікна", "Двері метал": "двері", "Двері МК": "міжкімнатка", "Скло": "скло",
    "Рулонка": "сонцезахист", "Жалюзі": "сонцезахист", "Автоматика": "ворота",
}
# слова в назві угоди → вид товару (порядок важливий: «скляні двері» — скло, «міжкімнатні двері» — міжкімнатка)
TITLE_WORDS: List[Tuple[Tuple[str, ...], str]] = [
    (("міжкімнат",), "міжкімнатка"),
    (("скл", "душ", "перил", "терас", "дашок", "дашк", "перегород"), "скло"),
    (("ворот",), "ворота"),
    (("вікн", "вікон", "пвх", "балкон", "лоджі"), "вікна"),
    (("двер",), "двері"),
    (("жалюз", "ролет", "рулон", "маркіз"), "сонцезахист"),
]

_SKLO_MIZH = ["Р скло", "Р Міжкімнатка", "Опт скло", "Опт міжкімнатка"]
DEFAULT_TEAM = {
    "Валерія": list(_SKLO_MIZH),
    "Катерина Д.": [v for v in VORONKY if v not in _SKLO_MIZH],
    "Тетяна Б.": [ALL],
    "Марія Д.": [ALL],
}


def _wholesale(deal: dict) -> bool:
    return (deal.get("pipeline") or "").lower().startswith("опт")


def _voronka_of_kind(kind: str, deal: dict, allowed: Optional[List[str]]) -> Optional[str]:
    pair = KIND_VORONKA.get(kind)
    if not pair:
        return None
    v = pair[1] if _wholesale(deal) else pair[0]
    if allowed and v not in allowed:
        alt = [x for x in pair if x in allowed]
        return alt[0] if alt else None
    return v


def normalize(value: Optional[str], deal: dict) -> Optional[str]:
    """Стара назва напрямку (0.2.0: «ПВХ», «Скло»…) → воронка з переліку."""
    if not value or value in VORONKY:
        return value
    return _voronka_of_kind(OLD_DIRECTION.get(value, ""), deal, None) or value


def allowed_for(deal: dict) -> List[str]:
    return PIPELINE_VORONKY.get(deal.get("pipeline") or "", [])


def choices_for(deal: dict) -> List[str]:
    """Список для вибору: спершу воронки цієї воронки CRM, далі решта."""
    first = allowed_for(deal)
    return first + [v for v in VORONKY if v not in first]


def needs_choice(deal: dict) -> bool:
    """Менеджер запуску воронку не обирає (рішення постачання 18.11): усе визначається автоматично."""
    return False


# якщо в спільній воронці нічого не підказує вид товару — що ставити (Опт ІНШЕ лишається без воронки)
SHARED_FALLBACK = {"Р. ПВХ, двері металеві та ворота": "Р Вікна", "Опт вікна і двері": "Опт Вікна"}


def guess(deal: dict, records: List[dict] = ()) -> Tuple[Optional[str], str]:
    """Воронка для спільних воронок CRM. «Опт ІНШЕ» — за полем CRM «Тип продукції» (як автоматизація
    задач у CRM: міжкімнатка/скло — Валерії, решта — Катерині). → (воронка або None, звідки)."""
    allowed = allowed_for(deal) or None
    pt = (deal.get("fields") or {}).get("product_type")
    for v in (pt if isinstance(pt, list) else ([pt] if pt else [])):
        r = _voronka_of_kind(CRM_TYPE.get(str(v).strip().lower(), ""), deal, None)   # полю CRM довіряємо
        if r:
            return r, "поле CRM «Тип продукції»"
    kinds = Counter(PRODUCT_TYPE[r["product_type"]] for r in records if r.get("product_type") in PRODUCT_TYPE)
    for kind, _ in kinds.most_common():
        r = _voronka_of_kind(kind, deal, allowed)
        if r:
            return r, "типи товару в обратках"
    title = (deal.get("title") or "").lower()
    for words, kind in TITLE_WORDS:
        if any(w in title for w in words):
            r = _voronka_of_kind(kind, deal, allowed)
            if r:
                return r, "назва угоди"
    return None, ""


def of_deal(deal: dict, state: dict, records: List[dict] = ()) -> Tuple[Optional[str], bool, str]:
    """→ (воронка для запуску, визначена остаточно?, пояснення).
    Обрана людиною — остаточна; для звичайних воронок CRM — відразу з воронки (змінити можна);
    для спільних — лише здогадка, поки постачання не обере."""
    if state.get("direction"):
        return normalize(state["direction"], deal), True, f"змінила {state.get('direction_by') or '?'}"
    pipeline = deal.get("pipeline") or ""
    allowed = allowed_for(deal)
    if allowed and pipeline not in SHARED_PIPELINES:
        return allowed[0], True, "з воронки CRM"
    d, how = guess(deal, records)
    if d:
        return d, True, how
    if pipeline in SHARED_FALLBACK:
        return SHARED_FALLBACK[pipeline], True, "основна воронка"
    return None, False, ""


def of_state(state: dict) -> str:
    """Воронка для реєстру бухгалтерії зі стану угоди (обрана → на момент «запущено все» → воронка CRM)."""
    pseudo = {"pipeline": state.get("pipeline") or ""}
    v = normalize(state.get("direction") or state.get("direction_at_launch"), pseudo)
    if not v:
        allowed = allowed_for(pseudo)
        p = state.get("pipeline") or ""
        v = (allowed[0] if allowed and p not in SHARED_PIPELINES else SHARED_FALLBACK.get(p)) or p
    return v


def is_glass(voronka: Optional[str]) -> bool:
    return bool(voronka) and "скло" in voronka.lower()


def label(direction: Optional[str], confirmed: bool) -> str:
    if not direction:
        return "—"
    return direction if confirmed else direction + " ?"


# ---------- хто що запускає ----------
def team_path(journal_folder: str) -> str:
    return os.path.join(journal_folder, "team.json")


def _migrate(values: List[str]) -> List[str]:
    """Розподіл, збережений у 0.2.0 за старими напрямками, → нові воронки."""
    out = []
    for v in values:
        if v == ALL or v in VORONKY:
            out.append(v)
        elif v in OLD_DIRECTION:
            out += list(KIND_VORONKA[OLD_DIRECTION[v]])
        else:   # «Інше», «Москітні сітки», «Відливи», «Склопакети»
            out += ["Доп. Продажи"]
    return list(dict.fromkeys(out))


def load_team(journal_folder: str) -> Dict[str, List[str]]:
    try:
        with open(team_path(journal_folder), encoding="utf-8") as f:
            data = json.load(f)
        if isinstance(data, dict) and data:
            return {k: _migrate(list(v)) for k, v in data.items()}
    except (OSError, ValueError):
        pass
    return {k: list(v) for k, v in DEFAULT_TEAM.items()}


def save_team(journal_folder: str, team: Dict[str, List[str]]) -> None:
    path = team_path(journal_folder)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(team, f, ensure_ascii=False, indent=1)
    from .folder_cache import replace_retry   # Google Диск на мить тримає файл
    replace_retry(tmp, path)


def mine(team: Dict[str, List[str]], user: str) -> Optional[List[str]]:
    """Воронки людини; None — бачить усе (керівник, логіст або людину не налаштовано)."""
    dirs = team.get(user)
    if not dirs or ALL in dirs:
        return None
    return dirs


def visible(direction: Optional[str], my_dirs: Optional[List[str]]) -> bool:
    """Угоду без воронки бачать усі — хтось має її обрати."""
    return my_dirs is None or direction is None or direction in my_dirs
