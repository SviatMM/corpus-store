"""Репозиторій користувачів, lockout, ротації refresh-токенів та адрес доставки."""

from datetime import UTC, datetime, timedelta

import psycopg

from core.exceptions import ConflictError, NotFoundError, UnauthorizedError
from db.connection import get_connection
from repositories.audit_repo import record_audit_log

_PUBLIC_USER_SELECT = """
    SELECT u.id, u.email, u.full_name, u.last_name, u.first_name, u.middle_name,
           u.phone, u.role, u.customer_tier, u.location_id,
           l.code AS location_code, l.name AS location_name, u.is_active
    FROM users u
    LEFT JOIN locations l ON l.id = u.location_id
"""

_ADDRESS_COLUMNS = """
    id, carrier, city, city_ref, branch_or_street, warehouse_ref, street_ref,
    building, apartment, recipient_name, recipient_last_name,
    recipient_first_name, recipient_middle_name, recipient_phone, is_default
"""


def format_public_user(row: dict) -> dict:
    """Сформувати публічний JSON-профіль користувача без секретних полів."""
    return {
        "id": row["id"],
        "email": row["email"],
        "full_name": row["full_name"],
        "last_name": row.get("last_name") or "",
        "first_name": row.get("first_name") or "",
        "middle_name": row.get("middle_name"),
        "phone": row.get("phone"),
        "role": row["role"],
        "customer_tier": row.get("customer_tier") or "standard",
        "location_id": row.get("location_id"),
        "location_code": row.get("location_code"),
        "location_name": row.get("location_name"),
        "is_active": bool(row.get("is_active", True)),
    }


def find_user_by_email(email: str) -> dict | None:
    """Знайти користувача в PostgreSQL за email разом із полями безпеки й локації."""
    # 1. Нормалізуємо email до нижнього регістру й шукаємо з JOIN локації
    clean_email = email.strip().lower()
    with get_connection() as conn, conn.cursor() as cur:
        cur.execute(
            """
            SELECT u.id, u.email, u.password_hash, u.full_name,
                   u.last_name, u.first_name, u.middle_name,
                   u.phone, u.role, u.customer_tier, u.location_id,
                   l.code AS location_code, l.name AS location_name,
                   u.is_active, u.failed_login_attempts, u.locked_until
            FROM users u
            LEFT JOIN locations l ON l.id = u.location_id
            WHERE LOWER(u.email) = %s
            """,
            (clean_email,),
        )
        return cur.fetchone()


def find_user_by_id(user_id: int) -> dict | None:
    """Знайти активного користувача за ID для перевірки JWT-сесії."""
    # 1. Завантажуємо активний профіль користувача з кодом і назвою простору
    with get_connection() as conn, conn.cursor() as cur:
        cur.execute(
            f"{_PUBLIC_USER_SELECT} WHERE u.id = %s AND u.is_active = TRUE",
            (user_id,),
        )
        row = cur.fetchone()
        return format_public_user(row) if row else None


def find_user_auth_by_id(user_id: int) -> dict | None:
    """Завантажити хеш пароля та роль активного користувача за ID."""
    with get_connection() as conn, conn.cursor() as cur:
        cur.execute(
            """
            SELECT id, email, password_hash, role, is_active
            FROM users
            WHERE id = %s AND is_active = TRUE
            """,
            (user_id,),
        )
        return cur.fetchone()


def update_user_profile(
    user_id: int,
    *,
    full_name: str,
    last_name: str,
    first_name: str,
    middle_name: str | None,
    phone: str | None,
) -> dict:
    """Оновити ПІБ та телефон поточного користувача й повернути публічний профіль."""
    # 1. Оновлюємо роздільне ПІБ, full_name та телефон у межах транзакції
    with get_connection() as conn, conn.transaction(), conn.cursor() as cur:
        cur.execute(
            """
            UPDATE users
            SET full_name = %s,
                last_name = %s,
                first_name = %s,
                middle_name = %s,
                phone = %s
            WHERE id = %s AND is_active = TRUE
            RETURNING id
            """,
            (
                full_name.strip(),
                last_name.strip(),
                first_name.strip(),
                (middle_name or "").strip() or None,
                (phone or "").strip() or None,
                user_id,
            ),
        )
        if cur.fetchone() is None:
            raise NotFoundError("Користувача не знайдено або акаунт деактивовано")

        # 2. Повертаємо свіжий публічний профіль разом із прив'язаною локацією
        cur.execute(f"{_PUBLIC_USER_SELECT} WHERE u.id = %s", (user_id,))
        row = cur.fetchone()
        return format_public_user(row)


def create_user(
    email: str,
    password_hash: str,
    full_name: str,
    phone: str | None = None,
    *,
    last_name: str = "",
    first_name: str = "",
    middle_name: str | None = None,
) -> dict:
    """Зберегти нового покупця в users з обробкою гонки UniqueViolation (409)."""
    clean_email = email.strip().lower()
    clean_phone = (phone or "").strip() or None
    try:
        with get_connection() as conn, conn.transaction(), conn.cursor() as cur:
            # 1. Перевіряємо наявність дубліката email без урахування регістру
            cur.execute("SELECT id FROM users WHERE LOWER(email) = %s", (clean_email,))
            if cur.fetchone() is not None:
                raise ConflictError("Користувач із таким email вже існує")

            # 2. Зберігаємо новий профіль покупця з роздільним ПІБ
            cur.execute(
                """
                INSERT INTO users (
                    email, password_hash, full_name, last_name, first_name,
                    middle_name, phone, role
                )
                VALUES (%s, %s, %s, %s, %s, %s, %s, 'customer')
                RETURNING id, email, full_name, last_name, first_name, middle_name,
                          phone, role, customer_tier, location_id, is_active
                """,
                (
                    clean_email,
                    password_hash,
                    full_name.strip() or "Покупець",
                    last_name.strip(),
                    first_name.strip(),
                    (middle_name or "").strip() or None,
                    clean_phone,
                ),
            )
            created = cur.fetchone()
            created["location_code"] = None
            created["location_name"] = None
            return format_public_user(created)
    except psycopg.errors.UniqueViolation as err:
        raise ConflictError("Користувач із таким email вже існує") from err


def record_failed_login(
    user_id: int,
    max_attempts: int = 5,
    lock_minutes: int = 15,
) -> dict:
    """Збільшити лічильник невдалих входів і заблокувати акаунт на 15 хв на 5 спробі."""
    # 1. Атомарно оновлюємо лічильник, скидаючи попередній прострочений lockout
    with get_connection() as conn, conn.transaction(), conn.cursor() as cur:
        cur.execute(
            """
            UPDATE users
            SET failed_login_attempts = CASE
                    WHEN locked_until IS NOT NULL AND locked_until <= now() THEN 1
                    ELSE failed_login_attempts + 1
                END,
                locked_until = CASE
                    WHEN (
                        CASE
                            WHEN locked_until IS NOT NULL AND locked_until <= now()
                                THEN 1
                            ELSE failed_login_attempts + 1
                        END
                    ) >= %s
                    THEN now() + make_interval(mins => %s)
                    ELSE NULL
                END
            WHERE id = %s
            RETURNING failed_login_attempts, locked_until
            """,
            (max_attempts, lock_minutes, user_id),
        )
        return cur.fetchone() or {"failed_login_attempts": 1, "locked_until": None}


def reset_login_failures(user_id: int) -> None:
    """Скинути лічильник невдалих спроб входу та блокування після успішного входу."""
    with get_connection() as conn, conn.cursor() as cur:
        cur.execute(
            """
            UPDATE users
            SET failed_login_attempts = 0, locked_until = NULL
            WHERE id = %s AND (failed_login_attempts > 0 OR locked_until IS NOT NULL)
            """,
            (user_id,),
        )


def update_user_password_hash(user_id: int, new_password_hash: str) -> None:
    """Оновити password_hash користувача після прозорого апгрейду PBKDF2 до 600k."""
    with get_connection() as conn, conn.transaction(), conn.cursor() as cur:
        cur.execute(
            "UPDATE users SET password_hash = %s WHERE id = %s",
            (new_password_hash, user_id),
        )


def update_user_password_with_audit(
    user_id: int,
    new_password_hash: str,
    *,
    actor_role: str | None = None,
) -> None:
    """Оновити password_hash користувача та зафіксувати подію в audit_logs."""
    # 1. Оновлюємо хеш пароля й записуємо аудит без збереження пароля чи хешу
    with get_connection() as conn, conn.transaction(), conn.cursor() as cur:
        cur.execute(
            """
            UPDATE users
            SET password_hash = %s
            WHERE id = %s AND is_active = TRUE
            RETURNING id
            """,
            (new_password_hash, user_id),
        )
        if cur.fetchone() is None:
            raise NotFoundError("Користувача не знайдено або акаунт деактивовано")
        record_audit_log(
            cur,
            actor_user_id=user_id,
            actor_role=actor_role,
            action="password_changed",
            entity_type="user",
            entity_id=user_id,
            after_state={"password_changed": True},
        )


def save_refresh_token(user_id: int, token_hash: str, ttl_seconds: int) -> dict:
    """Зберегти SHA-256 хеш Refresh-токена у таблицю refresh_tokens."""
    expires_at = datetime.now(UTC) + timedelta(seconds=ttl_seconds)
    with get_connection() as conn, conn.cursor() as cur:
        cur.execute(
            """
            INSERT INTO refresh_tokens (user_id, token_hash, expires_at)
            VALUES (%s, %s, %s)
            RETURNING id, expires_at
            """,
            (user_id, token_hash, expires_at),
        )
        row = cur.fetchone()
        row["expires_at"] = row["expires_at"].isoformat()
        return row


def rotate_refresh_token(
    old_token_hash: str,
    new_token_hash: str,
    ttl_seconds: int,
) -> dict:
    """Атомарно перевірити, відкликати старий Refresh-токен і записати новий."""
    new_expires_at = datetime.now(UTC) + timedelta(seconds=ttl_seconds)
    reuse_detected = False
    with get_connection() as conn, conn.transaction(), conn.cursor() as cur:
        # 1. Блокуємо запис старого токена через FOR UPDATE проти гонок ротації
        cur.execute(
            """
            SELECT id, user_id, expires_at, revoked_at
            FROM refresh_tokens
            WHERE token_hash = %s
            FOR UPDATE
            """,
            (old_token_hash,),
        )
        token_row = cur.fetchone()
        if token_row is None:
            raise UnauthorizedError("Refresh-токен недійсний")
        if token_row["revoked_at"] is not None:
            # 1a. Reuse Detection: компрометація токена → відкликаємо ВСІ сесії юзера
            cur.execute(
                """
                UPDATE refresh_tokens
                SET revoked_at = NOW()
                WHERE user_id = %s AND revoked_at IS NULL
                """,
                (token_row["user_id"],),
            )
            reuse_detected = True
        else:
            if token_row["expires_at"] <= datetime.now(UTC):
                raise UnauthorizedError(
                    "Термін дії Refresh-токена вийшов — увійдіть повторно"
                )

            # 2. Перевіряємо активність власника токена разом із даними локації
            cur.execute(
                f"{_PUBLIC_USER_SELECT} WHERE u.id = %s",
                (token_row["user_id"],),
            )
            user_row = cur.fetchone()
            if user_row is None or not user_row["is_active"]:
                raise UnauthorizedError(
                    "Користувача не знайдено або акаунт деактивовано"
                )

            # 3. Відкликаємо старий токен і зберігаємо хеш нового в одній транзакції
            cur.execute(
                "UPDATE refresh_tokens SET revoked_at = now() WHERE id = %s",
                (token_row["id"],),
            )
            cur.execute(
                """
                INSERT INTO refresh_tokens (user_id, token_hash, expires_at)
                VALUES (%s, %s, %s)
                """,
                (user_row["id"], new_token_hash, new_expires_at),
            )

            # 4. Повертаємо публічний профіль власника оновленої сесії
            return format_public_user(user_row)

    # 5. Транзакцію масового відкликання зафіксовано — повертаємо 401 Unauthorized
    if reuse_detected:
        raise UnauthorizedError(
            "Виявлено повторне використання Refresh-токена — "
            "усі активні сесії відкликано"
        )
    raise UnauthorizedError("Refresh-токен недійсний")


def revoke_refresh_token(token_hash: str) -> bool:
    """Відкликати Refresh-токен при виході з акаунта (revoked_at = now())."""
    with get_connection() as conn, conn.cursor() as cur:
        cur.execute(
            """
            UPDATE refresh_tokens
            SET revoked_at = now()
            WHERE token_hash = %s AND revoked_at IS NULL
            RETURNING id
            """,
            (token_hash,),
        )
        return cur.fetchone() is not None


def load_user_addresses(user_id: int) -> list[dict]:
    """Завантажити збережені відділення та структуровані адреси доставки покупця."""
    with get_connection() as conn, conn.cursor() as cur:
        cur.execute(
            f"""
            SELECT {_ADDRESS_COLUMNS}
            FROM addresses
            WHERE user_id = %s
            ORDER BY is_default DESC, id DESC
            """,
            (user_id,),
        )
        return cur.fetchall()


def add_user_address(
    user_id: int,
    carrier: str,
    city: str,
    branch_or_street: str,
    recipient_name: str,
    *,
    city_ref: str | None = None,
    warehouse_ref: str | None = None,
    street_ref: str | None = None,
    building: str | None = None,
    apartment: str | None = None,
    recipient_last_name: str = "",
    recipient_first_name: str = "",
    recipient_middle_name: str | None = None,
    recipient_phone: str = "",
    is_default: bool = True,
) -> dict:
    """Зберегти нову структуровану адресу доставки для покупця."""
    with get_connection() as conn, conn.transaction(), conn.cursor() as cur:
        # 1. Якщо адреса основна — знімаємо прапорець is_default з попередніх
        if is_default:
            cur.execute(
                "UPDATE addresses SET is_default = FALSE WHERE user_id = %s",
                (user_id,),
            )

        # 2. Зберігаємо нову адресу доставки з ref-полями й роздільним ПІБ отримувача
        cur.execute(
            f"""
            INSERT INTO addresses (
                user_id, carrier, city, city_ref, branch_or_street,
                warehouse_ref, street_ref, building, apartment,
                recipient_name, recipient_last_name, recipient_first_name,
                recipient_middle_name, recipient_phone, is_default
            )
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
            RETURNING {_ADDRESS_COLUMNS}
            """,
            (
                user_id,
                carrier.strip() or "NovaPoshta",
                city.strip(),
                (city_ref or "").strip() or None,
                branch_or_street.strip(),
                (warehouse_ref or "").strip() or None,
                (street_ref or "").strip() or None,
                (building or "").strip() or None,
                (apartment or "").strip() or None,
                recipient_name.strip(),
                recipient_last_name.strip(),
                recipient_first_name.strip(),
                (recipient_middle_name or "").strip() or None,
                (recipient_phone or "").strip(),
                is_default,
            ),
        )
        return cur.fetchone()


def delete_user_address(user_id: int, address_id: int) -> bool:
    """Видалити збережену адресу покупця із суворою перевіркою власника (IDOR)."""
    with get_connection() as conn, conn.transaction(), conn.cursor() as cur:
        # 1. Видаляємо адресу тільки якщо вона належить поточному користувачу
        cur.execute(
            """
            DELETE FROM addresses
            WHERE id = %s AND user_id = %s
            RETURNING id, is_default
            """,
            (address_id, user_id),
        )
        deleted = cur.fetchone()
        if deleted is None:
            raise NotFoundError("Адресу не знайдено або вона належить іншому покупцю")

        # 2. Якщо видалено основну адресу — призначаємо основною останню наявну
        if deleted["is_default"]:
            cur.execute(
                """
                UPDATE addresses
                SET is_default = TRUE
                WHERE id = (
                    SELECT id FROM addresses
                    WHERE user_id = %s
                    ORDER BY id DESC
                    LIMIT 1
                )
                """,
                (user_id,),
            )
        return True


def set_default_user_address(user_id: int, address_id: int) -> dict:
    """Позначити обрану адресу основною для покупця із перевіркою IDOR."""
    with get_connection() as conn, conn.transaction(), conn.cursor() as cur:
        # 1. Перевіряємо, що адреса дійсно належить поточному користувачу
        cur.execute(
            "SELECT id FROM addresses WHERE id = %s AND user_id = %s",
            (address_id, user_id),
        )
        if cur.fetchone() is None:
            raise NotFoundError("Адресу не знайдено або вона належить іншому покупцю")

        # 2. Оновлюємо прапорець is_default атомарно для всіх адрес користувача
        cur.execute(
            "UPDATE addresses SET is_default = (id = %s) WHERE user_id = %s",
            (address_id, user_id),
        )

        # 3. Повертаємо оновлений запис основної адреси
        cur.execute(
            f"SELECT {_ADDRESS_COLUMNS} FROM addresses WHERE id = %s AND user_id = %s",
            (address_id, user_id),
        )
        return cur.fetchone()
