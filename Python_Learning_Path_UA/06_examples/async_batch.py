"""G07: локальна симуляція очікування, не мережевий benchmark."""

import asyncio


async def run_batch(
    names: list[str],
    limit: int = 2,
    fail_on: str | None = None,
    stats: dict[str, int] | None = None,
) -> dict:
    if type(limit) is not int or limit < 1:
        raise ValueError("limit має бути додатним цілим")
    if not isinstance(names, list) or any(not isinstance(name, str) for name in names):
        raise ValueError("Очікується список текстових назв")
    if stats is None:
        stats = {}
    # Явний навчальний побічний ефект: словник потрібний для перевірки очищення.
    stats.update(active=0, peak=0)
    semaphore = asyncio.Semaphore(limit)

    async def work(name: str) -> str:
        async with semaphore:
            stats["active"] += 1
            stats["peak"] = max(stats["peak"], stats["active"])
            try:
                await asyncio.sleep(0)
                if name == fail_on:
                    raise ValueError("Змодельована помилка елемента")
                await asyncio.sleep(0)
                return name.upper()
            finally:
                stats["active"] -= 1

    async with asyncio.TaskGroup() as group:
        tasks = [group.create_task(work(name)) for name in names]
    return {"results": [task.result() for task in tasks], "peak": stats["peak"]}


if __name__ == "__main__":
    print(asyncio.run(run_batch(["a", "b", "c", "d"], limit=2)))
