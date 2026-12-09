"""Автентифікація за ключем API і обмеження частоти запитів."""
import hashlib
import os
import threading
import time
from collections import defaultdict, deque

from fastapi import Header, HTTPException, Request, Response

from .db import db

RATE_LIMIT = int(os.environ.get("RATE_LIMIT", "30"))  # запитів на вікно
WINDOW = 60                                           # секунд

_hits = defaultdict(deque)   # id ключа -> часи останніх запитів
_lock = threading.Lock()


def hash_key(key):
    return hashlib.sha256(key.encode()).hexdigest()


def remaining(key_id):
    """Скільки запитів ще можна зробити в поточному вікні."""
    now = time.time()
    with _lock:
        q = _hits[key_id]
        while q and q[0] <= now - WINDOW:
            q.popleft()
        return max(0, RATE_LIMIT - len(q))


def require_key(request: Request, response: Response, x_api_key: str | None = Header(default=None)):
    """Залежність FastAPI: підключається до всіх неслужбових ендпоінтів."""
    if not x_api_key:
        raise HTTPException(401, "Потрібен ключ API в заголовку X-API-Key")

    with db() as c:
        row = c.execute(
            "SELECT id, name FROM api_keys WHERE key_hash = ?", (hash_key(x_api_key),)
        ).fetchone()
    if row is None:
        raise HTTPException(401, "Неправильний ключ API")

    # Запам'ятовуємо, хто звертається: це використає логування
    request.state.key_id = row["id"]
    request.state.key_name = row["name"]

    now = time.time()
    with _lock:
        q = _hits[row["id"]]
        while q and q[0] <= now - WINDOW:
            q.popleft()
        if len(q) >= RATE_LIMIT:
            retry = int(WINDOW - (now - q[0])) + 1
            raise HTTPException(
                429,
                f"Перевищено ліміт: {RATE_LIMIT} запитів за {WINDOW} с",
                headers={"Retry-After": str(retry)},
            )
        q.append(now)
        left = RATE_LIMIT - len(q)

    # Клієнт бачить свій залишок у кожній відповіді
    response.headers["X-RateLimit-Limit"] = str(RATE_LIMIT)
    response.headers["X-RateLimit-Remaining"] = str(left)

    return {"id": row["id"], "name": row["name"]}
