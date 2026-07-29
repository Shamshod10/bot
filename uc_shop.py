"""
=====================================================================
 UC SHOP — BIR FAYLLIK TO'LIQ TIZIM (v2)
=====================================================================
Ichida hammasi bor:
  - Telegram bot (aiogram)
  - FastAPI backend (Mini App API)
  - Mini App frontend (HTML/CSS/JS) — shu faylning ichida satr sifatida
  - SQLite ma'lumotlar bazasi
  - Veb admin panel (token bilan himoyalangan) -> /admin?token=...

BOSH SAHIFA TUZILISHI (bitta oynada pastga qarab):
  1-qator: 🛒 UC Do'kon (paketlar va narxlari)
  2-qator: 🧺 Savat
  3-qator: 🎁 O'yinlar (sandiq/case — bulldrop uslubida)

TO'LOV OQIMI (karta):
  1. Foydalanuvchi summani kiritadi (min 1 000 / max 300 000 so'm)
  2. "Kartani ko'rsatish" -> karta raqami ko'rinadi
  3. Foydalanuvchi to'lovni qiladi -> "✅ To'lov qildim" tugmasini bosadi
  4. Shu zahoti skrinshot yuklash maydoni ochiladi (MAJBURIY)
  5. Skrinshot yuklanadi -> admin(lar)ga Telegram orqali rasm + "/approve <id>" boradi
  6. Admin /approve buyrug'ini yozadi (yoki veb-panelda tugmani bosadi)
  7. AVTOMATIK: balans to'ladi, agar paketga bog'liq bo'lsa buyurtma ham
     avtomatik yaratiladi, referal bonusi (5%) beriladi, bepul aylanish beriladi

YORDAM / CHAT:
  Foydalanuvchi "Yordam" bo'limini ochsa, 2 ta admin (yoki 1 ta, agar
  ikkinchisi sozlanmagan bo'lsa) ko'rinadi — kimga yozmoqchi bo'lsa, o'shani
  tanlaydi. Xabar aynan o'sha adminga Telegram orqali boradi.

ISHGA TUSHIRISH:
  pip install -r requirements.txt
  cp .env.example .env   # to'ldiring
  python uc_shop.py
"""

import asyncio
import base64
import hashlib
import hmac
import logging
import os
import random
import sqlite3
import threading
import time
from contextlib import contextmanager
from urllib.parse import parse_qsl

import uvicorn
from dotenv import load_dotenv
from fastapi import FastAPI, Header, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import HTMLResponse, Response
from pydantic import BaseModel

from aiogram import Bot, Dispatcher, F, Router
from aiogram.client.default import DefaultBotProperties
from aiogram.enums import ParseMode
from aiogram.filters import CommandStart, Command, CommandObject
from aiogram.types import (
    Message,
    PreCheckoutQuery,
    WebAppInfo,
    ReplyKeyboardMarkup,
    KeyboardButton,
    BufferedInputFile,
)

# =====================================================================
# SOZLAMALAR (.env orqali)
# =====================================================================

load_dotenv()

BOT_TOKEN = os.getenv("BOT_TOKEN", "")
BOT_USERNAME = os.getenv("BOT_USERNAME", "")
CARD_NUMBER = os.getenv("CARD_NUMBER", "8600 0000 0000 0000")
CARD_OWNER = os.getenv("CARD_OWNER", "F. F.")
WEBAPP_URL = os.getenv("WEBAPP_URL", "https://example.com")
DB_PATH = os.getenv("DB_PATH", "shop.db")
ADMIN_PANEL_TOKEN = os.getenv("ADMIN_PANEL_TOKEN", "change-me-please")
HOST = os.getenv("HOST", "0.0.0.0")
PORT = int(os.getenv("PORT", "8000"))

# ---------------------------------------------------------------------
# Adminlar — yordam chatida foydalanuvchi kimga yozishni tanlaydi.
# Ikkinchi admin ID kiritilmasa, faqat 1-admin ko'rsatiladi.
# ---------------------------------------------------------------------
_ADMIN1_ID = os.getenv("ADMIN1_ID", "").strip()
_ADMIN2_ID = os.getenv("ADMIN2_ID", "").strip()

ADMIN_CONTACTS = []
if _ADMIN1_ID.isdigit():
    ADMIN_CONTACTS.append(
        {"id": int(_ADMIN1_ID), "name": os.getenv("ADMIN1_NAME", "Admin 1"), "emoji": os.getenv("ADMIN1_EMOJI", "🧑‍💼")}
    )
if _ADMIN2_ID.isdigit():
    ADMIN_CONTACTS.append(
        {"id": int(_ADMIN2_ID), "name": os.getenv("ADMIN2_NAME", "Admin 2"), "emoji": os.getenv("ADMIN2_EMOJI", "👨‍💻")}
    )

ADMIN_IDS = [c["id"] for c in ADMIN_CONTACTS]

REFERRAL_PERCENT = 5
STARS_TO_SOM = 200
DEPOSIT_MIN = 1000
DEPOSIT_MAX = 300000

UC_PACKAGES = [
    {"id": "uc60", "name": "60 UC", "price": 10000},
    {"id": "uc120", "name": "120 UC", "price": 18000},
    {"id": "uc180", "name": "180 UC", "price": 25000},
    {"id": "uc240", "name": "240 UC", "price": 30000},
    {"id": "uc325", "name": "325 UC", "price": 45000},
    {"id": "uc660", "name": "660 UC", "price": 95000},
]

CASES = [
    {
        "id": "case11",
        "name": "🥉 11 UC sandiq",
        "price": 2000,
        "color": "#c8813a",
        "items": [
            {"icon": "💨", "label": "Omadingiz kelmadi", "amount": 0, "chance": 50},
            {"icon": "🔹", "label": "Kichik bonus", "amount": 1000, "chance": 28},
            {"icon": "🔷", "label": "Yaxshi bonus", "amount": 3000, "chance": 14},
            {"icon": "⭐", "label": "Zo'r yutuq", "amount": 6000, "chance": 6},
            {"icon": "💎", "label": "JACKPOT!", "amount": 20000, "chance": 2},
        ],
    },
    {
        "id": "case30",
        "name": "🥈 30 UC sandiq",
        "price": 5000,
        "color": "#b8c2cc",
        "items": [
            {"icon": "💨", "label": "Omadingiz kelmadi", "amount": 0, "chance": 48},
            {"icon": "🔹", "label": "Kichik bonus", "amount": 2500, "chance": 27},
            {"icon": "🔷", "label": "Yaxshi bonus", "amount": 8000, "chance": 15},
            {"icon": "⭐", "label": "Zo'r yutuq", "amount": 18000, "chance": 7},
            {"icon": "💎", "label": "JACKPOT!", "amount": 60000, "chance": 3},
        ],
    },
    {
        "id": "case325",
        "name": "🥇 325 UC sandiq",
        "price": 45000,
        "color": "#f4b740",
        "items": [
            {"icon": "💨", "label": "Omadingiz kelmadi", "amount": 0, "chance": 45},
            {"icon": "🔹", "label": "Kichik bonus", "amount": 20000, "chance": 28},
            {"icon": "🔷", "label": "Yaxshi bonus", "amount": 70000, "chance": 16},
            {"icon": "⭐", "label": "Zo'r yutuq", "amount": 150000, "chance": 8},
            {"icon": "💎", "label": "JACKPOT!", "amount": 500000, "chance": 3},
        ],
    },
]

BONUS_WHEEL = [
    {"icon": "💨", "label": "Omad yo'q", "amount": 0, "chance": 40},
    {"icon": "🔹", "label": "Kichik bonus", "amount": 500, "chance": 30},
    {"icon": "🔷", "label": "Yaxshi bonus", "amount": 1500, "chance": 18},
    {"icon": "⭐", "label": "Zo'r bonus", "amount": 5000, "chance": 9},
    {"icon": "💎", "label": "SUPER BONUS!", "amount": 20000, "chance": 3},
]

logging.basicConfig(level=logging.INFO, format="%(asctime)s | %(levelname)s | %(message)s")
logger = logging.getLogger("uc_shop")


# =====================================================================
# MA'LUMOTLAR BAZASI (SQLite)
# =====================================================================

_db_lock = threading.Lock()


def _connect():
    conn = sqlite3.connect(DB_PATH, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    return conn


@contextmanager
def get_conn():
    with _db_lock:
        conn = _connect()
        try:
            yield conn
            conn.commit()
        finally:
            conn.close()


def init_db():
    with get_conn() as conn:
        conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS users (
                user_id INTEGER PRIMARY KEY,
                username TEXT,
                first_name TEXT,
                balance REAL NOT NULL DEFAULT 0,
                free_spins INTEGER NOT NULL DEFAULT 0,
                referrer_id INTEGER,
                created_at INTEGER NOT NULL
            );

            CREATE TABLE IF NOT EXISTS referrals (
                referrer_id INTEGER NOT NULL,
                referred_id INTEGER NOT NULL,
                total_earned REAL NOT NULL DEFAULT 0,
                created_at INTEGER NOT NULL,
                PRIMARY KEY (referrer_id, referred_id)
            );

            CREATE TABLE IF NOT EXISTS promo_codes (
                code TEXT PRIMARY KEY,
                amount REAL NOT NULL,
                max_uses INTEGER NOT NULL,
                used_count INTEGER NOT NULL DEFAULT 0,
                created_at INTEGER NOT NULL
            );

            CREATE TABLE IF NOT EXISTS promo_redemptions (
                code TEXT NOT NULL,
                user_id INTEGER NOT NULL,
                redeemed_at INTEGER NOT NULL,
                PRIMARY KEY (code, user_id)
            );

            CREATE TABLE IF NOT EXISTS orders (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL,
                package_id TEXT NOT NULL,
                package_name TEXT NOT NULL,
                price REAL NOT NULL,
                player_id TEXT,
                status TEXT NOT NULL DEFAULT 'pending',
                created_at INTEGER NOT NULL
            );

            CREATE TABLE IF NOT EXISTS topups (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL,
                method TEXT NOT NULL,
                amount REAL NOT NULL,
                status TEXT NOT NULL DEFAULT 'awaiting_receipt',
                has_receipt INTEGER NOT NULL DEFAULT 0,
                package_id TEXT,
                package_name TEXT,
                player_id TEXT,
                created_at INTEGER NOT NULL
            );

            CREATE TABLE IF NOT EXISTS case_openings (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL,
                case_id TEXT NOT NULL,
                prize_amount REAL NOT NULL,
                created_at INTEGER NOT NULL
            );

            CREATE TABLE IF NOT EXISTS support_messages (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL,
                sender TEXT NOT NULL,
                message TEXT NOT NULL,
                target_admin_id INTEGER,
                created_at INTEGER NOT NULL
            );
            """
        )


# ---------------------------- Foydalanuvchilar ----------------------------

def get_or_create_user(user_id, username, first_name, referrer_id=None):
    with get_conn() as conn:
        row = conn.execute("SELECT * FROM users WHERE user_id=?", (user_id,)).fetchone()
        if row:
            conn.execute("UPDATE users SET username=?, first_name=? WHERE user_id=?", (username, first_name, user_id))
            return dict(conn.execute("SELECT * FROM users WHERE user_id=?", (user_id,)).fetchone())
        if referrer_id == user_id:
            referrer_id = None
        conn.execute(
            "INSERT INTO users (user_id, username, first_name, balance, free_spins, referrer_id, created_at) VALUES (?,?,?,0,0,?,?)",
            (user_id, username, first_name, referrer_id, int(time.time())),
        )
        if referrer_id:
            conn.execute(
                "INSERT OR IGNORE INTO referrals (referrer_id, referred_id, total_earned, created_at) VALUES (?,?,0,?)",
                (referrer_id, user_id, int(time.time())),
            )
        return dict(conn.execute("SELECT * FROM users WHERE user_id=?", (user_id,)).fetchone())


def get_user(user_id):
    with get_conn() as conn:
        row = conn.execute("SELECT * FROM users WHERE user_id=?", (user_id,)).fetchone()
        return dict(row) if row else None


def change_balance(user_id, delta):
    with get_conn() as conn:
        conn.execute("UPDATE users SET balance = balance + ? WHERE user_id=?", (delta, user_id))
        row = conn.execute("SELECT balance FROM users WHERE user_id=?", (user_id,)).fetchone()
        return row["balance"] if row else None


def add_free_spin(user_id, count=1):
    with get_conn() as conn:
        conn.execute("UPDATE users SET free_spins = free_spins + ? WHERE user_id=?", (count, user_id))


def use_free_spin(user_id):
    with get_conn() as conn:
        row = conn.execute("SELECT free_spins FROM users WHERE user_id=?", (user_id,)).fetchone()
        if not row or row["free_spins"] <= 0:
            return False
        conn.execute("UPDATE users SET free_spins = free_spins - 1 WHERE user_id=?", (user_id,))
        return True


# ------------------------------- Referal -------------------------------

def add_referral_earning(referrer_id, referred_id, amount):
    with get_conn() as conn:
        conn.execute("UPDATE users SET balance = balance + ? WHERE user_id=?", (amount, referrer_id))
        conn.execute(
            "UPDATE referrals SET total_earned = total_earned + ? WHERE referrer_id=? AND referred_id=?",
            (amount, referrer_id, referred_id),
        )


def get_referral_stats(user_id):
    with get_conn() as conn:
        rows = conn.execute("SELECT referred_id, total_earned FROM referrals WHERE referrer_id=?", (user_id,)).fetchall()
        return {"count": len(rows), "total_earned": sum(r["total_earned"] for r in rows), "friends": [dict(r) for r in rows]}


# ------------------------------ Promokodlar ------------------------------

def add_promo_code(code, amount, max_uses):
    with get_conn() as conn:
        conn.execute(
            "INSERT OR REPLACE INTO promo_codes (code, amount, max_uses, used_count, created_at) VALUES (?,?,?,0,?)",
            (code.upper(), amount, max_uses, int(time.time())),
        )


def redeem_promo_code(code, user_id):
    code = code.upper().strip()
    with get_conn() as conn:
        promo = conn.execute("SELECT * FROM promo_codes WHERE code=?", (code,)).fetchone()
        if not promo:
            return {"ok": False, "error": "Promokod topilmadi"}
        if promo["used_count"] >= promo["max_uses"]:
            return {"ok": False, "error": "Promokod limiti tugagan"}
        if conn.execute("SELECT 1 FROM promo_redemptions WHERE code=? AND user_id=?", (code, user_id)).fetchone():
            return {"ok": False, "error": "Siz bu promokoddan avval foydalangansiz"}
        conn.execute("UPDATE promo_codes SET used_count = used_count + 1 WHERE code=?", (code,))
        conn.execute("INSERT INTO promo_redemptions (code, user_id, redeemed_at) VALUES (?,?,?)", (code, user_id, int(time.time())))
        conn.execute("UPDATE users SET balance = balance + ? WHERE user_id=?", (promo["amount"], user_id))
        row = conn.execute("SELECT balance FROM users WHERE user_id=?", (user_id,)).fetchone()
        return {"ok": True, "amount": promo["amount"], "new_balance": row["balance"]}


# ------------------------------- Buyurtmalar -------------------------------

def create_order(user_id, package_id, package_name, price, player_id, status="pending"):
    with get_conn() as conn:
        cur = conn.execute(
            "INSERT INTO orders (user_id, package_id, package_name, price, player_id, status, created_at) VALUES (?,?,?,?,?,?,?)",
            (user_id, package_id, package_name, price, player_id, status, int(time.time())),
        )
        return cur.lastrowid


def get_pending_orders():
    with get_conn() as conn:
        return [dict(r) for r in conn.execute("SELECT * FROM orders WHERE status IN ('pending','to_deliver') ORDER BY id").fetchall()]


def set_order_status(order_id, status):
    with get_conn() as conn:
        conn.execute("UPDATE orders SET status=? WHERE id=?", (status, order_id))
        row = conn.execute("SELECT * FROM orders WHERE id=?", (order_id,)).fetchone()
        return dict(row) if row else None


# -------------------------------- Topuplar --------------------------------

def create_topup(user_id, method, amount, status="awaiting_receipt", package_id=None, package_name=None, player_id=None):
    with get_conn() as conn:
        cur = conn.execute(
            "INSERT INTO topups (user_id, method, amount, status, has_receipt, package_id, package_name, player_id, created_at) VALUES (?,?,?,?,0,?,?,?,?)",
            (user_id, method, amount, status, package_id, package_name, player_id, int(time.time())),
        )
        return cur.lastrowid


def get_topup(topup_id):
    with get_conn() as conn:
        row = conn.execute("SELECT * FROM topups WHERE id=?", (topup_id,)).fetchone()
        return dict(row) if row else None


def set_topup_status(topup_id, status):
    with get_conn() as conn:
        conn.execute("UPDATE topups SET status=? WHERE id=?", (status, topup_id))


def mark_receipt_received(topup_id):
    with get_conn() as conn:
        conn.execute("UPDATE topups SET has_receipt=1, status='pending_review' WHERE id=?", (topup_id,))


def get_latest_awaiting_topup(user_id):
    with get_conn() as conn:
        row = conn.execute(
            "SELECT * FROM topups WHERE user_id=? AND has_receipt=0 AND status='awaiting_receipt' ORDER BY id DESC LIMIT 1",
            (user_id,),
        ).fetchone()
        return dict(row) if row else None


def get_pending_topups():
    with get_conn() as conn:
        return [dict(r) for r in conn.execute("SELECT * FROM topups WHERE status IN ('awaiting_receipt','pending_review') ORDER BY id").fetchall()]


# ------------------------------ Case / bonus log ------------------------------

def log_case_opening(user_id, case_id, prize_amount):
    with get_conn() as conn:
        conn.execute(
            "INSERT INTO case_openings (user_id, case_id, prize_amount, created_at) VALUES (?,?,?,?)",
            (user_id, case_id, prize_amount, int(time.time())),
        )


# -------------------------------- Support --------------------------------

def add_support_message(user_id, sender, message, target_admin_id=None):
    with get_conn() as conn:
        conn.execute(
            "INSERT INTO support_messages (user_id, sender, message, target_admin_id, created_at) VALUES (?,?,?,?,?)",
            (user_id, sender, message, target_admin_id, int(time.time())),
        )


def get_support_messages(user_id, since_id=0):
    with get_conn() as conn:
        return [dict(r) for r in conn.execute("SELECT * FROM support_messages WHERE user_id=? AND id>? ORDER BY id", (user_id, since_id)).fetchall()]


# -------------------------------- Statistika --------------------------------

def get_stats():
    with get_conn() as conn:
        users = conn.execute("SELECT COUNT(*) c FROM users").fetchone()["c"]
        total_balance = conn.execute("SELECT COALESCE(SUM(balance),0) s FROM users").fetchone()["s"]
        pending_orders = conn.execute("SELECT COUNT(*) c FROM orders WHERE status IN ('pending','to_deliver')").fetchone()["c"]
        pending_topups = conn.execute("SELECT COUNT(*) c FROM topups WHERE status IN ('awaiting_receipt','pending_review')").fetchone()["c"]
        return {"users": users, "total_balance": total_balance, "pending_orders": pending_orders, "pending_topups": pending_topups}


def get_all_user_ids():
    with get_conn() as conn:
        return [r["user_id"] for r in conn.execute("SELECT user_id FROM users").fetchall()]


def weighted_pick(items):
    roll = random.uniform(0, 100)
    cumulative = 0
    for item in items:
        cumulative += item["chance"]
        if roll <= cumulative:
            return item
    return items[-1]


init_db()  # jadvallar mavjud bo'lmasa yaratiladi (idempotent)


# =====================================================================
# TELEGRAM BOT (aiogram)
# =====================================================================

bot = Bot(token=BOT_TOKEN or "0:INVALID", default=DefaultBotProperties(parse_mode=ParseMode.HTML))
router = Router()


def is_admin(user_id: int) -> bool:
    return user_id in ADMIN_IDS


def main_keyboard() -> ReplyKeyboardMarkup:
    return ReplyKeyboardMarkup(
        keyboard=[[KeyboardButton(text="🎮 Ilovani ochish", web_app=WebAppInfo(url=WEBAPP_URL))]],
        resize_keyboard=True,
    )


async def notify_admins(text: str):
    for admin_id in ADMIN_IDS:
        try:
            await bot.send_message(admin_id, text)
        except Exception as e:
            logger.warning(f"Adminga xabar yuborilmadi ({admin_id}): {e}")


async def finalize_topup_approval(topup: dict):
    user_id = topup["user_id"]
    new_balance = change_balance(user_id, topup["amount"])

    order_id = None
    if topup.get("package_id"):
        order_id = create_order(
            user_id, topup["package_id"], topup["package_name"], topup["amount"], topup["player_id"], status="to_deliver"
        )
        new_balance = change_balance(user_id, -topup["amount"])

    user = get_user(user_id)
    if user and user.get("referrer_id"):
        bonus = topup["amount"] * REFERRAL_PERCENT / 100
        add_referral_earning(user["referrer_id"], user_id, bonus)
        try:
            await bot.send_message(user["referrer_id"], f"🎉 Do'stingiz hisobini to'ldirdi! Sizga {bonus:,.0f} so'm referal bonus qo'shildi.")
        except Exception:
            pass

    add_free_spin(user_id, 1)

    try:
        if order_id:
            await bot.send_message(
                user_id,
                f"✅ To'lovingiz tasdiqlandi!\n💰 {topup['amount']:,.0f} so'm hisobga tushdi va avtomatik "
                f"<b>{topup['package_name']}</b> buyurtmasi ({order_id}-raqam) yaratildi.\n"
                f"⏳ Tez orada UC o'yin hisobingizga (Player ID: {topup['player_id']}) yuklanadi.\n\n"
                f"🎁 Bonusga bepul aylanish oldingiz!",
            )
        else:
            await bot.send_message(
                user_id,
                f"✅ To'lovingiz tasdiqlandi! Hisobingizga {topup['amount']:,.0f} so'm qo'shildi.\n"
                f"💰 Joriy balans: {new_balance:,.0f} so'm\n\n🎁 Bonusga bepul aylanish oldingiz!",
            )
    except Exception:
        pass

    if order_id:
        await notify_admins(
            f"🎮 <b>Avtomatik buyurtma yaratildi</b> #{order_id}\n"
            f"👤 Foydalanuvchi: {user_id}\n📦 {topup['package_name']}\n🆔 Player ID: {topup['player_id']}\n\n"
            f"O'yin ichida UC yuklab bo'lgach: /done {order_id}"
        )


@router.message(CommandStart())
async def cmd_start(message: Message, command: CommandObject):
    args = command.args or ""
    referrer_id = None
    if args.startswith("ref_") and args[4:].isdigit():
        candidate = int(args[4:])
        if candidate != message.from_user.id:
            referrer_id = candidate

    get_or_create_user(message.from_user.id, message.from_user.username or "", message.from_user.first_name or "", referrer_id)

    text = (
        "👋 Xush kelibsiz!\n\n"
        "🎮 UC do'koni, qiziqarli sandiq (case) o'yini, bonus g'ildirak, promokodlar va "
        "referal dasturi — barchasi bitta ilovada!\n\nBoshlash uchun pastdagi tugmani bosing 👇"
    )
    await message.answer(text, reply_markup=main_keyboard())


@router.message(Command("help"))
async def cmd_help(message: Message):
    await message.answer(
        "🎮 Ilovani ochish uchun /start ni bosing.\n\n"
        "💳 Karta orqali to'ldirishda skrinshotni albatta ilova ichida yuklang.\n\n"
        "💬 Savolingiz bo'lsa \"Yordam\" bo'limidan adminni tanlab yozing.",
        reply_markup=main_keyboard(),
    )


@router.message(Command("adminpanel"))
async def cmd_adminpanel(message: Message):
    if not is_admin(message.from_user.id):
        return
    await message.answer(
        f"🛠 <b>Admin panel havolasi:</b>\n{WEBAPP_URL}/admin?token={ADMIN_PANEL_TOKEN}\n\n"
        "Yoki quyidagi buyruqlardan foydalaning:\n"
        "/pendingtopups — kutilayotgan to'lovlar\n/orders — kutilayotgan UC buyurtmalar\n"
        "/approve &lt;id&gt; — to'lovni tasdiqlash\n/done &lt;id&gt; — buyurtmani yakunlash\n"
        "/stats — statistika"
    )


@router.message(F.photo, ~F.caption.startswith("/"))
async def receive_payment_proof(message: Message):
    if is_admin(message.from_user.id):
        return
    topup = get_latest_awaiting_topup(message.from_user.id)
    if not topup:
        await message.answer(
            "ℹ️ Sizda hozircha tasdiq kutayotgan to'lov so'rovi yo'q. Avval ilovada "
            "\"Hisobni to'ldirish\" bo'limidan summani kiriting."
        )
        return

    mark_receipt_received(topup["id"])
    caption = (
        f"🧾 <b>To'lov cheki</b> — so'rov #{topup['id']}\n"
        f"👤 Foydalanuvchi: {message.from_user.id} (@{message.from_user.username or '—'})\n"
        f"💰 Summa: {topup['amount']:,.0f} so'm\n"
        + (f"📦 Buyurtma: {topup['package_name']} (Player ID: {topup['player_id']})\n" if topup.get("package_id") else "")
        + f"\nTasdiqlash uchun: /approve {topup['id']}"
    )
    for admin_id in ADMIN_IDS:
        try:
            await message.bot.send_photo(admin_id, message.photo[-1].file_id, caption=caption)
        except Exception as e:
            logger.warning(f"Adminga chek yuborilmadi: {e}")
    await message.answer("✅ Chekingiz qabul qilindi, admin tez orada tekshiradi.")


@router.pre_checkout_query()
async def process_pre_checkout(pre_checkout_query: PreCheckoutQuery):
    await pre_checkout_query.answer(ok=True)


@router.message(F.successful_payment)
async def process_successful_payment(message: Message):
    payload = message.successful_payment.invoice_payload
    try:
        topup_id = int(payload.split("_")[1])
    except Exception:
        await message.answer("✅ To'lov qabul qilindi, lekin ID topilmadi. Admin bilan bog'laning.")
        return
    topup = get_topup(topup_id)
    if not topup or topup["status"] == "paid":
        return
    set_topup_status(topup_id, "paid")
    await finalize_topup_approval(topup)


# ------------------------------- ADMIN BUYRUQLARI -------------------------------

@router.message(Command("addpromo"))
async def cmd_addpromo(message: Message, command: CommandObject):
    if not is_admin(message.from_user.id):
        return
    try:
        code, amount, uses = command.args.split()
        add_promo_code(code, float(amount), int(uses))
        await message.answer(f"✅ Promokod qo'shildi: {code.upper()} — {float(amount):,.0f} so'm, {uses} marta")
    except Exception:
        await message.answer("❗️ Format: /addpromo KOD SUMMA SONI")


@router.message(Command("addbalance"))
async def cmd_addbalance(message: Message, command: CommandObject):
    if not is_admin(message.from_user.id):
        return
    try:
        uid, amt = command.args.split()
        new_balance = change_balance(int(uid), float(amt))
        await message.answer(f"✅ Yangi balans: {new_balance:,.0f} so'm")
        try:
            await message.bot.send_message(int(uid), f"💰 Hisobingizga {float(amt):,.0f} so'm qo'shildi (admin).")
        except Exception:
            pass
    except Exception:
        await message.answer("❗️ Format: /addbalance USER_ID SUMMA")


@router.message(Command("pendingtopups"))
async def cmd_pending_topups(message: Message):
    if not is_admin(message.from_user.id):
        return
    topups = get_pending_topups()
    if not topups:
        await message.answer("Kutilayotgan to'lovlar yo'q.")
        return
    lines = []
    for t in topups:
        receipt = "✅ chek bor" if t["has_receipt"] else "❌ chek yo'q"
        extra = f" — {t['package_name']} (ID: {t['player_id']})" if t.get("package_id") else ""
        lines.append(f"#{t['id']} — user {t['user_id']} — {t['amount']:,.0f} so'm — {receipt}{extra}")
    await message.answer("💳 <b>Kutilayotgan to'lovlar:</b>\n\n" + "\n".join(lines))


@router.message(Command("approve"))
async def cmd_approve(message: Message, command: CommandObject):
    if not is_admin(message.from_user.id):
        return
    try:
        topup_id = int(command.args.strip())
    except Exception:
        await message.answer("❗️ Format: /approve TOPUP_ID")
        return
    topup = get_topup(topup_id)
    if not topup:
        await message.answer("Topilmadi.")
        return
    if topup["status"] == "paid":
        await message.answer("Bu allaqachon tasdiqlangan.")
        return
    if not topup["has_receipt"]:
        await message.answer("❗️ Bu so'rov uchun hali to'lov cheki (skrinshot) yuborilmagan — tasdiqlab bo'lmaydi.")
        return
    set_topup_status(topup_id, "paid")
    await finalize_topup_approval(topup)
    await message.answer(f"✅ Tasdiqlandi (#{topup_id}).")


@router.message(Command("orders"))
async def cmd_orders(message: Message):
    if not is_admin(message.from_user.id):
        return
    orders = get_pending_orders()
    if not orders:
        await message.answer("Kutilayotgan UC buyurtmalari yo'q.")
        return
    lines = [f"#{o['id']} — user {o['user_id']} — {o['package_name']} — Player ID: {o['player_id']}" for o in orders]
    await message.answer("🎮 <b>Kutilayotgan buyurtmalar:</b>\n\n" + "\n".join(lines))


@router.message(Command("done"))
async def cmd_done(message: Message, command: CommandObject):
    if not is_admin(message.from_user.id):
        return
    try:
        order_id = int(command.args.strip())
    except Exception:
        await message.answer("❗️ Format: /done ORDER_ID")
        return
    order = set_order_status(order_id, "completed")
    if not order:
        await message.answer("Topilmadi.")
        return
    await message.answer(f"✅ Buyurtma #{order_id} yakunlandi.")
    try:
        await message.bot.send_message(order["user_id"], f"🎉 Buyurtmangiz ({order['package_name']}) UC hisobingizga yuklandi!")
    except Exception:
        pass


@router.message(Command("reply"))
async def cmd_reply(message: Message, command: CommandObject):
    if not is_admin(message.from_user.id):
        return
    try:
        uid_str, text = command.args.split(maxsplit=1)
        uid = int(uid_str)
    except Exception:
        await message.answer("❗️ Format: /reply USER_ID Xabar")
        return
    add_support_message(uid, "admin", text)
    try:
        await message.bot.send_message(uid, f"👨‍💼 <b>Operator javobi:</b>\n{text}")
        await message.answer("✅ Yuborildi.")
    except Exception as e:
        await message.answer(f"❗️ Yuborilmadi: {e}")


@router.message(Command("stats"))
async def cmd_stats(message: Message):
    if not is_admin(message.from_user.id):
        return
    s = get_stats()
    await message.answer(
        f"📊 <b>Statistika</b>\n\n👥 Foydalanuvchilar: {s['users']}\n💰 Umumiy balans: {s['total_balance']:,.0f} so'm\n"
        f"🎮 Kutilayotgan buyurtmalar: {s['pending_orders']}\n💳 Kutilayotgan to'lovlar: {s['pending_topups']}"
    )


@router.message(Command("broadcast"))
async def cmd_broadcast(message: Message, command: CommandObject):
    if not is_admin(message.from_user.id):
        return
    if not command.args:
        await message.answer("❗️ Format: /broadcast Xabar")
        return
    ids = get_all_user_ids()
    sent = 0
    for uid in ids:
        try:
            await message.bot.send_message(uid, command.args)
            sent += 1
            await asyncio.sleep(0.05)
        except Exception:
            pass
    await message.answer(f"✅ {sent}/{len(ids)} ga yuborildi.")


@router.message(F.text, ~F.text.startswith("/"))
async def forward_free_text_to_admin(message: Message):
    if is_admin(message.from_user.id):
        return
    add_support_message(message.from_user.id, "user", message.text)
    await notify_admins(
        f"💬 <b>Yangi xabar</b>\n👤 {message.from_user.id} (@{message.from_user.username or '—'})\n\n{message.text}\n\n"
        f"Javob: /reply {message.from_user.id} <matn>"
    )
    await message.answer("✅ Xabaringiz operatorga yuborildi. Tez orada javob beramiz!")


# =====================================================================
# FASTAPI (Mini App API + admin panel + statik fayllar)
# =====================================================================

app = FastAPI(title="UC Shop")
app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_methods=["*"], allow_headers=["*"])


def validate_init_data(init_data: str) -> dict:
    if not init_data:
        raise HTTPException(status_code=401, detail="initData yo'q")
    parsed = dict(parse_qsl(init_data, strict_parsing=True))
    received_hash = parsed.pop("hash", None)
    if not received_hash:
        raise HTTPException(status_code=401, detail="hash yo'q")
    data_check_string = "\n".join(f"{k}={v}" for k, v in sorted(parsed.items()))
    secret_key = hmac.new(b"WebAppData", BOT_TOKEN.encode(), hashlib.sha256).digest()
    calculated_hash = hmac.new(secret_key, data_check_string.encode(), hashlib.sha256).hexdigest()
    if not hmac.compare_digest(calculated_hash, received_hash):
        raise HTTPException(status_code=401, detail="initData yaroqsiz")
    auth_date = int(parsed.get("auth_date", 0))
    if time.time() - auth_date > 86400:
        raise HTTPException(status_code=401, detail="initData muddati o'tgan")
    return parsed


def get_user_from_header(x_telegram_init_data: str = Header(default="")) -> dict:
    import json

    parsed = validate_init_data(x_telegram_init_data)
    user_json = parsed.get("user")
    if not user_json:
        raise HTTPException(status_code=401, detail="Foydalanuvchi ma'lumoti yo'q")
    user_info = json.loads(user_json)
    start_param = parsed.get("start_param", "")
    referrer_id = int(start_param[4:]) if start_param.startswith("ref_") and start_param[4:].isdigit() else None
    return get_or_create_user(user_info["id"], user_info.get("username", ""), user_info.get("first_name", ""), referrer_id)


def check_admin_token(token: str):
    if not token or token != ADMIN_PANEL_TOKEN:
        raise HTTPException(status_code=403, detail="Ruxsat yo'q")


@app.get("/api/me")
def api_me(x_telegram_init_data: str = Header(default="")):
    user = get_user_from_header(x_telegram_init_data)
    return {"user_id": user["user_id"], "first_name": user["first_name"], "balance": user["balance"], "free_spins": user["free_spins"]}


@app.get("/api/store")
def api_store():
    return {"packages": UC_PACKAGES}


class CartItem(BaseModel):
    package_id: str
    player_id: str


class CheckoutRequest(BaseModel):
    items: list[CartItem]


@app.post("/api/store/checkout")
async def api_checkout(payload: CheckoutRequest, x_telegram_init_data: str = Header(default="")):
    user = get_user_from_header(x_telegram_init_data)
    if not payload.items:
        raise HTTPException(status_code=400, detail="Savat bo'sh")

    total = 0
    resolved = []
    for item in payload.items:
        package = next((p for p in UC_PACKAGES if p["id"] == item.package_id), None)
        if not package:
            raise HTTPException(status_code=404, detail=f"Paket topilmadi: {item.package_id}")
        if not item.player_id.strip():
            raise HTTPException(status_code=400, detail="Player ID kiritilmagan")
        total += package["price"]
        resolved.append((package, item.player_id.strip()))

    if user["balance"] < total:
        raise HTTPException(status_code=400, detail=f"Balansingiz yetarli emas. Kerak: {total:,.0f} so'm")

    change_balance(user["user_id"], -total)
    order_ids = []
    for package, player_id in resolved:
        oid = create_order(user["user_id"], package["id"], package["name"], package["price"], player_id, status="to_deliver")
        order_ids.append(oid)

    await notify_admins(
        f"🆕 <b>Yangi buyurtma(lar)</b> #{','.join(map(str, order_ids))}\n"
        f"👤 Foydalanuvchi: {user['user_id']} (@{user.get('username') or '—'})\n"
        f"💰 Jami: {total:,.0f} so'm (balansdan yechildi)\n\nBajarilgach: /done <order_id>"
    )
    new_balance = get_user(user["user_id"])["balance"]
    return {"ok": True, "order_ids": order_ids, "new_balance": new_balance}


@app.get("/api/cases")
def api_cases():
    return {"cases": CASES}


class OpenCaseRequest(BaseModel):
    case_id: str


@app.post("/api/cases/open")
def api_open_case(payload: OpenCaseRequest, x_telegram_init_data: str = Header(default="")):
    user = get_user_from_header(x_telegram_init_data)
    case = next((c for c in CASES if c["id"] == payload.case_id), None)
    if not case:
        raise HTTPException(status_code=404, detail="Sandiq topilmadi")
    if user["balance"] < case["price"]:
        raise HTTPException(status_code=400, detail="Balansingiz yetarli emas")
    change_balance(user["user_id"], -case["price"])
    won = weighted_pick(case["items"])
    if won["amount"] > 0:
        change_balance(user["user_id"], won["amount"])
    log_case_opening(user["user_id"], case["id"], won["amount"])
    return {"ok": True, "prize": won, "new_balance": get_user(user["user_id"])["balance"]}


@app.get("/api/bonus/status")
def api_bonus_status(x_telegram_init_data: str = Header(default="")):
    user = get_user_from_header(x_telegram_init_data)
    return {"free_spins": user["free_spins"], "wheel": BONUS_WHEEL}


@app.post("/api/bonus/spin")
def api_bonus_spin(x_telegram_init_data: str = Header(default="")):
    user = get_user_from_header(x_telegram_init_data)
    if not use_free_spin(user["user_id"]):
        raise HTTPException(status_code=400, detail="Bepul aylanishingiz yo'q. Hisobni to'ldiring va yangi aylanish oling!")
    won = weighted_pick(BONUS_WHEEL)
    if won["amount"] > 0:
        change_balance(user["user_id"], won["amount"])
    return {"ok": True, "prize": won, "new_balance": get_user(user["user_id"])["balance"]}


class PromoRequest(BaseModel):
    code: str


@app.post("/api/promo/redeem")
def api_redeem_promo(payload: PromoRequest, x_telegram_init_data: str = Header(default="")):
    user = get_user_from_header(x_telegram_init_data)
    result = redeem_promo_code(payload.code, user["user_id"])
    if not result["ok"]:
        raise HTTPException(status_code=400, detail=result["error"])
    return result


@app.get("/api/referral")
def api_referral(x_telegram_init_data: str = Header(default="")):
    user = get_user_from_header(x_telegram_init_data)
    stats = get_referral_stats(user["user_id"])
    link = f"https://t.me/{BOT_USERNAME}?start=ref_{user['user_id']}" if BOT_USERNAME else ""
    return {"link": link, "percent": REFERRAL_PERCENT, **stats}


class DepositRequest(BaseModel):
    amount: float
    method: str
    package_id: str | None = None
    player_id: str | None = None


@app.post("/api/deposit/request")
async def api_deposit_request(payload: DepositRequest, x_telegram_init_data: str = Header(default="")):
    user = get_user_from_header(x_telegram_init_data)

    if payload.amount < DEPOSIT_MIN or payload.amount > DEPOSIT_MAX:
        raise HTTPException(status_code=400, detail=f"Summa {DEPOSIT_MIN:,} dan {DEPOSIT_MAX:,} so'mgacha bo'lishi kerak")

    package_name = None
    if payload.package_id:
        package = next((p for p in UC_PACKAGES if p["id"] == payload.package_id), None)
        if not package:
            raise HTTPException(status_code=404, detail="Paket topilmadi")
        package_name = package["name"]
        if not payload.player_id or not payload.player_id.strip():
            raise HTTPException(status_code=400, detail="Player ID kiritilishi shart")

    if payload.method == "card":
        topup_id = create_topup(
            user["user_id"], "card", payload.amount, status="awaiting_receipt",
            package_id=payload.package_id, package_name=package_name, player_id=payload.player_id,
        )
        return {
            "ok": True, "method": "card", "topup_id": topup_id,
            "card_number": CARD_NUMBER, "card_owner": CARD_OWNER,
        }

    elif payload.method == "stars":
        stars = max(1, round(payload.amount / STARS_TO_SOM))
        topup_id = create_topup(
            user["user_id"], "stars", stars * STARS_TO_SOM, status="awaiting_payment",
            package_id=payload.package_id, package_name=package_name, player_id=payload.player_id,
        )
        try:
            link = await bot.create_invoice_link(
                title="Hisobni to'ldirish",
                description=f"{stars} ⭐ Stars orqali hisobni to'ldirish",
                payload=f"topup_{topup_id}_{user['user_id']}",
                currency="XTR",
                prices=[{"label": f"{stars} Stars", "amount": stars}],
            )
        except Exception as e:
            raise HTTPException(status_code=500, detail=f"Invoice yaratilmadi: {e}")
        return {"ok": True, "method": "stars", "topup_id": topup_id, "stars": stars, "invoice_link": link}

    raise HTTPException(status_code=400, detail="Noma'lum to'lov usuli")


class MarkPaidRequest(BaseModel):
    topup_id: int


@app.post("/api/deposit/mark-paid")
def api_mark_paid(payload: MarkPaidRequest, x_telegram_init_data: str = Header(default="")):
    """Foydalanuvchi "✅ To'lov qildim" tugmasini bosganda chaqiriladi —
    bu skrinshot yuklash bosqichini ochish uchun signal, hali balans bermaydi."""
    user = get_user_from_header(x_telegram_init_data)
    topup = get_topup(payload.topup_id)
    if not topup or topup["user_id"] != user["user_id"]:
        raise HTTPException(status_code=404, detail="So'rov topilmadi")
    return {"ok": True}


class ReceiptUploadRequest(BaseModel):
    topup_id: int
    image_base64: str


@app.post("/api/deposit/upload-receipt")
async def api_upload_receipt(payload: ReceiptUploadRequest, x_telegram_init_data: str = Header(default="")):
    user = get_user_from_header(x_telegram_init_data)
    topup = get_topup(payload.topup_id)
    if not topup or topup["user_id"] != user["user_id"]:
        raise HTTPException(status_code=404, detail="So'rov topilmadi")
    if topup["has_receipt"]:
        raise HTTPException(status_code=400, detail="Chek allaqachon yuborilgan")

    raw = payload.image_base64.split(",")[-1]
    try:
        image_bytes = base64.b64decode(raw)
    except Exception:
        raise HTTPException(status_code=400, detail="Rasm noto'g'ri formatda")

    mark_receipt_received(payload.topup_id)

    caption = (
        f"🧾 <b>To'lov cheki</b> — so'rov #{topup['id']}\n"
        f"👤 Foydalanuvchi: {user['user_id']} (@{user.get('username') or '—'})\n"
        f"💰 Summa: {topup['amount']:,.0f} so'm\n"
        + (f"📦 Buyurtma: {topup['package_name']} (Player ID: {topup['player_id']})\n" if topup.get("package_id") else "")
        + f"\nTasdiqlash uchun: /approve {topup['id']}\n(yoki admin panelda tasdiqlang)"
    )
    file_input = BufferedInputFile(image_bytes, filename=f"chek_{topup['id']}.jpg")
    for admin_id in ADMIN_IDS:
        try:
            await bot.send_photo(admin_id, file_input, caption=caption)
        except Exception as e:
            logger.warning(f"Adminga chek yuborilmadi: {e}")

    return {"ok": True, "message": "Chek yuborildi, admin tekshirgach balansingiz to'ladi."}


# ------------------------------- Yordam (2 admin bilan) -------------------------------

@app.get("/api/support/admins")
def api_support_admins():
    return {"admins": [{"id": c["id"], "name": c["name"], "emoji": c["emoji"]} for c in ADMIN_CONTACTS]}


class SupportMessageRequest(BaseModel):
    message: str
    target_admin_id: int | None = None


@app.post("/api/support/send")
async def api_support_send(payload: SupportMessageRequest, x_telegram_init_data: str = Header(default="")):
    user = get_user_from_header(x_telegram_init_data)
    text = payload.message.strip()
    if not text:
        raise HTTPException(status_code=400, detail="Xabar bo'sh bo'lishi mumkin emas")
    add_support_message(user["user_id"], "user", text, payload.target_admin_id)

    target_ids = [payload.target_admin_id] if payload.target_admin_id in ADMIN_IDS else ADMIN_IDS
    admin_name = next((c["name"] for c in ADMIN_CONTACTS if c["id"] == payload.target_admin_id), "")
    for admin_id in target_ids:
        try:
            await bot.send_message(
                admin_id,
                f"💬 <b>Yordam so'rovi</b>{f' ({admin_name})' if admin_name else ''}\n"
                f"👤 {user['user_id']} (@{user.get('username') or '—'})\n\n{text}\n\n"
                f"Javob: /reply {user['user_id']} <matn>",
            )
        except Exception as e:
            logger.warning(f"Adminga yordam xabari yuborilmadi: {e}")
    return {"ok": True}


@app.get("/api/support/messages")
def api_support_messages(since: int = 0, x_telegram_init_data: str = Header(default="")):
    user = get_user_from_header(x_telegram_init_data)
    return {"messages": get_support_messages(user["user_id"], since)}


# =====================================================================
# VEB ADMIN PANEL
# =====================================================================

@app.get("/admin", response_class=HTMLResponse)
def admin_panel(token: str = ""):
    check_admin_token(token)
    topups = get_pending_topups()
    orders = get_pending_orders()
    stats = get_stats()

    def topup_row(t):
        receipt = "✅" if t["has_receipt"] else "❌ chek yo'q"
        extra = f"{t['package_name']} (Player ID: {t['player_id']})" if t.get("package_id") else "Oddiy to'ldirish"
        btn = (
            f'<button onclick="approveTopup({t["id"]})" class="btn">Tasdiqlash</button>'
            if t["has_receipt"] else '<span class="muted">Chekni kuting</span>'
        )
        return (
            f'<tr><td>#{t["id"]}</td><td>{t["user_id"]}</td><td>{t["amount"]:,.0f} so\'m</td>'
            f'<td>{receipt}</td><td>{extra}</td><td>{btn}</td></tr>'
        )

    def order_row(o):
        return (
            f'<tr><td>#{o["id"]}</td><td>{o["user_id"]}</td><td>{o["package_name"]}</td>'
            f'<td>{o["player_id"]}</td><td>{o["status"]}</td>'
            f'<td><button onclick="completeOrder({o["id"]})" class="btn">Bajarildi</button></td></tr>'
        )

    html = ADMIN_HTML_TEMPLATE
    html = html.replace("__TOKEN__", token)
    html = html.replace("__USERS__", str(stats["users"]))
    html = html.replace("__BALANCE__", f'{stats["total_balance"]:,.0f}')
    html = html.replace("__PENDING_TOPUPS__", str(stats["pending_topups"]))
    html = html.replace("__PENDING_ORDERS__", str(stats["pending_orders"]))
    html = html.replace("__TOPUP_ROWS__", "".join(topup_row(t) for t in topups) or '<tr><td colspan="6" class="muted">Bo\'sh</td></tr>')
    html = html.replace("__ORDER_ROWS__", "".join(order_row(o) for o in orders) or '<tr><td colspan="6" class="muted">Bo\'sh</td></tr>')
    return HTMLResponse(html)


@app.post("/admin/api/approve-topup")
async def admin_approve_topup(request: Request):
    body = await request.json()
    check_admin_token(body.get("token", ""))
    topup = get_topup(int(body["topup_id"]))
    if not topup:
        raise HTTPException(status_code=404, detail="Topilmadi")
    if topup["status"] == "paid":
        return {"ok": True, "message": "Allaqachon tasdiqlangan"}
    if not topup["has_receipt"]:
        raise HTTPException(status_code=400, detail="Chek hali yuborilmagan")
    set_topup_status(topup["id"], "paid")
    await finalize_topup_approval(topup)
    return {"ok": True}


@app.post("/admin/api/complete-order")
async def admin_complete_order(request: Request):
    body = await request.json()
    check_admin_token(body.get("token", ""))
    order = set_order_status(int(body["order_id"]), "completed")
    if not order:
        raise HTTPException(status_code=404, detail="Topilmadi")
    try:
        await bot.send_message(order["user_id"], f"🎉 Buyurtmangiz ({order['package_name']}) UC hisobingizga yuklandi!")
    except Exception:
        pass
    return {"ok": True}


ADMIN_HTML_TEMPLATE = '''<!DOCTYPE html>
<html lang="uz"><head><meta charset="UTF-8"><title>UC Shop — Admin panel</title>
<style>
body{background:#0a0c10;color:#f5f6f8;font-family:Inter,Arial,sans-serif;margin:0;padding:24px;}
h1{font-size:20px;} h2{font-size:15px;color:#9aa1ac;text-transform:uppercase;margin-top:32px;}
.stat-grid{display:flex;gap:12px;margin:16px 0;flex-wrap:wrap;}
.stat{background:#14171d;border:1px solid #262b35;border-radius:12px;padding:14px 20px;}
.stat b{display:block;font-size:22px;color:#f4b740;}
table{width:100%;border-collapse:collapse;margin-top:10px;}
th,td{padding:10px;border-bottom:1px solid #262b35;text-align:left;font-size:13.5px;}
th{color:#9aa1ac;font-weight:600;}
.btn{background:#f4b740;color:#201705;border:none;padding:8px 14px;border-radius:8px;font-weight:700;cursor:pointer;}
.muted{color:#5c6270;}
</style></head>
<body>
<h1>🛠 UC Shop — Admin panel</h1>
<div class="stat-grid">
  <div class="stat"><b>__USERS__</b>Foydalanuvchilar</div>
  <div class="stat"><b>__BALANCE__</b>Umumiy balans (so'm)</div>
  <div class="stat"><b>__PENDING_TOPUPS__</b>Kutilayotgan to'lovlar</div>
  <div class="stat"><b>__PENDING_ORDERS__</b>Kutilayotgan buyurtmalar</div>
</div>

<h2>💳 Kutilayotgan to'lovlar</h2>
<table><tr><th>ID</th><th>User</th><th>Summa</th><th>Chek</th><th>Izoh</th><th></th></tr>__TOPUP_ROWS__</table>

<h2>🎮 Kutilayotgan UC buyurtmalar</h2>
<table><tr><th>ID</th><th>User</th><th>Paket</th><th>Player ID</th><th>Holat</th><th></th></tr>__ORDER_ROWS__</table>

<script>
const TOKEN = "__TOKEN__";
async function approveTopup(id){
  const res = await fetch("/admin/api/approve-topup", {method:"POST", headers:{"Content-Type":"application/json"}, body: JSON.stringify({token: TOKEN, topup_id: id})});
  if(res.ok){ alert("Tasdiqlandi!"); location.reload(); } else { const d = await res.json(); alert("Xato: " + d.detail); }
}
async function completeOrder(id){
  const res = await fetch("/admin/api/complete-order", {method:"POST", headers:{"Content-Type":"application/json"}, body: JSON.stringify({token: TOKEN, order_id: id})});
  if(res.ok){ alert("Bajarildi deb belgilandi!"); location.reload(); } else { const d = await res.json(); alert("Xato: " + d.detail); }
}
</script>
</body></html>'''


# =====================================================================
# MINI APP FRONTEND (HTML/CSS/JS)
# =====================================================================

INDEX_HTML = '''<!DOCTYPE html>
<html lang="uz">
<head>
<meta charset="UTF-8" />
<meta name="viewport" content="width=device-width, initial-scale=1.0, viewport-fit=cover, user-scalable=no" />
<title>UC Shop</title>
<link rel="preconnect" href="https://fonts.googleapis.com">
<link href="https://fonts.googleapis.com/css2?family=Sora:wght@600;700;800&family=Inter:wght@400;500;600;700&display=swap" rel="stylesheet">
<link rel="stylesheet" href="/style.css" />
<script src="https://telegram.org/js/telegram-web-app.js"></script>
</head>
<body>
<div id="app">
  <header class="topbar">
    <div class="brand"><span class="brand-mark">⬢</span><span class="brand-name">UC<span class="accent">SHOP</span></span></div>
    <div class="balance-pill" id="balancePill"><span class="coin">◈</span><span id="balanceValue">0</span><span class="som">so'm</span></div>
  </header>

  <main class="pages">

    <!-- ============ BOSH SAHIFA: Do'kon -> Savat -> O'yinlar ============ -->
    <section class="page active" id="page-home">

      <div class="hero-card">
        <div class="hero-label">Balansingiz</div>
        <div class="hero-balance"><span id="heroBalance">0</span> <small>so'm</small></div>
        <div class="hero-actions">
          <button class="btn btn-primary" data-goto="page-deposit">+ Hisobni to'ldirish</button>
          <button class="btn-link" data-goto="page-promo">🏷️ Promokodim bor</button>
        </div>
      </div>

      <!-- 1-QATOR: DO'KON -->
      <div class="section-title">🛒 UC Do'kon</div>
      <input class="input" id="playerIdInput" placeholder="🎮 Player ID (masalan: 512xxxxxxx)" />
      <div class="store-grid" id="storeGrid"></div>

      <!-- 2-QATOR: SAVAT -->
      <div class="section-title">🧺 Savat (<span id="cartCount">0</span>)</div>
      <div id="cartList" class="cart-list"><div class="muted" id="cartEmptyMsg">Savat bo'sh — yuqoridan paket qo'shing</div></div>
      <div class="cart-total" id="cartTotal" hidden></div>
      <button class="btn btn-primary full" id="checkoutBtn" hidden>Balansdan to'lash</button>
      <div class="notice" id="cartNotice" hidden></div>

      <!-- 3-QATOR: O'YINLAR -->
      <div class="section-title">🎁 O'yinlar — Sandiq ochish</div>
      <p class="muted">Sandiqni oching va bonus balansni yutib oling!</p>
      <div class="reel-wrap" id="reelWrap" hidden><div class="reel-marker"></div><div class="reel" id="reel"></div></div>
      <div class="case-grid" id="caseGrid"></div>
      <div class="result-banner" id="caseResult" hidden></div>

      <div class="quick-grid">
        <button class="quick-tile" data-goto="page-bonus"><span class="quick-icon">🎡</span><span>Bonus g'ildirak</span></button>
        <button class="quick-tile" data-goto="page-referral"><span class="quick-icon">🤝</span><span>Referal</span></button>
      </div>
    </section>

    <!-- ============ BONUS G'ILDIRAK ============ -->
    <section class="page" id="page-bonus">
      <div class="page-header"><button class="back-btn" data-goto="page-home">←</button><h2>Bonus g'ildirak</h2></div>
      <p class="muted">Har bir tasdiqlangan to'lovdan keyin 1 ta bepul aylanish olasiz!</p>
      <div class="spins-badge">🎁 Bepul aylanishlar: <b id="freeSpinsCount">0</b></div>
      <div class="reel-wrap" id="bonusReelWrap" hidden><div class="reel-marker"></div><div class="reel" id="bonusReel"></div></div>
      <button class="btn btn-primary full" id="spinBtn">🎡 Aylantirish</button>
      <div class="result-banner" id="bonusResult" hidden></div>
    </section>

    <!-- ============ PROMOKOD ============ -->
    <section class="page" id="page-promo">
      <div class="page-header"><button class="back-btn" data-goto="page-home">←</button><h2>Promokod</h2></div>
      <p class="muted">Promokodingiz bo'lsa, shu yerga kiriting va bonus balans oling.</p>
      <input class="input" id="promoInput" placeholder="Masalan: SALOM10" style="text-transform:uppercase" />
      <button class="btn btn-primary full" id="promoSubmit">Aktivlashtirish</button>
      <div class="notice" id="promoNotice" hidden></div>
    </section>

    <!-- ============ REFERRAL ============ -->
    <section class="page" id="page-referral">
      <div class="page-header"><button class="back-btn" data-goto="page-home">←</button><h2>Referal dastur</h2></div>
      <div class="ref-card"><div class="ref-percent">5%</div><div class="muted">Har bir taklif qilingan do'stingiz hisobini to'ldirganda, summaning 5% i sizning balansingizga avtomatik qo'shiladi!</div></div>
      <div class="ref-link-box"><input class="input" id="refLinkInput" readonly /><button class="btn btn-secondary" id="refCopyBtn">Nusxalash</button></div>
      <div class="stat-row">
        <div class="stat-box"><div class="stat-value" id="refCount">0</div><div class="stat-label">Taklif qilingan do'stlar</div></div>
        <div class="stat-box"><div class="stat-value" id="refEarned">0</div><div class="stat-label">Jami ishlangan (so'm)</div></div>
      </div>
    </section>

    <!-- ============ DEPOSIT ============ -->
    <section class="page" id="page-deposit">
      <div class="page-header"><button class="back-btn" data-goto="page-home">←</button><h2>Hisobni to'ldirish</h2></div>
      <div class="tab-switch"><button class="tab-btn active" data-tab="card">💳 Karta</button><button class="tab-btn" data-tab="stars">⭐ Stars</button></div>

      <div class="tab-panel active" id="tab-card">
        <input class="input" id="cardAmountInput" type="number" placeholder="Summa: 1 000 — 300 000 so'm" />
        <button class="btn btn-primary full" id="showCardBtn">Kartani ko'rsatish</button>

        <div id="cardInfoSection" hidden>
          <div class="card-display">
            <div class="card-display-label">Shu kartaga o'tkazing:</div>
            <div class="card-number" id="cardNumberText">—</div>
            <div class="card-owner" id="cardOwnerText">—</div>
          </div>
          <button class="btn btn-primary full" id="iPaidBtn">✅ To'lov qildim</button>
        </div>

        <div id="receiptSection" hidden>
          <p class="muted">📸 Endi to'lov skrinshotini yuklang (majburiy) — shundan keyingina admin tasdiqlaydi:</p>
          <input type="file" accept="image/*" id="receiptFileInput" class="input" />
          <button class="btn btn-primary full" id="receiptUploadBtn">Skrinshotni yuborish</button>
          <div class="notice" id="receiptNotice" hidden></div>
        </div>
      </div>

      <div class="tab-panel" id="tab-stars">
        <input class="input" id="starsAmountInput" type="number" placeholder="Summa (so'm), Stars'ga avtomatik aylantiriladi" />
        <button class="btn btn-primary full" id="starsDepositBtn">⭐ Stars orqali to'lash</button>
      </div>
    </section>

    <!-- ============ YORDAM: 2 admin tanlash + chat ============ -->
    <section class="page" id="page-support">
      <div class="page-header"><button class="back-btn" data-goto="page-home">←</button><h2>Yordam</h2></div>

      <div id="adminPickerView">
        <p class="muted">Kimga yozmoqchisiz?</p>
        <div id="adminList" class="admin-list"></div>
      </div>

      <div id="chatView" hidden>
        <button class="back-btn" id="backToAdminsBtn" style="margin-bottom:12px">← Adminlar</button>
        <div class="chat-box" id="chatBox"></div>
        <div class="chat-input-row"><input class="input" id="chatInput" placeholder="Xabar yozing..." /><button class="btn btn-primary" id="chatSendBtn">➤</button></div>
      </div>
    </section>

  </main>

  <nav class="bottom-nav">
    <button class="nav-btn active" data-goto="page-home"><span>🏠</span><small>Bosh sahifa</small></button>
    <button class="nav-btn" data-goto="page-bonus"><span>🎡</span><small>Bonus</small></button>
    <button class="nav-btn" data-goto="page-referral"><span>🤝</span><small>Referal</small></button>
    <button class="nav-btn" data-goto="page-deposit"><span>💳</span><small>To'ldirish</small></button>
    <button class="nav-btn" data-goto="page-support"><span>💬</span><small>Yordam</small></button>
  </nav>
</div>
<script src="/app.js"></script>
</body></html>'''


STYLE_CSS = ''':root{
  --bg:#0a0c10; --surface:#14171d; --surface-2:#1b1f27; --border:#262b35;
  --text:#f5f6f8; --text-muted:#9aa1ac; --gold:#f4b740; --violet:#8b5cf6;
  --green:#34d399; --red:#f2545b; --font-display:"Sora",sans-serif; --font-body:"Inter",sans-serif;
}
*{box-sizing:border-box;}
html,body{margin:0;padding:0;background:var(--bg);color:var(--text);font-family:var(--font-body);-webkit-tap-highlight-color:transparent;overscroll-behavior:none;}
#app{max-width:560px;margin:0 auto;min-height:100vh;display:flex;flex-direction:column;padding-bottom:78px;}
.topbar{display:flex;align-items:center;justify-content:space-between;padding:16px 18px 10px;position:sticky;top:0;background:linear-gradient(180deg,var(--bg) 70%,transparent);z-index:10;}
.brand{display:flex;align-items:center;gap:8px;font-family:var(--font-display);font-weight:800;font-size:18px;}
.brand-mark{color:var(--gold);font-size:20px;} .brand-name .accent{color:var(--gold);}
.balance-pill{display:flex;align-items:center;gap:6px;background:var(--surface);border:1px solid var(--border);padding:8px 14px;border-radius:999px;font-family:var(--font-display);font-weight:700;font-size:14px;}
.balance-pill .coin{color:var(--gold);} .balance-pill .som{color:var(--text-muted);font-weight:500;font-size:12px;}
.pages{flex:1;padding:4px 18px 24px;}
.page{display:none;animation:fadein .18s ease;} .page.active{display:block;}
@keyframes fadein{from{opacity:0;transform:translateY(6px);}to{opacity:1;transform:translateY(0);}}
.page-header{display:flex;align-items:center;gap:12px;margin:6px 0 14px;}
.page-header h2{font-family:var(--font-display);font-size:20px;margin:0;}
.back-btn{background:var(--surface);border:1px solid var(--border);color:var(--text);width:36px;height:36px;border-radius:10px;font-size:16px;cursor:pointer;}
.muted{color:var(--text-muted);font-size:13.5px;line-height:1.5;margin:0 0 14px;}
.hero-card{background:radial-gradient(120% 160% at 0% 0%,rgba(139,92,246,.25),transparent 60%),var(--surface);border:1px solid var(--border);border-radius:20px;padding:22px;margin:10px 0 24px;}
.hero-label{color:var(--text-muted);font-size:13px;margin-bottom:6px;}
.hero-balance{font-family:var(--font-display);font-size:34px;font-weight:800;color:var(--gold);}
.hero-balance small{font-size:15px;color:var(--text-muted);font-weight:600;}
.hero-actions{margin-top:16px;display:flex;align-items:center;gap:14px;flex-wrap:wrap;}
.btn{border:none;border-radius:12px;padding:13px 18px;font-family:var(--font-body);font-weight:700;font-size:14.5px;cursor:pointer;transition:transform .08s ease;}
.btn:active{transform:scale(.97);}
.btn-primary{background:var(--gold);color:#201705;}
.btn-secondary{background:var(--surface-2);color:var(--text);border:1px solid var(--border);}
.btn.full{width:100%;margin-top:12px;}
.btn-link{background:none;border:none;color:var(--gold);font-weight:600;font-size:13px;cursor:pointer;text-decoration:underline;}
.section-title{font-family:var(--font-display);font-weight:800;font-size:16px;margin:26px 0 12px;color:var(--text);letter-spacing:.2px;}
.quick-grid{display:grid;grid-template-columns:1fr 1fr;gap:12px;margin:26px 0 6px;}
.quick-tile{background:var(--surface);border:1px solid var(--border);border-radius:16px;padding:18px 10px;display:flex;flex-direction:column;align-items:center;gap:8px;color:var(--text);font-weight:600;font-size:13.5px;cursor:pointer;}
.quick-tile:active{transform:scale(.97);} .quick-icon{font-size:26px;}
.input{width:100%;background:var(--surface);border:1px solid var(--border);color:var(--text);border-radius:12px;padding:13px 14px;font-size:14.5px;margin-bottom:12px;font-family:var(--font-body);}
.input::placeholder{color:#5c6270;}
.store-grid{display:flex;flex-direction:column;gap:10px;}
.store-item{background:var(--surface);border:1px solid var(--border);border-radius:14px;padding:14px 16px;display:flex;align-items:center;justify-content:space-between;}
.store-item .name{font-weight:700;font-family:var(--font-display);font-size:15px;}
.store-item .price{color:var(--gold);font-weight:700;font-size:14px;}
.store-item .actions{display:flex;gap:6px;margin-top:6px;}
.store-item .actions button{padding:8px 10px;font-size:12px;border-radius:8px;}
.cart-list{display:flex;flex-direction:column;gap:8px;}
.cart-item{background:var(--surface);border:1px solid var(--border);border-radius:12px;padding:12px 14px;display:flex;justify-content:space-between;align-items:center;}
.cart-total{font-family:var(--font-display);font-weight:800;font-size:18px;color:var(--gold);margin:14px 0 4px;}
.case-grid{display:flex;flex-direction:column;gap:12px;}
.case-item{border-radius:16px;padding:18px;display:flex;align-items:center;justify-content:space-between;cursor:pointer;border:1px solid var(--border);position:relative;overflow:hidden;background:var(--surface);}
.case-item::before{content:"";position:absolute;top:0;left:0;width:6px;height:100%;background:var(--case-color,var(--gold));}
.case-item .name{font-family:var(--font-display);font-weight:800;font-size:16px;}
.case-item .price{color:var(--violet);font-weight:700;font-size:13.5px;margin-top:4px;}
.case-item .open-btn{background:var(--violet);color:#fff;border:none;border-radius:10px;padding:11px 18px;font-weight:700;}
.reel-wrap{position:relative;overflow:hidden;height:92px;background:var(--surface);border:1px solid var(--border);border-radius:14px;margin-bottom:16px;}
.reel-marker{position:absolute;left:50%;top:0;bottom:0;width:3px;background:var(--gold);transform:translateX(-50%);z-index:2;}
.reel{position:absolute;top:0;left:0;height:100%;display:flex;align-items:center;will-change:transform;}
.reel-item{width:84px;height:72px;margin:0 6px;background:var(--surface-2);border:1px solid var(--border);border-radius:12px;display:flex;flex-direction:column;align-items:center;justify-content:center;font-family:var(--font-display);font-weight:700;flex-shrink:0;}
.result-banner{margin-top:4px;text-align:center;padding:16px;border-radius:14px;font-family:var(--font-display);font-weight:700;font-size:16px;background:var(--surface);border:1px solid var(--gold);color:var(--gold);}
.spins-badge{background:var(--surface);border:1px solid var(--border);border-radius:14px;padding:14px;text-align:center;margin-bottom:16px;font-weight:700;}
.ref-card{background:linear-gradient(135deg,rgba(244,183,64,.15),rgba(139,92,246,.1));border:1px solid var(--border);border-radius:18px;padding:20px;display:flex;gap:16px;align-items:center;margin-bottom:16px;}
.ref-percent{font-family:var(--font-display);font-size:36px;font-weight:800;color:var(--gold);}
.ref-link-box{display:flex;gap:8px;} .ref-link-box .input{margin-bottom:0;}
.stat-row{display:grid;grid-template-columns:1fr 1fr;gap:12px;margin-top:16px;}
.stat-box{background:var(--surface);border:1px solid var(--border);border-radius:14px;padding:16px;text-align:center;}
.stat-value{font-family:var(--font-display);font-size:22px;font-weight:800;color:var(--gold);}
.stat-label{font-size:12px;color:var(--text-muted);margin-top:4px;}
.tab-switch{display:flex;gap:8px;margin-bottom:16px;}
.tab-btn{flex:1;background:var(--surface);border:1px solid var(--border);color:var(--text-muted);padding:12px;border-radius:12px;font-weight:700;cursor:pointer;}
.tab-btn.active{background:var(--gold);color:#201705;border-color:var(--gold);}
.tab-panel{display:none;} .tab-panel.active{display:block;}
.card-display{background:linear-gradient(135deg,#1b1f27,#14171d);border:1px solid var(--gold);border-radius:16px;padding:20px;margin:14px 0;text-align:center;}
.card-display-label{color:var(--text-muted);font-size:12.5px;margin-bottom:8px;}
.card-number{font-family:var(--font-display);font-size:22px;font-weight:800;letter-spacing:2px;color:var(--gold);}
.card-owner{color:var(--text-muted);font-size:13px;margin-top:6px;}
.notice{margin-top:12px;padding:12px 14px;border-radius:12px;background:var(--surface-2);border:1px solid var(--border);font-size:13px;color:var(--text-muted);line-height:1.5;}
.admin-list{display:flex;flex-direction:column;gap:12px;}
.admin-card{background:var(--surface);border:1px solid var(--border);border-radius:16px;padding:16px;display:flex;align-items:center;gap:14px;}
.admin-avatar{width:52px;height:52px;border-radius:50%;background:var(--surface-2);display:flex;align-items:center;justify-content:center;font-size:26px;flex-shrink:0;}
.admin-name{font-weight:700;font-family:var(--font-display);font-size:15px;}
.admin-card button{margin-left:auto;padding:10px 16px;}
.chat-box{display:flex;flex-direction:column;gap:8px;min-height:280px;max-height:50vh;overflow-y:auto;padding:4px 2px 12px;}
.chat-msg{max-width:78%;padding:10px 13px;border-radius:14px;font-size:13.5px;line-height:1.4;}
.chat-msg.user{align-self:flex-end;background:var(--gold);color:#201705;border-bottom-right-radius:4px;}
.chat-msg.admin{align-self:flex-start;background:var(--surface);border:1px solid var(--border);border-bottom-left-radius:4px;}
.chat-input-row{display:flex;gap:8px;} .chat-input-row .input{margin-bottom:0;} .chat-input-row .btn{flex-shrink:0;}
.bottom-nav{position:fixed;bottom:0;left:50%;transform:translateX(-50%);width:100%;max-width:560px;background:var(--surface);border-top:1px solid var(--border);display:flex;justify-content:space-around;padding:8px 4px calc(8px + env(safe-area-inset-bottom));z-index:20;}
.nav-btn{background:none;border:none;color:var(--text-muted);display:flex;flex-direction:column;align-items:center;gap:3px;font-size:10.5px;padding:4px 8px;cursor:pointer;font-family:var(--font-body);}
.nav-btn span{font-size:19px;} .nav-btn.active{color:var(--gold);}
'''


APP_JS = '''
const tg = window.Telegram?.WebApp;
if (tg) { tg.ready(); tg.expand(); try{ tg.setHeaderColor("#0a0c10"); tg.setBackgroundColor("#0a0c10"); }catch(e){} }
const initData = tg?.initData || "";

async function api(path, options = {}) {
  const res = await fetch(path, { ...options, headers: { "Content-Type": "application/json", "X-Telegram-Init-Data": initData, ...(options.headers||{}) } });
  const data = await res.json().catch(() => ({}));
  if (!res.ok) throw new Error(data.detail || "Xatolik yuz berdi");
  return data;
}
function formatNum(n){ return Math.round(n).toLocaleString("ru-RU"); }
function toast(msg){ if (tg?.showPopup) tg.showPopup({message: msg}); else alert(msg); }

function goto(pageId){
  document.querySelectorAll(".page").forEach(p=>p.classList.remove("active"));
  document.getElementById(pageId).classList.add("active");
  document.querySelectorAll(".nav-btn").forEach(b=>b.classList.toggle("active", b.dataset.goto===pageId));
  if (pageId === "page-support") loadSupport();
}
document.querySelectorAll("[data-goto]").forEach(el=>el.addEventListener("click", ()=>goto(el.dataset.goto)));

let currentBalance = 0;
function setBalance(v){ currentBalance = v; document.getElementById("balanceValue").textContent = formatNum(v); document.getElementById("heroBalance").textContent = formatNum(v); }

async function loadMe(){
  try{ const me = await api("/api/me"); setBalance(me.balance); document.getElementById("freeSpinsCount").textContent = me.free_spins; }
  catch(e){ console.error(e); }
}

// ---------------- Do'kon + savat (bitta sahifada) ----------------
let CART = [];
async function loadStore(){
  const { packages } = await api("/api/store");
  const grid = document.getElementById("storeGrid");
  grid.innerHTML = "";
  packages.forEach(p=>{
    const el = document.createElement("div");
    el.className = "store-item";
    el.innerHTML = `<div><div class="name">${p.name}</div><div class="price">${formatNum(p.price)} so'm</div>
      <div class="actions"><button class="btn btn-secondary" data-act="cart">🧺 Savatga</button><button class="btn btn-primary" data-act="card">💳 Karta orqali</button></div></div>`;
    el.querySelector('[data-act="cart"]').addEventListener("click", ()=>addToCart(p));
    el.querySelector('[data-act="card"]').addEventListener("click", ()=>buyWithCard(p));
    grid.appendChild(el);
  });
}

function addToCart(pkg){
  const playerId = document.getElementById("playerIdInput").value.trim();
  if (!playerId){ toast("Avval Player ID kiriting"); return; }
  CART.push({ package_id: pkg.id, name: pkg.name, price: pkg.price, player_id: playerId });
  document.getElementById("cartCount").textContent = CART.length;
  renderCart();
  toast(`✅ ${pkg.name} savatga qo'shildi`);
}

function renderCart(){
  const list = document.getElementById("cartList");
  const totalEl = document.getElementById("cartTotal");
  const checkoutBtn = document.getElementById("checkoutBtn");
  const emptyMsg = document.getElementById("cartEmptyMsg");
  list.innerHTML = "";
  if (!CART.length){
    list.appendChild(emptyMsg);
    totalEl.hidden = true; checkoutBtn.hidden = true;
    return;
  }
  let total = 0;
  CART.forEach((item, idx)=>{
    total += item.price;
    const el = document.createElement("div");
    el.className = "cart-item";
    el.innerHTML = `<div><b>${item.name}</b><br><span class="muted">Player ID: ${item.player_id}</span></div>
      <div style="text-align:right">${formatNum(item.price)} so'm<br><button class="btn btn-secondary" style="padding:6px 10px;font-size:11px;margin-top:4px">O'chirish</button></div>`;
    el.querySelector("button").addEventListener("click", ()=>{ CART.splice(idx,1); document.getElementById("cartCount").textContent=CART.length; renderCart(); });
    list.appendChild(el);
  });
  totalEl.hidden = false; totalEl.textContent = `Jami: ${formatNum(total)} so'm`;
  checkoutBtn.hidden = false;
}

document.getElementById("checkoutBtn").addEventListener("click", async ()=>{
  const notice = document.getElementById("cartNotice");
  if (!CART.length){ toast("Savat bo'sh"); return; }
  try{
    const res = await api("/api/store/checkout", { method:"POST", body: JSON.stringify({ items: CART.map(c=>({package_id:c.package_id, player_id:c.player_id})) }) });
    setBalance(res.new_balance);
    CART = [];
    document.getElementById("cartCount").textContent = 0;
    renderCart();
    notice.hidden = false;
    notice.textContent = "✅ Buyurtma(lar) qabul qilindi! Tez orada UC hisobingizga tushadi.";
  }catch(e){ notice.hidden=false; notice.textContent = "❗️ " + e.message; }
});

let pendingPackage = null;
async function buyWithCard(pkg){
  const playerId = document.getElementById("playerIdInput").value.trim();
  if (!playerId){ toast("Avval Player ID kiriting"); return; }
  pendingPackage = { package_id: pkg.id, player_id: playerId };
  goto("page-deposit");
  document.querySelector('.tab-btn[data-tab="card"]').click();
  document.getElementById("cardAmountInput").value = pkg.price;
  toast(`${pkg.name} uchun ${formatNum(pkg.price)} so'm — kartani ko'rsatish tugmasini bosing`);
}

// ---------------- Sandiqlar ----------------
async function loadCases(){
  const { cases } = await api("/api/cases");
  const grid = document.getElementById("caseGrid");
  grid.innerHTML = "";
  cases.forEach(c=>{
    const el = document.createElement("div");
    el.className = "case-item";
    el.style.setProperty("--case-color", c.color || "var(--gold)");
    el.innerHTML = `<div><div class="name">${c.name}</div><div class="price">${formatNum(c.price)} so'm</div></div><button class="open-btn">Ochish</button>`;
    el.querySelector(".open-btn").addEventListener("click", ()=>openCase(c));
    grid.appendChild(el);
  });
}

function buildReel(reelId, wrapId, items, winningItem){
  const reel = document.getElementById(reelId);
  reel.innerHTML = ""; reel.style.transition = "none"; reel.style.transform = "translateX(0px)";
  const ITEM_WIDTH = 96, TOTAL_ITEMS = 40, WIN_INDEX = 33;
  for (let i=0;i<TOTAL_ITEMS;i++){
    const it = (i===WIN_INDEX) ? winningItem : items[Math.floor(Math.random()*items.length)];
    const div = document.createElement("div");
    div.className = "reel-item";
    div.style.color = it.amount > 0 ? "var(--gold)" : "var(--text-muted)";
    div.innerHTML = `<div>${it.icon || ""}</div><div>${it.amount>0?formatNum(it.amount):"0"}</div>`;
    reel.appendChild(div);
  }
  const wrapWidth = document.getElementById(wrapId).offsetWidth;
  const targetOffset = WIN_INDEX*ITEM_WIDTH + ITEM_WIDTH/2 - wrapWidth/2;
  requestAnimationFrame(()=>{
    reel.style.transform = "translateX(0px)";
    requestAnimationFrame(()=>{
      reel.style.transition = "transform 3.2s cubic-bezier(0.12,0.85,0.15,1)";
      reel.style.transform = `translateX(-${targetOffset}px)`;
    });
  });
}

async function openCase(caseObj){
  const resultBanner = document.getElementById("caseResult");
  const reelWrap = document.getElementById("reelWrap");
  resultBanner.hidden = true;
  let res;
  try{ res = await api("/api/cases/open", { method:"POST", body: JSON.stringify({case_id: caseObj.id}) }); }
  catch(e){ toast("❗️ " + e.message); return; }
  reelWrap.hidden = false;
  buildReel("reel", "reelWrap", caseObj.items, res.prize);
  setTimeout(()=>{
    setBalance(res.new_balance);
    resultBanner.hidden = false;
    if (res.prize.amount > 0){ resultBanner.textContent = `🎉 ${res.prize.icon} ${res.prize.label}: +${formatNum(res.prize.amount)} so'm!`; resultBanner.style.color="var(--gold)"; resultBanner.style.borderColor="var(--gold)"; }
    else { resultBanner.textContent = `😔 ${res.prize.label}`; resultBanner.style.color="var(--text-muted)"; resultBanner.style.borderColor="var(--border)"; }
  }, 3400);
}

// ---------------- Bonus g'ildirak ----------------
let WHEEL_CACHE = [];
async function loadBonus(){
  const res = await api("/api/bonus/status");
  document.getElementById("freeSpinsCount").textContent = res.free_spins;
  WHEEL_CACHE = res.wheel;
}
document.getElementById("spinBtn").addEventListener("click", async ()=>{
  const resultBanner = document.getElementById("bonusResult");
  const reelWrap = document.getElementById("bonusReelWrap");
  resultBanner.hidden = true;
  let res;
  try{ res = await api("/api/bonus/spin", {method:"POST"}); }
  catch(e){ toast("❗️ " + e.message); return; }
  reelWrap.hidden = false;
  buildReel("bonusReel", "bonusReelWrap", WHEEL_CACHE, res.prize);
  setTimeout(()=>{
    setBalance(res.new_balance);
    document.getElementById("freeSpinsCount").textContent = Math.max(0, parseInt(document.getElementById("freeSpinsCount").textContent)-1);
    resultBanner.hidden = false;
    if (res.prize.amount > 0){ resultBanner.textContent = `🎉 ${res.prize.icon} ${res.prize.label}: +${formatNum(res.prize.amount)} so'm!`; resultBanner.style.color="var(--gold)"; resultBanner.style.borderColor="var(--gold)"; }
    else { resultBanner.textContent = `😔 ${res.prize.label}`; resultBanner.style.color="var(--text-muted)"; resultBanner.style.borderColor="var(--border)"; }
  }, 3400);
});

// ---------------- Promokod ----------------
document.getElementById("promoSubmit").addEventListener("click", async ()=>{
  const code = document.getElementById("promoInput").value.trim();
  const notice = document.getElementById("promoNotice");
  if (!code) return;
  try{ const res = await api("/api/promo/redeem", {method:"POST", body: JSON.stringify({code})}); setBalance(res.new_balance); notice.hidden=false; notice.textContent = `✅ ${formatNum(res.amount)} so'm hisobingizga qo'shildi!`; }
  catch(e){ notice.hidden=false; notice.textContent = "❗️ " + e.message; }
});

// ---------------- Referal ----------------
async function loadReferral(){
  const res = await api("/api/referral");
  document.getElementById("refLinkInput").value = res.link || "Bot username sozlanmagan";
  document.getElementById("refCount").textContent = res.count;
  document.getElementById("refEarned").textContent = formatNum(res.total_earned);
}
document.getElementById("refCopyBtn").addEventListener("click", ()=>{
  const input = document.getElementById("refLinkInput"); input.select();
  navigator.clipboard?.writeText(input.value).then(()=>toast("✅ Nusxalandi!"));
});

// ---------------- Deposit: karta ("Kartani ko'rsatish" -> "To'lov qildim" -> skrinshot) ----------------
document.querySelectorAll(".tab-btn").forEach(btn=>{
  btn.addEventListener("click", ()=>{
    document.querySelectorAll(".tab-btn").forEach(b=>b.classList.remove("active"));
    document.querySelectorAll(".tab-panel").forEach(p=>p.classList.remove("active"));
    btn.classList.add("active");
    document.getElementById("tab-"+btn.dataset.tab).classList.add("active");
  });
});

let currentTopupId = null;

document.getElementById("showCardBtn").addEventListener("click", async ()=>{
  const amount = parseFloat(document.getElementById("cardAmountInput").value);
  if (!amount || amount < 1000 || amount > 300000){ toast("Summa 1 000 dan 300 000 so'mgacha bo'lishi kerak"); return; }
  try{
    const body = { amount, method: "card" };
    if (pendingPackage){ body.package_id = pendingPackage.package_id; body.player_id = pendingPackage.player_id; }
    const res = await api("/api/deposit/request", { method:"POST", body: JSON.stringify(body) });
    currentTopupId = res.topup_id;
    document.getElementById("cardNumberText").textContent = res.card_number;
    document.getElementById("cardOwnerText").textContent = res.card_owner;
    document.getElementById("cardInfoSection").hidden = false;
    document.getElementById("receiptSection").hidden = true;
  }catch(e){ toast("❗️ " + e.message); }
});

document.getElementById("iPaidBtn").addEventListener("click", async ()=>{
  if (!currentTopupId){ return; }
  try{ await api("/api/deposit/mark-paid", { method:"POST", body: JSON.stringify({ topup_id: currentTopupId }) }); }catch(e){}
  document.getElementById("receiptSection").hidden = false;
  toast("📸 Endi to'lov skrinshotini yuklang");
});

document.getElementById("receiptUploadBtn").addEventListener("click", async ()=>{
  const fileInput = document.getElementById("receiptFileInput");
  const notice = document.getElementById("receiptNotice");
  if (!currentTopupId){ toast("Avval kartani ko'rsatish tugmasini bosing"); return; }
  if (!fileInput.files.length){ toast("Skrinshot tanlang"); return; }
  const file = fileInput.files[0];
  const reader = new FileReader();
  reader.onload = async ()=>{
    try{
      const res = await api("/api/deposit/upload-receipt", { method:"POST", body: JSON.stringify({ topup_id: currentTopupId, image_base64: reader.result }) });
      notice.hidden = false; notice.textContent = "✅ " + res.message;
      pendingPackage = null;
    }catch(e){ notice.hidden = false; notice.textContent = "❗️ " + e.message; }
  };
  reader.readAsDataURL(file);
});

document.getElementById("starsDepositBtn").addEventListener("click", async ()=>{
  const amount = parseFloat(document.getElementById("starsAmountInput").value);
  if (!amount || amount < 1000 || amount > 300000){ toast("Summa 1 000 dan 300 000 so'mgacha bo'lishi kerak"); return; }
  try{
    const body = { amount, method: "stars" };
    if (pendingPackage){ body.package_id = pendingPackage.package_id; body.player_id = pendingPackage.player_id; }
    const res = await api("/api/deposit/request", { method:"POST", body: JSON.stringify(body) });
    if (tg?.openInvoice){ tg.openInvoice(res.invoice_link, (status)=>{ if (status === "paid"){ toast("✅ To'lov muvaffaqiyatli!"); loadMe(); pendingPackage=null; } }); }
    else window.open(res.invoice_link, "_blank");
  }catch(e){ toast("❗️ " + e.message); }
});

// ---------------- Yordam: 2 admin tanlash + chat ----------------
let ADMINS_CACHE = [];
let selectedAdminId = null;

async function loadSupport(){
  document.getElementById("adminPickerView").hidden = false;
  document.getElementById("chatView").hidden = true;
  const res = await api("/api/support/admins");
  ADMINS_CACHE = res.admins;
  const list = document.getElementById("adminList");
  list.innerHTML = "";
  if (!ADMINS_CACHE.length){
    list.innerHTML = '<div class="muted">Hozircha admin sozlanmagan.</div>';
    return;
  }
  ADMINS_CACHE.forEach(a=>{
    const el = document.createElement("div");
    el.className = "admin-card";
    el.innerHTML = `<div class="admin-avatar">${a.emoji}</div><div class="admin-name">${a.name}</div><button class="btn btn-primary">Yozish</button>`;
    el.querySelector("button").addEventListener("click", ()=>openChatWith(a));
    list.appendChild(el);
  });
}

function openChatWith(admin){
  selectedAdminId = admin.id;
  document.getElementById("adminPickerView").hidden = true;
  document.getElementById("chatView").hidden = false;
  loadChat();
}
document.getElementById("backToAdminsBtn").addEventListener("click", ()=>{
  document.getElementById("adminPickerView").hidden = false;
  document.getElementById("chatView").hidden = true;
});

let lastMessageId = 0, chatPollTimer = null;
function renderMessages(messages){
  const box = document.getElementById("chatBox");
  messages.forEach(m=>{
    const div = document.createElement("div");
    div.className = "chat-msg " + (m.sender === "user" ? "user" : "admin");
    div.textContent = m.message;
    box.appendChild(div);
    lastMessageId = Math.max(lastMessageId, m.id);
  });
  box.scrollTop = box.scrollHeight;
}
async function loadChat(){
  try{ const res = await api("/api/support/messages?since=0"); document.getElementById("chatBox").innerHTML=""; lastMessageId=0; renderMessages(res.messages); }
  catch(e){ console.error(e); }
  if (!chatPollTimer){
    chatPollTimer = setInterval(async ()=>{
      if (!document.getElementById("page-support").classList.contains("active")) return;
      if (document.getElementById("chatView").hidden) return;
      try{ const res = await api(`/api/support/messages?since=${lastMessageId}`); renderMessages(res.messages); }catch(e){}
    }, 4000);
  }
}
document.getElementById("chatSendBtn").addEventListener("click", sendChatMessage);
document.getElementById("chatInput").addEventListener("keydown", (e)=>{ if(e.key==="Enter") sendChatMessage(); });
async function sendChatMessage(){
  const input = document.getElementById("chatInput");
  const text = input.value.trim();
  if (!text) return;
  input.value = "";
  try{
    await api("/api/support/send", {method:"POST", body: JSON.stringify({message:text, target_admin_id: selectedAdminId})});
    renderMessages([{id: ++lastMessageId + 999999, sender:"user", message:text}]);
  }catch(e){ toast("❗️ " + e.message); }
}

(async function init(){
  await loadMe();
  await Promise.all([loadStore(), loadCases(), loadReferral(), loadBonus()]);
  renderCart();
})();
'''


@app.get("/", response_class=HTMLResponse)
def serve_index():
    return HTMLResponse(INDEX_HTML)


@app.get("/style.css")
def serve_css():
    return Response(STYLE_CSS, media_type="text/css")


@app.get("/app.js")
def serve_js():
    return Response(APP_JS, media_type="application/javascript")


# =====================================================================
# ISHGA TUSHIRISH
# =====================================================================

async def main():
    if not BOT_TOKEN:
        raise RuntimeError("BOT_TOKEN topilmadi! .env faylini to'ldiring.")
    if not ADMIN_CONTACTS:
        logger.warning("Hech qanday admin sozlanmagan! ADMIN1_ID ni .env ga qo'shing.")

    dp = Dispatcher()
    dp.include_router(router)

    config = uvicorn.Config(app, host=HOST, port=PORT, log_level="info")
    server = uvicorn.Server(config)

    logger.info("Bot va server ishga tushmoqda...")
    await bot.delete_webhook(drop_pending_updates=True)
    await asyncio.gather(
        dp.start_polling(bot),
        server.serve(),
    )


if __name__ == "__main__":
    asyncio.run(main())
