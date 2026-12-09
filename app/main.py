"""RateWatch API: курси валют НБУ + персональний список відстеження."""
import os
import subprocess
from datetime import datetime, timedelta, timezone
from typing import Literal

from fastapi import APIRouter, Depends, FastAPI, HTTPException, Path, Query, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from fastapi.routing import APIRoute
from pydantic import BaseModel, Field
from starlette.concurrency import run_in_threadpool

from . import nbu
from .db import BASE_DIR, db, init_db
from .security import RATE_LIMIT, WINDOW, remaining, require_key

VERSION = "1.1.0"
ORIGIN = os.environ.get("WEB_ORIGIN", "https://petro-solomchak.politechlinux.webuniverseua.com")


def _git_commit():
    """Хеш коміту визначається автоматично з git, а не вписується вручну."""
    try:
        out = subprocess.run(
            ["git", "rev-parse", "--short", "HEAD"],
            cwd=BASE_DIR, capture_output=True, text=True, timeout=3,
        )
        return out.stdout.strip() or "unknown"
    except Exception:
        return "unknown"


GIT_COMMIT = _git_commit()  # читаємо один раз під час запуску

app = FastAPI(title="RateWatch API", version=VERSION,
              description="Курси валют НБУ, статистика, список відстеження і портфель. Ключ: заголовок X-API-Key.")
init_db()


def now_iso():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


# ---------- Логування і CORS ----------

def write_log(key_name, method, path, status):
    try:
        with db() as c:
            c.execute(
                "INSERT INTO request_log (ts, key_name, method, path, status) VALUES (?,?,?,?,?)",
                (now_iso(), key_name, method, path, status),
            )
    except Exception:
        pass  # збій логування не повинен ламати відповідь


@app.middleware("http")
async def log_requests(request: Request, call_next):
    response = await call_next(request)
    if request.method != "OPTIONS":
        key_name = getattr(request.state, "key_name", None)
        await run_in_threadpool(write_log, key_name, request.method, request.url.path, response.status_code)
    return response


app.add_middleware(  # додано останнім, тож спрацьовує першим (обробляє preflight)
    CORSMiddleware,
    allow_origins=[ORIGIN],
    allow_methods=["GET", "POST", "PUT", "DELETE", "OPTIONS"],
    allow_headers=["X-API-Key", "Content-Type"],
    expose_headers=["X-RateLimit-Limit", "X-RateLimit-Remaining", "Retry-After"],
)


@app.exception_handler(nbu.ExternalUnavailable)
async def nbu_down(request, exc):
    return JSONResponse(status_code=503, content={"detail": "Сервіс НБУ недоступний, а кешу ще немає"})


# ---------- Службові ендпоінти (без ключа) ----------

@app.get("/version", tags=["service"], summary="Версія застосунку і git-коміт")
def version():
    return {"version": VERSION, "git_commit": GIT_COMMIT}


@app.get("/health", tags=["service"], summary="Чи працює сервіс")
def health():
    return {"status": "ok"}


@app.get("/endpoints", tags=["service"], summary="Карта всіх ендпоінтів")
def endpoints():
    out = []
    for r in app.routes:
        if isinstance(r, APIRoute):
            for m in sorted(r.methods - {"HEAD"}):
                out.append({
                    "method": m,
                    "path": r.path,
                    "description": r.summary,
                    "auth": "service" not in (r.tags or []),
                })
    return {"swagger": "/docs", "endpoints": out}


# ---------- Основні ендпоінти (потрібен ключ) ----------

api = APIRouter(dependencies=[Depends(require_key)])


def rate_map():
    rates, stale = nbu.current_rates()
    m = {r["code"]: r for r in rates}
    return m, stale


def find_rate(code):
    m, stale = rate_map()
    code = code.upper()
    if code not in m:
        raise HTTPException(404, f"Валюту {code} не знайдено")
    return m[code], stale


@api.get("/rates", summary="Усі офіційні курси НБУ до гривні")
def rates():
    data, stale = nbu.current_rates()
    return {"stale": stale, "count": len(data), "rates": data}


@api.get("/rates/{code}", summary="Курс однієї валюти")
def one_rate(code: str):
    rate, stale = find_rate(code)
    return {"stale": stale, **rate}


@api.get("/rates/{code}/history", summary="Історія курсу за N днів")
def rate_history(code: str, days: int = Query(7, ge=1, le=365)):
    data, stale = nbu.history(code, days)
    if not data:
        raise HTTPException(404, f"Немає даних для {code.upper()}")
    return {"stale": stale, "code": code.upper(), "days": days, "history": data}


@api.get("/convert", summary="Конвертація між двома валютами")
def convert(from_: str = Query(alias="from", min_length=3, max_length=3),
            to: str = Query(min_length=3, max_length=3),
            amount: float = Query(gt=0)):
    m, stale = rate_map()
    m["UAH"] = {"code": "UAH", "rate": 1.0, "date": None}
    a, b = from_.upper(), to.upper()
    for c in (a, b):
        if c not in m:
            raise HTTPException(404, f"Валюту {c} не знайдено")
    result = amount * m[a]["rate"] / m[b]["rate"]
    return {"stale": stale, "from": a, "to": b, "amount": amount, "result": round(result, 4)}


class WatchIn(BaseModel):
    code: str = Field(pattern=r"^[A-Za-z]{3}$", description="Код валюти, наприклад USD")
    target: float = Field(gt=0, description="Цільовий курс у гривнях")
    direction: Literal["above", "below"] = "above"
    note: str = Field(default="", max_length=200)


def row_to_dict(r):
    return {k: r[k] for k in ("id", "code", "target", "direction", "note", "created_at")}


def get_item(item_id, owner_id):
    with db() as c:
        row = c.execute("SELECT * FROM watchlist WHERE id = ? AND owner_id = ?",
                        (item_id, owner_id)).fetchone()
    if row is None:
        raise HTTPException(404, "Запис не знайдено")
    return row


@api.get("/watchlist", summary="Мій список відстеження")
def list_watch(key=Depends(require_key)):
    with db() as c:
        rows = c.execute("SELECT * FROM watchlist WHERE owner_id = ? ORDER BY id", (key["id"],)).fetchall()
    return [row_to_dict(r) for r in rows]


@api.post("/watchlist", status_code=201, summary="Додати валюту до списку")
def add_watch(item: WatchIn, key=Depends(require_key)):
    with db() as c:
        cur = c.execute(
            "INSERT INTO watchlist (owner_id, code, target, direction, note, created_at) VALUES (?,?,?,?,?,?)",
            (key["id"], item.code.upper(), item.target, item.direction, item.note, now_iso()),
        )
        new_id = cur.lastrowid
    return row_to_dict(get_item(new_id, key["id"]))


@api.get("/watchlist/{item_id}", summary="Один запис списку")
def get_watch(item_id: int, key=Depends(require_key)):
    return row_to_dict(get_item(item_id, key["id"]))


@api.put("/watchlist/{item_id}", summary="Оновити запис списку")
def update_watch(item_id: int, item: WatchIn, key=Depends(require_key)):
    get_item(item_id, key["id"])
    with db() as c:
        c.execute("UPDATE watchlist SET code=?, target=?, direction=?, note=? WHERE id=?",
                  (item.code.upper(), item.target, item.direction, item.note, item_id))
    return row_to_dict(get_item(item_id, key["id"]))


@api.delete("/watchlist/{item_id}", summary="Видалити запис зі списку")
def delete_watch(item_id: int, key=Depends(require_key)):
    get_item(item_id, key["id"])
    with db() as c:
        c.execute("DELETE FROM watchlist WHERE id = ?", (item_id,))
    return {"deleted": item_id}


@api.get("/watchlist/{item_id}/status", summary="Чи досягнуто цільового курсу")
def watch_status(item_id: int, key=Depends(require_key)):
    item = get_item(item_id, key["id"])
    rate, stale = find_rate(item["code"])
    hit = rate["rate"] >= item["target"] if item["direction"] == "above" else rate["rate"] <= item["target"]
    return {"stale": stale, "code": item["code"], "current": rate["rate"],
            "target": item["target"], "direction": item["direction"], "reached": hit}


@api.get("/me", summary="Мій ключ: використання і ліміт")
def me(key=Depends(require_key)):
    with db() as c:
        total = c.execute("SELECT COUNT(*) FROM request_log WHERE key_name = ?", (key["name"],)).fetchone()[0]
    return {"key_name": key["name"], "total_requests": total,
            "rate_limit": RATE_LIMIT, "window_seconds": WINDOW, "remaining": remaining(key["id"])}


# ---------- Статистика, конвертація в кілька валют, сповіщення, портфель ----------

def chronological(data):
    """Сортує записи від найстарішого до найновішого (дата НБУ: дд.мм.рррр)."""
    try:
        return sorted(data, key=lambda d: datetime.strptime(d["date"], "%d.%m.%Y"))
    except (KeyError, ValueError):
        return list(reversed(data))


@api.get("/rates/{code}/stats", summary="Статистика курсу за N днів (до 365): мін, макс, середнє, зміна, тренд, ряд для графіка")
def rate_stats(code: str, days: int = Query(30, ge=2, le=365),
               vs: str = Query("UAH", min_length=3, max_length=3, description="Валюта, у якій виражаємо курс")):
    data, stale = nbu.history(code, days)
    series = chronological(data)
    vs = vs.upper()
    if vs != "UAH":
        # Пара валют: курс code/vs = (UAH за 1 code) / (UAH за 1 vs) у ті самі дати
        other, stale2 = nbu.history(vs, days)
        by_date = {d["date"]: d["rate"] for d in other}
        series = [{"date": d["date"], "rate": d["rate"] / by_date[d["date"]]}
                  for d in series if d["date"] in by_date]
        stale = stale or stale2
    if len(series) < 2:
        raise HTTPException(404, f"Замало даних для {code.upper()}/{vs}")
    rates = [d["rate"] for d in series]
    change = rates[-1] - rates[0]
    return {
        "stale": stale, "code": code.upper(), "vs": vs, "days": days, "points": len(rates),
        "latest": round(rates[-1], 6), "min": round(min(rates), 6), "max": round(max(rates), 6),
        "average": round(sum(rates) / len(rates), 6),
        "change": round(change, 6),
        "change_percent": round(change / rates[0] * 100, 3),
        "trend": "up" if change > 0 else "down" if change < 0 else "flat",
        "series": [{"date": d["date"], "rate": round(d["rate"], 6)} for d in series],
    }


@api.get("/convert/multi", summary="Конвертація однієї суми одразу у кілька валют")
def convert_multi(from_: str = Query(alias="from", min_length=3, max_length=3),
                  to: str = Query(description="Коди через кому: EUR,PLN,GBP"),
                  amount: float = Query(gt=0)):
    m, stale = rate_map()
    m["UAH"] = {"code": "UAH", "rate": 1.0, "date": None}
    src = from_.upper()
    targets = [t.strip().upper() for t in to.split(",") if t.strip()]
    if not targets or len(targets) > 10:
        raise HTTPException(422, "Вкажіть від 1 до 10 валют через кому")
    for c in [src] + targets:
        if c not in m:
            raise HTTPException(404, f"Валюту {c} не знайдено")
    results = {t: round(amount * m[src]["rate"] / m[t]["rate"], 4) for t in targets}
    return {"stale": stale, "from": src, "amount": amount, "results": results}


@api.get("/alerts", summary="Усі записи списку відстеження, де ціль уже досягнуто")
def alerts(key=Depends(require_key)):
    m, stale = rate_map()
    with db() as c:
        rows = c.execute("SELECT * FROM watchlist WHERE owner_id = ? ORDER BY id", (key["id"],)).fetchall()
    hits = []
    for r in rows:
        cur = m.get(r["code"])
        if cur is None:
            continue
        reached = cur["rate"] >= r["target"] if r["direction"] == "above" else cur["rate"] <= r["target"]
        if reached:
            hits.append({"id": r["id"], "code": r["code"], "current": cur["rate"],
                         "target": r["target"], "direction": r["direction"], "note": r["note"]})
    return {"stale": stale, "checked": len(rows), "count": len(hits), "alerts": hits}


class HoldingIn(BaseModel):
    amount: float = Field(gt=0, description="Скільки одиниць валюти у вас є")


CODE_PATH = Path(pattern=r"^[A-Za-z]{3}$", description="Код валюти, наприклад USD")


@api.get("/portfolio", summary="Мій портфель: валюти та суми")
def list_portfolio(key=Depends(require_key)):
    with db() as c:
        rows = c.execute("SELECT code, amount FROM holdings WHERE owner_id = ? ORDER BY code", (key["id"],)).fetchall()
    return [{"code": r["code"], "amount": r["amount"]} for r in rows]


@api.put("/portfolio/{code}", summary="Встановити суму валюти в портфелі (створює або оновлює)")
def set_holding(item: HoldingIn, code: str = CODE_PATH, key=Depends(require_key)):
    code = code.upper()
    if code != "UAH":
        find_rate(code)  # 404, якщо такої валюти немає
    with db() as c:
        c.execute(
            "INSERT INTO holdings (owner_id, code, amount) VALUES (?,?,?) "
            "ON CONFLICT(owner_id, code) DO UPDATE SET amount = excluded.amount",
            (key["id"], code, item.amount),
        )
    return {"code": code, "amount": item.amount}


@api.delete("/portfolio/{code}", summary="Прибрати валюту з портфеля")
def delete_holding(code: str = CODE_PATH, key=Depends(require_key)):
    with db() as c:
        n = c.execute("DELETE FROM holdings WHERE owner_id = ? AND code = ?",
                      (key["id"], code.upper())).rowcount
    if not n:
        raise HTTPException(404, "У портфелі немає такої валюти")
    return {"deleted": code.upper()}


@api.get("/portfolio/value", summary="Вартість портфеля в гривнях і частка кожної валюти")
def portfolio_value(key=Depends(require_key)):
    m, stale = rate_map()
    with db() as c:
        rows = c.execute("SELECT code, amount FROM holdings WHERE owner_id = ?", (key["id"],)).fetchall()
    items = []
    for r in rows:
        rate = 1.0 if r["code"] == "UAH" else m.get(r["code"], {}).get("rate")
        if rate is None:
            continue
        items.append({"code": r["code"], "amount": r["amount"], "rate": rate,
                      "value_uah": round(r["amount"] * rate, 2)})
    total = round(sum(i["value_uah"] for i in items), 2)
    for i in items:
        i["share_percent"] = round(i["value_uah"] / total * 100, 2) if total else 0
    items.sort(key=lambda i: i["value_uah"], reverse=True)
    return {"stale": stale, "total_uah": total, "items": items}


@api.get("/me/usage", summary="Мої запити за 24 години, згруповані за ендпоінтами")
def my_usage(key=Depends(require_key)):
    since = (datetime.now(timezone.utc) - timedelta(hours=24)).isoformat(timespec="seconds")
    with db() as c:
        rows = c.execute(
            "SELECT method, path, status, COUNT(*) AS n FROM request_log "
            "WHERE key_name = ? AND ts >= ? GROUP BY method, path, status ORDER BY n DESC LIMIT 50",
            (key["name"], since),
        ).fetchall()
    return {"since": since, "usage": [{"method": r["method"], "path": r["path"],
                                       "status": r["status"], "count": r["n"]} for r in rows]}


app.include_router(api)
