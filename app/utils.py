"""Yordamchi funksiyalar: masofa, yuz solishtirish, Telegram initData tekshiruvi, vaqt."""
import hashlib
import hmac
import json
import math
import time
from datetime import datetime
from urllib.parse import parse_qsl

from . import config


# ---------- Masofa ----------
def haversine_m(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    """Ikki nuqta orasidagi masofa (metr)."""
    r = 6_371_000
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp = math.radians(lat2 - lat1)
    dl = math.radians(lon2 - lon1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * r * math.asin(math.sqrt(a))


def nearest_branch(lat: float, lon: float, branches) -> tuple[object | None, float]:
    best, best_d = None, float("inf")
    for b in branches:
        d = haversine_m(lat, lon, b["lat"], b["lon"])
        if d < best_d:
            best, best_d = b, d
    return best, best_d


# ---------- Yuz ----------
def face_distance(a: list[float], b: list[float]) -> float:
    return math.sqrt(sum((x - y) ** 2 for x, y in zip(a, b)))


def best_face_distance(probe: list[float], known: list[list[float]]) -> float:
    if not known:
        return float("inf")
    return min(face_distance(probe, k) for k in known)


def valid_descriptor(d) -> bool:
    return (
        isinstance(d, list)
        and len(d) == 128
        and all(isinstance(x, (int, float)) and math.isfinite(x) for x in d)
    )


# ---------- Telegram Mini App initData ----------
def validate_init_data(init_data: str, bot_token: str, max_age_sec: int = 3600) -> dict | None:
    """Telegram rasmiy algoritmi bo'yicha imzoni tekshiradi.
    To'g'ri bo'lsa user ma'lumotini (dict) qaytaradi, aks holda None."""
    if not init_data:
        return None
    try:
        pairs = dict(parse_qsl(init_data, keep_blank_values=True, strict_parsing=True))
    except ValueError:
        return None
    received_hash = pairs.pop("hash", None)
    if not received_hash:
        return None
    data_check_string = "\n".join(f"{k}={v}" for k, v in sorted(pairs.items()))
    secret_key = hmac.new(b"WebAppData", bot_token.encode(), hashlib.sha256).digest()
    calc_hash = hmac.new(secret_key, data_check_string.encode(), hashlib.sha256).hexdigest()
    if not hmac.compare_digest(calc_hash, received_hash):
        return None
    try:
        auth_date = int(pairs.get("auth_date", "0"))
    except ValueError:
        return None
    if time.time() - auth_date > max_age_sec:
        return None
    try:
        user = json.loads(pairs.get("user", "{}"))
    except json.JSONDecodeError:
        return None
    return user if user.get("id") else None


# ---------- Vaqt ----------
def now() -> datetime:
    return datetime.now(config.TZ)


def today_str() -> str:
    return now().strftime("%Y-%m-%d")
