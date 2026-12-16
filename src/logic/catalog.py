"""Пошук, нормалізація фасетів кольору й ранжування моделей колекції."""

_COLOR_CANONICAL_BY_ALIAS: dict[str, str] = {
    "ash / rust": "Попіл / Іржа",
    "basalt / charcoal": "Базальт / Графіт",
    "basalt / moss olive": "Базальт / Болотний Мох",
    "basalt / rust": "Базальт / Іржа",
    "basalt black": "Чорний Базальт",
    "basalt matte": "Матовий Базальт",
    "bone / ash": "Кістка / Попіл",
    "bone / basalt": "Кістка / Базальт",
    "chalk / bone": "Крейда / Кістка",
    "chalk white": "Крейдяний Білий",
    "charcoal": "Вугільний Графіт",
    "charcoal / basalt": "Базальт / Графіт",
    "ice ash": "Крижаний Попіл",
    "moss / ash": "Болотний Мох / Попіл",
    "moss olive": "Болотний Мох",
    "obsidian": "Темний Обсидіан",
    "smoked mirror": "Димчасте Дзеркало",
}

_COLOR_ALIASES_BY_CANONICAL: dict[str, tuple[str, ...]] = {}
for _alias, _canonical in _COLOR_CANONICAL_BY_ALIAS.items():
    _key = _canonical.casefold()
    _existing = _COLOR_ALIASES_BY_CANONICAL.get(_key, (_key,))
    if _alias not in _existing:
        _COLOR_ALIASES_BY_CANONICAL[_key] = (*_existing, _alias)


def normalize_catalog_color(color: str) -> str:
    """Привести сиру назву кольору з БД до канонічної української мітки фасета."""
    # 1. Прибираємо зайві пробіли та перевіряємо мапу двомовних аліасів
    clean = " ".join(color.strip().split())
    if not clean:
        return ""
    return _COLOR_CANONICAL_BY_ALIAS.get(clean.casefold(), clean)


def expand_color_filter_values(color: str) -> list[str]:
    """Повернути еквівалентні значення кольору в нижньому регістрі для SQL-фільтра."""
    # 1. Визначаємо канонічну назву для запиту (працює і для UK, і для EN-аліасів)
    clean = " ".join(color.strip().split())
    if not clean:
        return []
    canonical = normalize_catalog_color(clean)
    canonical_lower = canonical.casefold()

    # 2. Збираємо всі відомі аліаси групи без дублікатів (зберігаючи і вихідний запит)
    aliases = list(_COLOR_ALIASES_BY_CANONICAL.get(canonical_lower, (canonical_lower,)))
    raw_lower = clean.casefold()
    if raw_lower not in aliases:
        aliases.append(raw_lower)
    return aliases


def rank_search_results(products: list[dict], query: str) -> list[dict]:
    """Відсортувати моделі одягу та взуття за релевантністю й наявністю."""
    # 1. Очищуємо пошуковий рядок від пробілів і зводимо до малих літер
    clean_query = query.strip().lower()

    # 2. Рахуємо бал релевантності для кожної моделі та її SKU-варіантів
    def relevance_score(product: dict) -> tuple[int, int, float]:
        name = product["name"].lower()
        brand = product["brand"].lower()
        category = product["category"].lower()
        variants = product.get("variants", [])
        in_stock = (
            1 if any(v.get("total_available_qty", 0) > 0 for v in variants) else 0
        )
        min_price = min((float(v["price"]) for v in variants), default=0.0)

        if not clean_query:
            return (in_stock, 0, -float(product["id"]))

        score = 0
        if name.startswith(clean_query):
            score += 100
        elif clean_query in name:
            score += 60
        if clean_query in brand:
            score += 40
        if clean_query in category:
            score += 25
        if any(
            clean_query in v["size"].lower()
            or clean_query in v["color"].lower()
            or clean_query in v["sku"].lower()
            for v in variants
        ):
            score += 35

        # Моделі з наявними розмірами (на складі або в магазинах) завжди зверху
        return (in_stock, score, -min_price)

    # 3. Повертаємо відсортований список моделей
    return sorted(products, key=relevance_score, reverse=True)
