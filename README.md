# RateWatch API
<<<<<<< Updated upstream
Виконав: Соломчак Петро Володимирович, група КІСК-11
Курси валют Національного банку України та персональний список відстеження («повідомити, коли курс USD стане вищим за 45 ₴»).
=======

Курси валют Національного банку України, статистика й графік динаміки, персональний список відстеження («повідомити, коли курс USD стане вищим за 45 ₴») та портфель валют з оцінкою в гривнях.
>>>>>>> Stashed changes

- API: https://api.petro-solomchak.politechlinux.webuniverseua.com
- Інтерфейс: https://petro-solomchak.politechlinux.webuniverseua.com/ratewatch/
- Документація Swagger: `/docs`

Усі запити, крім службових, потребують заголовок `X-API-Key`. Без ключа або з хибним ключем відповідь `401`. Понад 30 запитів за хвилину з одного ключа дають `429` із заголовком `Retry-After`. Кожна відповідь містить `X-RateLimit-Limit` і `X-RateLimit-Remaining`.

## Ендпоінти

| Метод | Шлях | Опис |
|---|---|---|
| GET | `/rates` | усі офіційні курси НБУ |
| GET | `/rates/{code}` | курс однієї валюти |
| GET | `/rates/{code}/history?days=7` | історія курсу за N днів (1–365) |
| GET | `/rates/{code}/stats?days=30&vs=EUR` | мін, макс, середнє, зміна, тренд і ряд для графіка; `vs` дає курс пари валют (за замовчуванням UAH) |
| GET | `/convert?from=USD&to=EUR&amount=100` | конвертація |
| GET | `/convert/multi?from=USD&to=EUR,PLN,GBP&amount=100` | конвертація одразу в кілька валют |
| GET | `/watchlist` | мій список відстеження |
| POST | `/watchlist` | додати запис |
| GET | `/watchlist/{id}` | один запис |
| PUT | `/watchlist/{id}` | оновити запис |
| DELETE | `/watchlist/{id}` | видалити запис |
| GET | `/watchlist/{id}/status` | чи досягнуто цільового курсу |
| GET | `/alerts` | усі записи списку, де ціль уже досягнуто |
| GET | `/portfolio` | мій портфель |
| PUT | `/portfolio/{code}` | встановити суму валюти (`{"amount": 100}`), створює або оновлює |
| DELETE | `/portfolio/{code}` | прибрати валюту з портфеля |
| GET | `/portfolio/value` | вартість портфеля в гривнях і частка кожної валюти |
| GET | `/me` | використання та залишок ліміту мого ключа |
| GET | `/me/usage` | мої запити за 24 години за ендпоінтами |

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
