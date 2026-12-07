"""Ієрархія доменних винятків магазину CORPUS TERRAE для HTTP-відповідей."""


class StoreError(Exception):
    """Базова бізнес-помилка магазину (HTTP 400 Bad Request)."""

    status_code: int = 400

    def __init__(self, message: str, status_code: int | None = None) -> None:
        """Зберегти зрозуміле повідомлення помилки та HTTP-статус."""
        self.message = message
        if status_code is not None:
            self.status_code = status_code
        super().__init__(message)


class UnauthorizedError(StoreError):
    """Помилка автентифікації: відсутній або недійсний JWT (HTTP 401)."""

    status_code: int = 401


class ForbiddenError(StoreError):
    """Помилка авторизації: недостатньо прав доступу (HTTP 403)."""

    status_code: int = 403


class NotFoundError(StoreError):
    """Помилка пошуку: товар, варіант або замовлення не знайдено (HTTP 404)."""

    status_code: int = 404


class ConflictError(StoreError):
    """Конфлікт стану: дублікат email, брак залишку чи змінений статус (HTTP 409)."""

    status_code: int = 409


class TooManyRequestsError(StoreError):
    """Тимчасове блокування через перевищення ліміту спроб входу (HTTP 429)."""

    status_code: int = 429
