"""Пошук і ранжування моделей колекції з урахуванням залишків по точках."""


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
