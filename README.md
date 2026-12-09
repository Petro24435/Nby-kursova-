# RateWatch API
Виконав: Соломчак Петро Володимирович, група КІСК-11
Курси валют Національного банку України та персональний список відстеження («повідомити, коли курс USD стане вищим за 45 ₴»).

- API: https://api.petro-solomchak.politechlinux.webuniverseua.com
- Інтерфейс: https://petro-solomchak.politechlinux.webuniverseua.com/ratewatch/
- Документація Swagger: `/docs`

Усі запити, крім службових, потребують заголовок `X-API-Key`. Без ключа або з хибним ключем відповідь `401`. Понад 30 запитів за хвилину з одного ключа дають `429` із заголовком `Retry-After`.

## Ендпоінти

| Метод | Шлях | Опис |
|---|---|---|
| GET | `/rates` | усі офіційні курси НБУ |
| GET | `/rates/{code}` | курс однієї валюти |
| GET | `/rates/{code}/history?days=7` | історія курсу за N днів (1–31) |
| GET | `/convert?from=USD&to=EUR&amount=100` | конвертація |
| GET | `/watchlist` | мій список відстеження |
| POST | `/watchlist` | додати запис |
| GET | `/watchlist/{id}` | один запис |
| PUT | `/watchlist/{id}` | оновити запис |
| DELETE | `/watchlist/{id}` | видалити запис |
| GET | `/watchlist/{id}/status` | чи досягнуто цільового курсу |
| GET | `/me` | використання та залишок ліміту мого ключа |

Службові (без ключа): `GET /version`, `GET /health`, `GET /endpoints`, `GET /docs`.

Тіло для `POST` і `PUT /watchlist`: `{"code": "USD", "target": 45, "direction": "above", "note": "..."}`.

## Локальний запуск

```bash
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
.venv/bin/python manage_keys.py create dev
.venv/bin/uvicorn app.main:app --port 8001
.venv/bin/python -m pytest -q
```

## Керування ключами і журналом

```bash
.venv/bin/python manage_keys.py create <ім'я>
.venv/bin/python manage_keys.py list
.venv/bin/python manage_keys.py revoke <ім'я>
.venv/bin/python manage_keys.py log 20
```

## Структура

- `app/main.py`: ендпоінти, службові маршрути, логування, CORS
- `app/security.py`: перевірка ключа і rate limit
- `app/nbu.py`: запити до НБУ з кешем
- `app/db.py`: SQLite і схема
- `manage_keys.py`: створення ключів, перегляд журналу
- `web/index.html`: інтерфейс
- `deploy/coursework.service`: unit для systemd
- `tests/`: автотести
