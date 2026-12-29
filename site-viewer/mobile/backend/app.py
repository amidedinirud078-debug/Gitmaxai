#!/usr/bin/env python3
"""Install tracker and update API for the Safe Site Viewer app.

What it does:
- The app sends one random install ID (not a phone ID) on first start.
- A Telegram bot and a Telegram channel get a short notice for every new install.
- The admin can read the install list and send an update notice from the bot.
- The app reads the latest update notice from /api/updates.

Environment variables (set them in Render):
  TELEGRAM_BOT_TOKEN      token from BotFather
  ADMIN_CHAT_ID           your own numeric Telegram chat id
  TELEGRAM_CHANNEL_ID     channel username like @mysiteviewer, or its numeric id
  WEBHOOK_SECRET          any random text; Telegram must send the same value
  DB_PATH                 optional, default ./data/siteviewer.db
"""

from __future__ import annotations

import asyncio
import hashlib
import hmac
import json
import os
import sqlite3
import threading
import time
import urllib.parse
import urllib.request
from collections import defaultdict, deque
from pathlib import Path

from fastapi import FastAPI, Header, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field

BOT_TOKEN = os.environ.get("TELEGRAM_BOT_TOKEN", "").strip()
ADMIN_CHAT_ID = os.environ.get("ADMIN_CHAT_ID", "").strip()
CHANNEL_ID = os.environ.get("TELEGRAM_CHANNEL_ID", "").strip()
WEBHOOK_SECRET = os.environ.get("WEBHOOK_SECRET", "").strip()
DB_PATH = Path(os.environ.get("DB_PATH", "data/siteviewer.db"))

# Flood guards. One phone sends 2-3 calls on start; 10 per hour per address is plenty.
REGISTER_LIMIT_PER_HOUR = int(os.environ.get("REGISTER_LIMIT_PER_HOUR", "10") or 10)
NEW_INSTALLS_PER_HOUR = int(os.environ.get("NEW_INSTALLS_PER_HOUR", "30") or 30)
# Used to make a stable device code for every install ID.
DEVICE_SECRET = os.environ.get("DEVICE_SECRET", WEBHOOK_SECRET or "site-viewer-device")

DEFAULT_UPDATE = {
    "version": "1.0.0",
    "url": "",
    "message": "প্রথম ভার্সন প্রকাশিত হয়েছে।",
    "updated_at": 0,
}

app = FastAPI(title="Safe Site Viewer API", version="1.0.0")
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["GET", "POST"],
    allow_headers=["*"],
)


# ---------------------------------------------------------------- storage


def connect() -> sqlite3.Connection:
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn


def init_db() -> None:
    with connect() as conn:
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS installs (
                install_id TEXT PRIMARY KEY,
                app_version TEXT,
                device_model TEXT,
                android_version TEXT,
                source TEXT,
                first_seen INTEGER NOT NULL,
                last_seen INTEGER NOT NULL,
                seen_count INTEGER NOT NULL DEFAULT 1
            )
            """
        )
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS settings (
                key TEXT PRIMARY KEY,
                value TEXT NOT NULL
            )
            """
        )
        conn.commit()


def get_update() -> dict:
    with connect() as conn:
        row = conn.execute("SELECT value FROM settings WHERE key = 'update'").fetchone()
    if not row:
        return dict(DEFAULT_UPDATE)
    try:
        return json.loads(row["value"])
    except json.JSONDecodeError:
        return dict(DEFAULT_UPDATE)


def save_update(data: dict) -> dict:
    with connect() as conn:
        conn.execute(
            "INSERT INTO settings(key, value) VALUES('update', ?) "
            "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
            (json.dumps(data, ensure_ascii=False),),
        )
        conn.commit()
    return data


# ---------------------------------------------------------------- flood guard

_hits: dict[str, deque[float]] = defaultdict(deque)
_hits_lock = threading.Lock()


def allow(key: str, limit: int, window: int = 3600) -> bool:
    """True while the key did fewer than `limit` calls in the window."""
    if limit <= 0:
        return True
    now = time.time()
    with _hits_lock:
        bucket = _hits[key]
        while bucket and now - bucket[0] > window:
            bucket.popleft()
        if len(bucket) >= limit:
            return False
        bucket.append(now)
        if len(_hits) > 5000:  # keep the table small on a long running server
            for old in [k for k, v in _hits.items() if not v]:
                _hits.pop(old, None)
        return True


def client_address(request: Request) -> str:
    """The real caller address. Render puts it first in X-Forwarded-For."""
    forwarded = request.headers.get("x-forwarded-for", "")
    if forwarded:
        return forwarded.split(",")[0].strip()
    return request.client.host if request.client else "unknown"


def device_code(install_id: str) -> str:
    """A short, stable code for one install. It is not a phone ID."""
    digest = hmac.new(
        DEVICE_SECRET.encode(), install_id.encode(), hashlib.sha256
    ).hexdigest()
    return digest[:8].upper()


# ---------------------------------------------------------------- telegram


def _send_sync(chat_id: str, text: str) -> bool:
    if not BOT_TOKEN or not chat_id:
        print(f"[telegram] skipped (no token or chat id): {text}", flush=True)
        return False
    body = urllib.parse.urlencode(
        {"chat_id": chat_id, "text": text, "disable_web_page_preview": "true"}
    ).encode()
    url = f"https://api.telegram.org/bot{BOT_TOKEN}/sendMessage"
    try:
        with urllib.request.urlopen(url, data=body, timeout=15) as response:
            return response.status == 200
    except Exception as error:  # noqa: BLE001 - the API must never crash on this
        print(f"[telegram] send failed: {error}", flush=True)
        return False


async def telegram_send(text: str, chat_ids: list[str] | None = None) -> None:
    targets = chat_ids if chat_ids is not None else [ADMIN_CHAT_ID, CHANNEL_ID]
    for chat_id in {c for c in targets if c}:
        await asyncio.to_thread(_send_sync, chat_id, text)


# ---------------------------------------------------------------- models


class InstallIn(BaseModel):
    install_id: str = Field(min_length=8, max_length=100)
    app_version: str = Field(default="", max_length=40)
    device_model: str = Field(default="", max_length=80)
    android_version: str = Field(default="", max_length=40)
    source: str = Field(default="apk", max_length=40)


class AnnounceIn(BaseModel):
    version: str = Field(default="", max_length=40)
    url: str = Field(default="", max_length=500)
    message: str = Field(min_length=1, max_length=1000)


# ---------------------------------------------------------------- routes


@app.on_event("startup")
def on_startup() -> None:
    init_db()


@app.get("/")
def health() -> dict:
    return {"ok": True, "service": "safe-site-viewer", "time": int(time.time())}


@app.post("/api/register")
async def register(payload: InstallIn, request: Request) -> JSONResponse:
    address = client_address(request)
    now = int(time.time())
    code = device_code(payload.install_id)
    with connect() as conn:
        row = conn.execute(
            "SELECT install_id FROM installs WHERE install_id = ?", (payload.install_id,)
        ).fetchone()
        if row:
            conn.execute(
                "UPDATE installs SET last_seen = ?, seen_count = seen_count + 1, "
                "app_version = ? WHERE install_id = ?",
                (now, payload.app_version, payload.install_id),
            )
            conn.commit()
            total = conn.execute("SELECT COUNT(*) AS n FROM installs").fetchone()["n"]
            # Known install: never send another channel message.
            return JSONResponse(
                {
                    "ok": True,
                    "new": False,
                    "notified": False,
                    "total": total,
                    "verified": True,
                    "device_code": code,
                }
            )

    # Only a new install can make a message, so only a new install is limited here.
    if not allow(f"new-install-ip:{address}", REGISTER_LIMIT_PER_HOUR):
        return JSONResponse(
            {"ok": False, "error": "too many requests", "retry_after": 3600},
            status_code=429,
        )

    with connect() as conn:
        conn.execute(
            "INSERT INTO installs(install_id, app_version, device_model, android_version, "
            "source, first_seen, last_seen, seen_count) VALUES (?, ?, ?, ?, ?, ?, ?, 1)",
            (
                payload.install_id,
                payload.app_version,
                payload.device_model,
                payload.android_version,
                payload.source,
                now,
                now,
            ),
        )
        conn.commit()
        total = conn.execute("SELECT COUNT(*) AS n FROM installs").fetchone()["n"]

    # A flood of fake installs must not fill the bot and the channel.
    notified = allow("new-installs", NEW_INSTALLS_PER_HOUR)
    if not notified:
        print(f"[guard] new install {code} saved, notice skipped", flush=True)
        return JSONResponse(
            {
                "ok": True,
                "new": True,
                "notified": False,
                "total": total,
                "verified": True,
                "device_code": code,
            }
        )

    short_id = payload.install_id[:8].upper()
    text = (
        "📲 নতুন ইনস্টল\n"
        f"আইডি: {short_id}\n"
        f"ডিভাইস: {payload.device_model or 'অজানা'}\n"
        f"অ্যান্ড্রয়েড: {payload.android_version or 'অজানা'}\n"
        f"অ্যাপ ভার্সন: {payload.app_version or 'অজানা'}\n"
        f"মোট ইনস্টল: {total}\n"
        f"সময়: {time.strftime('%Y-%m-%d %H:%M:%S UTC', time.gmtime(now))}"
    )
    await telegram_send(text)
    return JSONResponse(
        {
            "ok": True,
            "new": True,
            "notified": True,
            "total": total,
            "verified": True,
            "device_code": code,
        }
    )


@app.post("/api/device/verify")
def device_verify(payload: InstallIn) -> JSONResponse:
    """No user name, password or OTP: a known install ID is a verified device."""
    with connect() as conn:
        row = conn.execute(
            "SELECT install_id FROM installs WHERE install_id = ?", (payload.install_id,)
        ).fetchone()
    return JSONResponse(
        {
            "verified": bool(row),
            "device_code": device_code(payload.install_id),
            "login_required": False,
        }
    )


@app.get("/api/updates")
def updates() -> dict:
    return get_update()


@app.get("/api/installs")
def installs(x_admin_token: str = Header(default="")) -> JSONResponse:
    if not WEBHOOK_SECRET or x_admin_token != WEBHOOK_SECRET:
        return JSONResponse({"error": "not allowed"}, status_code=403)
    with connect() as conn:
        total = conn.execute("SELECT COUNT(*) AS n FROM installs").fetchone()["n"]
        rows = conn.execute(
            "SELECT install_id, app_version, device_model, android_version, first_seen, "
            "last_seen, seen_count FROM installs ORDER BY first_seen DESC LIMIT 200"
        ).fetchall()
    return JSONResponse({"total": total, "installs": [dict(r) for r in rows]})


@app.post("/api/announce")
async def announce(payload: AnnounceIn, x_admin_token: str = Header(default="")) -> JSONResponse:
    if not WEBHOOK_SECRET or x_admin_token != WEBHOOK_SECRET:
        return JSONResponse({"error": "not allowed"}, status_code=403)
    data = {
        "version": payload.version or get_update()["version"],
        "url": payload.url,
        "message": payload.message,
        "updated_at": int(time.time()),
    }
    save_update(data)
    await telegram_send(f"📣 নতুন ঘোষণা\n{payload.message}")
    return JSONResponse({"ok": True, "update": data})


@app.post("/api/telegram/webhook")
async def telegram_webhook(
    request: Request,
    x_telegram_bot_api_secret_token: str = Header(default=""),
) -> dict:
    if WEBHOOK_SECRET and x_telegram_bot_api_secret_token != WEBHOOK_SECRET:
        return {"ok": False}

    data = await request.json()
    message = data.get("message") or data.get("channel_post") or {}
    chat_id = str((message.get("chat") or {}).get("id", ""))
    text = (message.get("text") or "").strip()

    if not text.startswith("/"):
        return {"ok": True}

    # Only the admin chat can use the commands.
    if ADMIN_CHAT_ID and chat_id != ADMIN_CHAT_ID:
        await telegram_send("এই বটটি শুধু মালিকের জন্য।", [chat_id])
        return {"ok": True}

    command, _, argument = text.partition(" ")
    command = command[1:].split("@")[0].lower()

    if command in {"start", "help"}:
        reply = (
            "নিরাপদ সাইট ভিউয়ার বট\n\n"
            "/installs — মোট ইনস্টল ও সর্বশেষ ডিভাইস আইডি\n"
            "/update — এখনকার আপডেট তথ্য\n"
            "/announce আপনার বার্তা — অ্যাপ ও চ্যানেলে ঘোষণা\n"
            "/setversion 1.1.0 https://লিঙ্ক — নতুন ভার্সন ঠিকানা"
        )
    elif command == "installs":
        with connect() as conn:
            total = conn.execute("SELECT COUNT(*) AS n FROM installs").fetchone()["n"]
            rows = conn.execute(
                "SELECT install_id, device_model, app_version, first_seen FROM installs "
                "ORDER BY first_seen DESC LIMIT 20"
            ).fetchall()
        lines = [f"মোট ইনস্টল: {total}", ""]
        for row in rows:
            stamp = time.strftime("%Y-%m-%d %H:%M", time.gmtime(row["first_seen"]))
            lines.append(
                f"• {row['install_id'][:8].upper()} — {row['device_model'] or 'অজানা'} "
                f"— v{row['app_version'] or '?'} — {stamp}"
            )
        reply = "\n".join(lines)
    elif command == "update":
        current = get_update()
        reply = f"ভার্সন: {current['version']}\n{current['message']}\n{current['url']}"
    elif command == "announce":
        if not argument.strip():
            reply = "ব্যবহার: /announce নতুন আপডেটের কথা লিখুন"
        else:
            current = get_update()
            save_update({**current, "message": argument.strip(), "updated_at": int(time.time())})
            await telegram_send(f"📣 নতুন ঘোষণা\n{argument.strip()}")
            reply = "ঘোষণা অ্যাপ, বট ও চ্যানেলে পাঠানো হয়েছে।"
    elif command == "setversion":
        parts = argument.split()
        if not parts:
            reply = "ব্যবহার: /setversion 1.1.0 https://download-লিঙ্ক"
        else:
            current = get_update()
            save_update(
                {
                    **current,
                    "version": parts[0],
                    "url": parts[1] if len(parts) > 1 else current["url"],
                    "message": f"নতুন ভার্সন {parts[0]} পাওয়া যাচ্ছে।",
                    "updated_at": int(time.time()),
                }
            )
            await telegram_send(f"⬆️ নতুন ভার্সন {parts[0]} প্রকাশিত হয়েছে।")
            reply = f"ভার্সন {parts[0]} সেভ হয়েছে।"
    else:
        reply = "জানা নেই এমন কমান্ড। /help লিখুন।"

    await telegram_send(reply, [chat_id or ADMIN_CHAT_ID])
    return {"ok": True}
