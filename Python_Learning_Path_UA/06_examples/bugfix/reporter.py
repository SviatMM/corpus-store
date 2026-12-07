"""Навчальний чужий модуль. Перевір вимогу з README, перш ніж змінювати код."""


def eligible_ids(records, minimum):
    result = []
    for record in records:
        if record["active"] and record["amount_uah"] > minimum:
            result.append(record["id"])
    return result
