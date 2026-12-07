"""Зовнішнє джерело даних: відкрите API Національного банку України."""
import time
from datetime import date, timedelta

import httpx

CURRENT_URL = "https://bank.gov.ua/NBUStatService/v1/statdirectory/exchange?json"
RANGE_URL = "https://bank.gov.ua/NBU_Exchange/exchange_site"
TTL = 600  # скільки секунд вважаємо відповідь свіжою

_cache = {}  # url -> (час, дані)


class ExternalUnavailable(Exception):
    """НБУ недоступний і в кеші нічого немає."""


def _get(url, ttl=TTL):
    """Повертає (дані, застарілі?). Якщо НБУ не відповідає, віддає кеш."""
    now = time.time()
    hit = _cache.get(url)
    if hit and now - hit[0] < ttl:
        return hit[1], False
    try:
        r = httpx.get(url, timeout=8)
        r.raise_for_status()
        data = r.json()
    except (httpx.HTTPError, ValueError):
        if hit:
            return hit[1], True      # віддаємо старі дані, але позначаємо це
        raise ExternalUnavailable()
    _cache[url] = (now, data)
    return data, False


def _norm(item):
    return {
        "code": item["cc"],
        "name": item["txt"],
        "rate": item["rate"],
        "date": item["exchangedate"],
    }


def current_rates():
    data, stale = _get(CURRENT_URL)
    return [_norm(i) for i in data], stale


def history(code, days):
    end = date.today()
    start = end - timedelta(days=days)
    url = (
        f"{RANGE_URL}?start={start:%Y%m%d}&end={end:%Y%m%d}"
        f"&valcode={code.lower()}&sort=exchangedate&order=desc&json"
    )
    data, stale = _get(url)
    return [_norm(i) for i in data], stale
