"""Read-only reviews API, signed Telegram access and static Mini App host."""
import asyncio
import hashlib
import hmac
import json
import logging
import os
import sqlite3
import time
from collections import defaultdict, deque
from pathlib import Path
from urllib.parse import parse_qsl

from aiohttp import web

BASE = Path(__file__).resolve().parent
DB_PATH = (BASE / os.getenv("DB_PATH", "reviews.db")).resolve()
BOT_TOKEN = os.getenv("BOT_TOKEN", "").strip()
PORT = int(os.getenv("PORT", "8080"))
REQUIRE_TELEGRAM = True
logger = logging.getLogger("reviews-web")
requests_by_user = defaultdict(deque)


def telegram_identity(raw):
    """Return user ID when initData signature and freshness are valid."""
    if not BOT_TOKEN or not raw or len(raw) > 8192:
        return None
    try:
        pairs = parse_qsl(raw, keep_blank_values=True, strict_parsing=True)
        data = dict(pairs)
        if len(pairs) != len(data):
            return None
        signature = data.pop("hash", "")
        if len(signature) != 64:
            return None
        auth_date = int(data["auth_date"])
        if abs(time.time() - auth_date) > 3600:
            return None
        check_string = "\n".join(f"{key}={value}" for key, value in sorted(data.items()))
        key = hmac.new(b"WebAppData", BOT_TOKEN.encode(), hashlib.sha256).digest()
        expected = hmac.new(key, check_string.encode(), hashlib.sha256).hexdigest()
        if not hmac.compare_digest(expected, signature):
            return None
        user = json.loads(data.get("user", "{}"))
        user_id = user.get("id")
        return str(user_id) if isinstance(user_id, int) and user_id > 0 else None
    except (ValueError, KeyError, TypeError, AttributeError):
        return None


@web.middleware
async def protections(request, handler):
    if request.path.startswith("/api/"):
        user_id = telegram_identity(request.headers.get("X-Telegram-Init-Data", ""))
        if REQUIRE_TELEGRAM and not user_id:
            raise web.HTTPUnauthorized(text="Telegram authentication required")
        key = user_id or (request.remote or "unknown")
        q = requests_by_user[key]
        now = time.monotonic()
        while q and q[0] < now - 60:
            q.popleft()
        if len(q) >= 60:
            raise web.HTTPTooManyRequests(text="Request limit exceeded")
        q.append(now)
        # Opportunistic cleanup limits retention of idle user queues.
        if len(requests_by_user) > 3000:
            for k, v in list(requests_by_user.items()):
                if not v or v[-1] < now - 60:
                    requests_by_user.pop(k, None)
    try:
        response = await handler(request)
    except web.HTTPException as exc:
        response = exc
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["Referrer-Policy"] = "no-referrer"
    response.headers["Cache-Control"] = "no-store"
    response.headers["Content-Security-Policy"] = (
        "default-src 'self'; script-src 'self' https://telegram.org; "
        "style-src 'self'; img-src 'self' data:; connect-src 'self'; "
        "object-src 'none'; base-uri 'none'; frame-ancestors 'self' https://web.telegram.org https://*.telegram.org"
    )
    return response


async def reviews(request):
    def query():
        if not DB_PATH.exists():
            raise sqlite3.OperationalError("Database missing")
        with sqlite3.connect(DB_PATH.as_uri() + "?mode=ro", uri=True, timeout=5) as conn:
            rows = conn.execute(
                "SELECT id, seller, username, stars, info, price, date "
                "FROM reviews ORDER BY id DESC"
            ).fetchall()
        return [
            dict(id=rid, seller=s, username=u, stars=stars, info=info, price=price, date=date)
            for rid, s, u, stars, info, price, date in rows
            if s in ("zlyka", "park")
        ]
    try:
        data = await asyncio.to_thread(query)
    except sqlite3.Error:
        logger.exception("Could not read reviews")
        raise web.HTTPServiceUnavailable(text="Reviews unavailable")
    return web.json_response({"reviews": data})


async def home(request):
    return web.FileResponse(BASE / "web" / "index.html")


def make_app():
    app = web.Application(middlewares=[protections], client_max_size=16 * 1024)
    app.router.add_get("/", home)
    app.router.add_get("/api/reviews", reviews)
    app.router.add_static("/assets", BASE / "web", show_index=False)
    return app


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    if REQUIRE_TELEGRAM and not BOT_TOKEN:
        raise SystemExit("Set BOT_TOKEN environment variable first")
    web.run_app(make_app(), host="127.0.0.1", port=PORT)
