# -*- coding: utf-8 -*-
"""
StudWorks — платформа выполнения студенческих работ (единый файл Flask).
Версия с интеграцией ЮKassa (Live), аватарами и исправленной пагинацией.
"""
import calendar as calmod
import csv
import hashlib
import hmac
import io
import json
import os
import re
import shutil
import sqlite3
import sys
import threading
import time
import uuid
from datetime import date, datetime, timedelta
from functools import wraps
from urllib.parse import urlencode

import flask
from flask import (Flask, Response, abort, flash, g, has_request_context, jsonify,
                   redirect, render_template, render_template_string, request, send_from_directory,
                   session, url_for)
from jinja2 import DictLoader
from markupsafe import Markup, escape
from werkzeug.security import check_password_hash, generate_password_hash

# === YOOKASSA INTEGRATION ===
try:
    from yookassa import Configuration, Payment
    YOOKASSA_AVAILABLE = True
except ImportError:
    YOOKASSA_AVAILABLE = False
    print("WARNING: yookassa SDK not installed. Run: pip install yookassa")

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DB_PATH = os.path.join(BASE_DIR, "studworks.db")
UPLOAD_DIR = os.path.join(BASE_DIR, "uploads")
AVATAR_DIR = os.path.join(UPLOAD_DIR, "avatars")
BACKUP_DIR = os.path.join(BASE_DIR, "backups")
FMT = "%Y-%m-%d %H:%M:%S"
PER_PAGE = 10
MIN_ROWS = int(os.environ.get("MIN_ROWS", "20"))
GEN_PASSWORD = "stud123"

# === YOOKASSA CREDENTIALS FROM ENVIRONMENT ===
YOOKASSA_SHOP_ID = os.environ.get("YOOKASSA_SHOP_ID", "1549302")
YOOKASSA_SECRET_KEY = os.environ.get("YOOKASSA_SECRET_KEY", "")
if not YOOKASSA_SECRET_KEY:
    print("ERROR: YOOKASSA_SECRET_KEY not set in environment variables!")
    print("Run: export YOOKASSA_SECRET_KEY=live_...")
    YOOKASSA_AVAILABLE = False
YOOKASSA_WEBHOOK_SECRET = os.environ.get("YOOKASSA_WEBHOOK_SECRET", "studworks-webhook")

# === TRANSLATIONS ===
LANGUAGES = {"ru": "Русский", "en": "English"}
DEFAULT_LANG = os.environ.get("DEFAULT_LANG", "ru")

# === TELEGRAM CONFIGURATION ===
TELEGRAM_BOT_TOKEN = os.environ.get("TELEGRAM_BOT_TOKEN", "")
TELEGRAM_CHAT_ID = os.environ.get("TELEGRAM_CHAT_ID", "")

# === BACKUP CONFIGURATION ===
BACKUP_ENABLED = os.environ.get("BACKUP_ENABLED", "true").lower() in ("true", "1", "yes")
BACKUP_DIR = os.environ.get("BACKUP_DIR", os.path.join(BASE_DIR, "backups"))
BACKUP_MAX_AGE_DAYS = int(os.environ.get("BACKUP_MAX_AGE_DAYS", "30"))
BACKUP_TIME = os.environ.get("BACKUP_TIME", "03:00")  # HH:MM format

PALETTE = ["#2563eb", "#0d9488", "#d97706", "#7c3aed", "#db2777",
           "#0891b2", "#65a30d", "#dc2626", "#475569", "#94a3b8"]
IMG_EXT = {"png", "jpg", "jpeg", "gif", "webp"}
ALLOWED_EXT = {"pdf", "doc", "docx", "odt", "txt", "rtf", "zip", "rar", "7z",
               "png", "jpg", "jpeg", "gif", "webp", "pptx", "xlsx", "ipynb", "py", "tex"}
WORK_TYPES = ["Курсовая работа", "Дипломная работа (ВКР)", "Реферат", "Контрольная работа",
              "Отчёт по практике", "Эссе", "Лабораторная работа", "Решение задач",
              "Презентация", "Статья", "Другое"]
PRESETS = {
    "kursovaya": ("Курсовая работа", "Объём: 25–35 стр. ГОСТ, уникальность от 70%. План, введение, 2–3 главы, заключение, литература."),
    "diplom": ("Дипломная работа (ВКР)", "Объём: 60–80 стр. Уникальность от 80%. Теория, практика, расчёты, презентация к защите."),
    "referat": ("Реферат", "Объём: 15–20 стр. Уникальность от 60%. Источников от 10."),
    "praktika": ("Отчёт по практике", "Дневник, характеристика, отчёт по структуре вуза."),
    "zadachi": ("Решение задач", "Подробные решения с формулами и пояснениями."),
}
ROLES = {"customer": "Заказчик", "executor": "Исполнитель", "admin": "Администратор"}
LANG_KEYS = {"ru": "ru", "en": "en"}

# Translation dictionaries
TRANSLATIONS = {
    "ru": {
        "StudWorks": "StudWorks",
        "Login": "Вход",
        "Register": "Регистрация",
        "Logout": "Выход",
        "Dashboard": "Панель",
        "Orders": "Заказы",
        "Board": "Доска",
        "Messages": "Сообщения",
        "Finance": "Финансы",
        "Profile": "Профиль",
        "Settings": "Настройки",
        "Language": "Язык",
        "Russian": "Русский",
        "English": "Английский",
        "Your balance": "Ваш баланс",
        "Held": "Заморожено",
        "Transactions": "Транзакции",
        "Services": "Услуги",
        "Notifications": "Уведомления",
        "Back to main": "На главную",
        "Create order": "Создать заказ",
        "Find work": "Найти работу",
        "My orders": "Мои заказы",
        "My services": "Мои услуги",
        "My portfolio": "Мое портфолио",
        "My tests": "Мои тесты",
        "Log out": "Выйти",
        "Welcome to StudWorks": "Добро пожаловать в StudWorks",
        "Professional academic works platform": "Платформа профессиональных академических работ",
        "New order": "Новый заказ",
        "New user": "Новый пользователь",
    },
    "en": {
        "StudWorks": "StudWorks",
        "Login": "Login",
        "Register": "Register",
        "Logout": "Logout",
        "Dashboard": "Dashboard",
        "Orders": "Orders",
        "Board": "Board",
        "Messages": "Messages",
        "Finance": "Finance",
        "Profile": "Profile",
        "Settings": "Settings",
        "Language": "Language",
        "Russian": "Russian",
        "English": "English",
        "Your balance": "Your balance",
        "Held": "Held",
        "Transactions": "Transactions",
        "Services": "Services",
        "Notifications": "Notifications",
        "Back to main": "Back to main",
        "Create order": "Create order",
        "Find work": "Find work",
        "My orders": "My orders",
        "My services": "My services",
        "My portfolio": "My portfolio",
        "My tests": "My tests",
        "Log out": "Log out",
        "Welcome to StudWorks": "Welcome to StudWorks",
        "Professional academic works platform": "Professional academic works platform",
        "New order": "New order",
        "New user": "New user",
    }
}

def _(text, lang=None):
    """Translation function."""
    if lang is None and g.user:
        user_lang = g.user["lang"] if "lang" in g.user.keys() else None
        lang = user_lang or DEFAULT_LANG
    elif lang is None:
        lang = DEFAULT_LANG
    if lang not in TRANSLATIONS:
        lang = DEFAULT_LANG
    return TRANSLATIONS[lang].get(text, text)
STATES = {
    "bidding":         {"label": "Сбор ставок",             "hint": "Исполнители делают ставки. Средства не заблокированы.", "icon": "📥"},
    "assigned":        {"label": "Назначена исполнителю",   "hint": "Ставка принята. Средства заказчика заморожены (Hold).", "icon": "🤝"},
    "in_progress":     {"label": "В работе",                "hint": "Исполнитель выполняет работу.", "icon": "⚙️"},
    "executor_review": {"label": "Проверка исполнителем",   "hint": "Черновик сдан. Самопроверка перед сдачей.", "icon": "🔍"},
    "admin_review":    {"label": "Проверка админом",        "hint": "Опциональный контроль качества администратором.", "icon": "🛡"},
    "customer_review": {"label": "На проверке у заказчика", "hint": "Результат загружен. Примите работу или откройте спор.", "icon": "📋"},
    "revision":        {"label": "На правке",               "hint": "Запрошена доработка. Счётчик правок уменьшается.", "icon": "🔁"},
    "disputed":        {"label": "Оспаривается",            "hint": "Открыт спор. Администратор изучает материалы.", "icon": "⚖️"},
    "completed":       {"label": "Завершена",               "hint": "Работа принята. Средства переведены исполнителям.", "icon": "✅"},
    "cancelled":       {"label": "Отменена",                "hint": "Заявка закрыта. Если был Hold — возврат средств.", "icon": "🚫"},
}

BID_STATUS = {
    "pending": "Ожидает",
    "accepted": "Принята",
    "rejected": "Отклонена",
    "withdrawn": "Отозвана",
    "countered": "Встречное",
    "payment_pending": "Ожидание оплаты"
}

TRANSITIONS = {
    "bidding": {"assigned", "cancelled"}, "assigned": {"in_progress"},
    "in_progress": {"executor_review"},
    "executor_review": {"in_progress", "admin_review", "customer_review"},
    "admin_review": {"customer_review", "revision"},
    "customer_review": {"completed", "revision", "disputed"},
    "revision": {"customer_review"},
    "disputed": {"completed", "cancelled", "revision"},
    "completed": set(), "cancelled": set(),
}
STATE_STEP = {"bidding": 0, "assigned": 1, "in_progress": 2, "executor_review": 3,
              "admin_review": 3, "customer_review": 4, "revision": 4, "disputed": 4,
              "completed": 5, "cancelled": -1}
WORK_STATES = {"assigned", "in_progress", "executor_review", "admin_review", "revision"}
HOLD_STATES = {"assigned", "in_progress", "executor_review", "admin_review",
               "customer_review", "revision", "disputed"}
BOARD_COLS = ["assigned", "in_progress", "executor_review", "revision",
              "customer_review", "disputed", "completed"]
KINDS = {"task": "Задание", "draft": "Черновик", "result": "Результат",
         "dispute": "Материалы спора", "attach": "Материал", "milestone": "Этап"}
TX_KINDS = {"topup": "Пополнение", "bonus": "Промо-бонус", "referral": "Реферальный бонус",
            "boost": "Продвижение заявки", "hold": "Оплата заказа (Hold)", "refund": "Возврат",
            "payout": "Выплата за работу", "milestone": "Выплата за этап", "commission": "Комиссия площадки",
            "withdraw": "Вывод средств", "withdraw_refund": "Возврат вывода", "adjust": "Корректировка админом"}
BID_STATUS = {"pending": "ожидает", "countered": "встречное предложение",
              "accepted": "принята", "rejected": "отклонена", "withdrawn": "отозвана", "payment_pending": "Ожидание оплаты"}
NOTIF_CATS = {"msg": "Сообщения чата", "bid": "Ставки и торги", "review": "Отзывы",
              "money": "Деньги и выплаты", "system": "Системные события"}
SETTING_DEFAULTS = {
    "auto_accept_days": os.environ.get("AUTO_ACCEPT_DAYS", "10"),
    "max_revisions": os.environ.get("MAX_REVISIONS", "3"),
    "commission": os.environ.get("COMMISSION", "0.0"),
    "bidding_ttl_days": os.environ.get("BIDDING_TTL_DAYS", "14"),
    "boost_price": os.environ.get("BOOST_PRICE", "500"),
    "boost_days": os.environ.get("BOOST_DAYS", "7"),
    "announcement": "",
}
TABLES = ["users", "orders", "bids", "files", "messages", "events", "reviews",
          "notifications", "transactions", "withdrawals", "favorites", "invitations",
          "extensions", "promos", "reminders", "settings", "services", "tickets",
          "ticket_msgs", "posts", "audit", "user_templates", "milestones",
          "order_members", "kb_articles", "api_tokens", "saved_searches", "reports",
          "skill_tests", "test_results", "portfolio_items"]

app = Flask(__name__)
app.secret_key = os.environ.get("SECRET_KEY")
if not app.secret_key:
    print("ERROR: SECRET_KEY not set in environment variables!")
    print("Run: export SECRET_KEY=$(python3 -c 'import secrets; print(secrets.token_hex(32))')")
    sys.exit(1)
app.config["MAX_CONTENT_LENGTH"] = 25 * 1024 * 1024
os.makedirs(UPLOAD_DIR, exist_ok=True)
os.makedirs(AVATAR_DIR, exist_ok=True)
os.makedirs(BACKUP_DIR, exist_ok=True)

if YOOKASSA_AVAILABLE:
    Configuration.account_id = YOOKASSA_SHOP_ID
    Configuration.secret_key = YOOKASSA_SECRET_KEY

def run_all_timers():
    run_timeout_check()
    if BACKUP_ENABLED:
        run_backup()
    run_cleanup()

def run_backup():
    """Ежедневный бэкап базы данных."""
    try:
        # Проверить, прошло ли 24 часа с последнего бэкапа
        last_backup = None
        try:
            backup_file = os.path.join(BACKUP_DIR, "last_backup.txt")
            if os.path.exists(backup_file):
                with open(backup_file, "r") as f:
                    last_backup = datetime.strptime(f.read().strip(), FMT)
        except Exception:
            pass
        
        now = datetime.now()
        
        # Создать бэкап если:
        # 1. Нет старого бэкапа
        # 2. Последний бэкап старше 24 часов
        if not last_backup or (now - last_backup).total_seconds() >= 86400:
            timestamp = now.strftime("%Y%m%d_%H%M%S")
            backup_name = f"backup_{timestamp}.db"
            backup_path = os.path.join(BACKUP_DIR, backup_name)
            
            # Скопировать базу данных
            shutil.copy2(DB_PATH, backup_path)
            
            # Записать время последнего бэкапа
            with open(os.path.join(BACKUP_DIR, "last_backup.txt"), "w") as f:
                f.write(now.strftime(FMT))
            
            # Очистить старые бэкапы
            cleanup_old_backups()
            
            app.logger.info(f"Backup created: {backup_name}")
    except Exception as e:
        app.logger.error(f"Backup failed: {e}")

def cleanup_old_backups():
    """Удалить бэкапы старше BACKUP_MAX_AGE_DAYS."""
    try:
        if not os.path.exists(BACKUP_DIR):
            return
        
        cutoff = datetime.now() - timedelta(days=BACKUP_MAX_AGE_DAYS)
        
        for fn in os.listdir(BACKUP_DIR):
            if fn.startswith("backup_") and fn.endswith(".db"):
                fp = os.path.join(BACKUP_DIR, fn)
                mtime = datetime.fromtimestamp(os.path.getmtime(fp))
                if mtime < cutoff:
                    os.remove(fp)
                    app.logger.info(f"Old backup removed: {fn}")
    except Exception as e:
        app.logger.error(f"Backup cleanup failed: {e}")

# ============================== БД ==========================================
def db():
    conn = sqlite3.connect(DB_PATH, timeout=30)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys=ON")
    return conn

def q(sql, args=(), one=False):
    conn = db()
    try:
        rows = conn.execute(sql, args).fetchall()
        conn.commit()
        return (rows[0] if rows else None) if one else rows
    finally:
        conn.close()

def ex(sql, args=()):
    conn = db()
    try:
        cur = conn.execute(sql, args)
        conn.commit()
        return cur.lastrowid
    finally:
        conn.close()

def now_str():
    return datetime.now().strftime(FMT)

def init_db():
    conn = db()
    conn.executescript("""
    CREATE TABLE IF NOT EXISTS users(
        id INTEGER PRIMARY KEY AUTOINCREMENT, login TEXT UNIQUE NOT NULL,
        pass_hash TEXT NOT NULL, name TEXT NOT NULL,
        role TEXT NOT NULL CHECK(role IN ('customer','executor','admin')),
        balance REAL NOT NULL DEFAULT 0, held REAL NOT NULL DEFAULT 0,
        bio TEXT NOT NULL DEFAULT '', specialization TEXT NOT NULL DEFAULT '',
        lang TEXT NOT NULL DEFAULT 'ru', is_blocked INTEGER NOT NULL DEFAULT 0, created_at TEXT NOT NULL);
    CREATE TABLE IF NOT EXISTS login_failures(
        id INTEGER PRIMARY KEY AUTOINCREMENT, login TEXT NOT NULL,
        attempts INTEGER NOT NULL DEFAULT 1, last_attempt TEXT NOT NULL,
        UNIQUE(login));
    CREATE TABLE IF NOT EXISTS rate_limits(
        id INTEGER PRIMARY KEY AUTOINCREMENT, ip TEXT NOT NULL,
        endpoint TEXT NOT NULL, attempts INTEGER NOT NULL DEFAULT 1,
        window_start TEXT NOT NULL, UNIQUE(ip, endpoint));
    CREATE TABLE IF NOT EXISTS orders(
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        customer_id INTEGER NOT NULL REFERENCES users(id),
        executor_id INTEGER REFERENCES users(id),
        title TEXT NOT NULL, work_type TEXT NOT NULL, subject TEXT NOT NULL DEFAULT '',
        description TEXT NOT NULL, deadline TEXT, budget REAL NOT NULL,
        price REAL NOT NULL DEFAULT 0, paid_amount REAL NOT NULL DEFAULT 0,
        state TEXT NOT NULL DEFAULT 'bidding',
        revisions_left INTEGER NOT NULL, review_deadline TEXT,
        result_link TEXT, result_note TEXT, urgent INTEGER NOT NULL DEFAULT 0,
        promised_date TEXT, antiplagiat REAL, created_at TEXT NOT NULL, updated_at TEXT NOT NULL,
        payment_bid_id INTEGER REFERENCES bids(id));
    CREATE TABLE IF NOT EXISTS bids(
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        order_id INTEGER NOT NULL REFERENCES orders(id),
        executor_id INTEGER NOT NULL REFERENCES users(id),
        price REAL NOT NULL, days INTEGER NOT NULL, comment TEXT NOT NULL DEFAULT '',
        status TEXT NOT NULL DEFAULT 'pending', created_at TEXT NOT NULL, payment_id TEXT);
    CREATE TABLE IF NOT EXISTS files(
        id INTEGER PRIMARY KEY AUTOINCREMENT, order_id INTEGER NOT NULL REFERENCES orders(id),
        user_id INTEGER NOT NULL REFERENCES users(id), kind TEXT NOT NULL,
        orig_name TEXT NOT NULL, stored_name TEXT NOT NULL, created_at TEXT NOT NULL);
    CREATE TABLE IF NOT EXISTS messages(
        id INTEGER PRIMARY KEY AUTOINCREMENT, order_id INTEGER NOT NULL REFERENCES orders(id),
        user_id INTEGER NOT NULL REFERENCES users(id), text TEXT NOT NULL, created_at TEXT NOT NULL);
    CREATE TABLE IF NOT EXISTS events(
        id INTEGER PRIMARY KEY AUTOINCREMENT, order_id INTEGER NOT NULL REFERENCES orders(id),
        user_id INTEGER REFERENCES users(id), text TEXT NOT NULL,
        from_state TEXT, to_state TEXT, created_at TEXT NOT NULL);
    CREATE TABLE IF NOT EXISTS reviews(
        id INTEGER PRIMARY KEY AUTOINCREMENT, order_id INTEGER NOT NULL REFERENCES orders(id),
        author_id INTEGER NOT NULL REFERENCES users(id), target_id INTEGER NOT NULL REFERENCES users(id),
        stars INTEGER NOT NULL CHECK(stars BETWEEN 1 AND 5), comment TEXT NOT NULL DEFAULT '',
        created_at TEXT NOT NULL, UNIQUE(order_id, author_id));
    CREATE TABLE IF NOT EXISTS notifications(
        id INTEGER PRIMARY KEY AUTOINCREMENT, user_id INTEGER NOT NULL REFERENCES users(id),
        text TEXT NOT NULL, link TEXT, is_read INTEGER NOT NULL DEFAULT 0, created_at TEXT NOT NULL);
    CREATE TABLE IF NOT EXISTS transactions(
        id INTEGER PRIMARY KEY AUTOINCREMENT, user_id INTEGER REFERENCES users(id),
        amount REAL NOT NULL, kind TEXT NOT NULL, order_id INTEGER REFERENCES orders(id),
        note TEXT NOT NULL DEFAULT '', created_at TEXT NOT NULL);
    CREATE TABLE IF NOT EXISTS withdrawals(
        id INTEGER PRIMARY KEY AUTOINCREMENT, user_id INTEGER NOT NULL REFERENCES users(id),
        amount REAL NOT NULL, details TEXT NOT NULL, status TEXT NOT NULL DEFAULT 'pending',
        created_at TEXT NOT NULL, processed_at TEXT, admin_id INTEGER);
    CREATE TABLE IF NOT EXISTS favorites(
        user_id INTEGER NOT NULL REFERENCES users(id), order_id INTEGER NOT NULL REFERENCES orders(id),
        created_at TEXT NOT NULL, UNIQUE(user_id, order_id));
    CREATE TABLE IF NOT EXISTS invitations(
        id INTEGER PRIMARY KEY AUTOINCREMENT, order_id INTEGER NOT NULL REFERENCES orders(id),
        executor_id INTEGER NOT NULL REFERENCES users(id), customer_id INTEGER NOT NULL REFERENCES users(id),
        created_at TEXT NOT NULL, UNIQUE(order_id, executor_id));
    CREATE TABLE IF NOT EXISTS extensions(
        id INTEGER PRIMARY KEY AUTOINCREMENT, order_id INTEGER NOT NULL REFERENCES orders(id),
        days INTEGER NOT NULL, reason TEXT NOT NULL, status TEXT NOT NULL DEFAULT 'pending',
        created_at TEXT NOT NULL, decided_at TEXT);
    CREATE TABLE IF NOT EXISTS promos(
        code TEXT PRIMARY KEY, bonus_pct INTEGER NOT NULL, uses_left INTEGER NOT NULL,
        active INTEGER NOT NULL DEFAULT 1, created_at TEXT NOT NULL);
    CREATE TABLE IF NOT EXISTS reminders(
        order_id INTEGER NOT NULL, kind TEXT NOT NULL, created_at TEXT NOT NULL, UNIQUE(order_id, kind));
    CREATE TABLE IF NOT EXISTS settings(key TEXT PRIMARY KEY, value TEXT NOT NULL);
    CREATE TABLE IF NOT EXISTS services(
        id INTEGER PRIMARY KEY AUTOINCREMENT, executor_id INTEGER NOT NULL REFERENCES users(id),
        title TEXT NOT NULL, work_type TEXT NOT NULL, description TEXT NOT NULL DEFAULT '',
        price REAL NOT NULL, days INTEGER NOT NULL, active INTEGER NOT NULL DEFAULT 1,
        created_at TEXT NOT NULL);
    CREATE TABLE IF NOT EXISTS tickets(
        id INTEGER PRIMARY KEY AUTOINCREMENT, user_id INTEGER NOT NULL REFERENCES users(id),
        subject TEXT NOT NULL, status TEXT NOT NULL DEFAULT 'open', created_at TEXT NOT NULL);
    CREATE TABLE IF NOT EXISTS ticket_msgs(
        id INTEGER PRIMARY KEY AUTOINCREMENT, ticket_id INTEGER NOT NULL REFERENCES tickets(id),
        user_id INTEGER NOT NULL REFERENCES users(id), text TEXT NOT NULL, created_at TEXT NOT NULL);
    CREATE TABLE IF NOT EXISTS posts(
        id INTEGER PRIMARY KEY AUTOINCREMENT, author_id INTEGER NOT NULL REFERENCES users(id),
        title TEXT NOT NULL, body TEXT NOT NULL, created_at TEXT NOT NULL);
    CREATE TABLE IF NOT EXISTS audit(
        id INTEGER PRIMARY KEY AUTOINCREMENT, admin_id INTEGER NOT NULL,
        action TEXT NOT NULL, detail TEXT NOT NULL DEFAULT '', created_at TEXT NOT NULL);
    CREATE TABLE IF NOT EXISTS user_templates(
        id INTEGER PRIMARY KEY AUTOINCREMENT, user_id INTEGER NOT NULL REFERENCES users(id),
        name TEXT NOT NULL, title TEXT NOT NULL DEFAULT '', work_type TEXT NOT NULL DEFAULT '',
        subject TEXT NOT NULL DEFAULT '', description TEXT NOT NULL DEFAULT '',
        budget REAL NOT NULL DEFAULT 0, tags TEXT NOT NULL DEFAULT '', created_at TEXT NOT NULL);
    CREATE TABLE IF NOT EXISTS milestones(
        id INTEGER PRIMARY KEY AUTOINCREMENT, order_id INTEGER NOT NULL REFERENCES orders(id),
        title TEXT NOT NULL, amount REAL NOT NULL, due_date TEXT,
        status TEXT NOT NULL DEFAULT 'pending', result_link TEXT, result_note TEXT,
        created_at TEXT NOT NULL, submitted_at TEXT, approved_at TEXT, paid_at TEXT);
    CREATE TABLE IF NOT EXISTS order_members(
        id INTEGER PRIMARY KEY AUTOINCREMENT, order_id INTEGER NOT NULL REFERENCES orders(id),
        user_id INTEGER NOT NULL REFERENCES users(id), share_pct REAL NOT NULL DEFAULT 0,
        role TEXT NOT NULL DEFAULT 'co', status TEXT NOT NULL DEFAULT 'pending',
        created_at TEXT NOT NULL, UNIQUE(order_id, user_id));
    CREATE TABLE IF NOT EXISTS kb_articles(
        id INTEGER PRIMARY KEY AUTOINCREMENT, category TEXT NOT NULL DEFAULT 'Общее',
        title TEXT NOT NULL, body TEXT NOT NULL, author_id INTEGER NOT NULL REFERENCES users(id),
        created_at TEXT NOT NULL, updated_at TEXT NOT NULL);
    CREATE TABLE IF NOT EXISTS api_tokens(
        id INTEGER PRIMARY KEY AUTOINCREMENT, user_id INTEGER NOT NULL REFERENCES users(id),
        name TEXT NOT NULL, token_hash TEXT NOT NULL, created_at TEXT NOT NULL, last_used TEXT);
    CREATE TABLE IF NOT EXISTS saved_searches(
        id INTEGER PRIMARY KEY AUTOINCREMENT, user_id INTEGER NOT NULL REFERENCES users(id),
        name TEXT NOT NULL, params TEXT NOT NULL DEFAULT '{}', last_checked TEXT, created_at TEXT NOT NULL);
    CREATE TABLE IF NOT EXISTS reports(
        id INTEGER PRIMARY KEY AUTOINCREMENT, reporter_id INTEGER NOT NULL REFERENCES users(id),
        target_type TEXT NOT NULL, target_id INTEGER NOT NULL, reason TEXT NOT NULL,
        status TEXT NOT NULL DEFAULT 'open', created_at TEXT NOT NULL,
        resolved_by INTEGER, resolution TEXT);
    CREATE TABLE IF NOT EXISTS skill_tests(
        id INTEGER PRIMARY KEY AUTOINCREMENT, title TEXT NOT NULL, description TEXT NOT NULL DEFAULT '',
        questions TEXT NOT NULL, pass_score INTEGER NOT NULL DEFAULT 70, created_at TEXT NOT NULL);
    CREATE TABLE IF NOT EXISTS test_results(
        id INTEGER PRIMARY KEY AUTOINCREMENT, user_id INTEGER NOT NULL REFERENCES users(id),
        test_id INTEGER NOT NULL REFERENCES skill_tests(id), score INTEGER NOT NULL,
        passed INTEGER NOT NULL DEFAULT 0, created_at TEXT NOT NULL);
    CREATE TABLE IF NOT EXISTS portfolio_items(
        id INTEGER PRIMARY KEY AUTOINCREMENT, user_id INTEGER NOT NULL REFERENCES users(id),
        title TEXT NOT NULL, description TEXT NOT NULL DEFAULT '', link TEXT NOT NULL DEFAULT '',
        created_at TEXT NOT NULL);
    CREATE INDEX IF NOT EXISTS idx_orders_state ON orders(state);
    CREATE INDEX IF NOT EXISTS idx_orders_customer ON orders(customer_id);
    CREATE INDEX IF NOT EXISTS idx_orders_executor ON orders(executor_id);
    CREATE INDEX IF NOT EXISTS idx_bids_order ON bids(order_id);
    CREATE INDEX IF NOT EXISTS idx_notif_user ON notifications(user_id, is_read);
    CREATE INDEX IF NOT EXISTS idx_tx_user ON transactions(user_id);
    CREATE INDEX IF NOT EXISTS idx_milestones_order ON milestones(order_id);
    CREATE INDEX IF NOT EXISTS idx_members_order ON order_members(order_id);
    """)
    for k, v in SETTING_DEFAULTS.items():
        conn.execute("INSERT OR IGNORE INTO settings(key,value) VALUES(?,?)", (k, v))
    conn.commit(); conn.close()

def ensure_columns(table, cols):
    # === SQL Injection prevention: whitelist tables ===
    ALLOWED_TABLES = {
        "users", "orders", "bids", "reviews", "files", "portfolio_items",
        "messages", "notifications", "settings", "transactions", "promos",
        "tickets", "ticket_msgs", "milestones", "invitations", "saved_searches",
        "events", "extensions", "favorites", "test_results", "skill_tests",
        "kb_articles", "reminders", "withdrawals", "reports", "api_tokens",
        "user_templates", "service_tags", "services", "login_failures", "rate_limits"
    }
    if table not in ALLOWED_TABLES:
        raise ValueError(f"Invalid table name: {table}")
    
    conn = db()
    # Use f-string for PRAGMA (safe since table is whitelisted)
    have = {r["name"] for r in conn.execute(f"PRAGMA table_info({table})")}
    for name, decl in cols.items():
        if name not in have:
            conn.execute(f"ALTER TABLE {table} ADD COLUMN {name} {decl}")
    conn.commit(); conn.close()

def make_ref_code():
    while True:
        code = uuid.uuid4().hex[:8].upper()
        if not q("SELECT id FROM users WHERE ref_code=?", (code,), one=True):
            return code

def seed():
    demo = [("admin", "admin123", "Администратор", "admin", 0),
            ("student", "student123", "Студент Иванов", "customer", 15000),
            ("author", "author123", "Автор Петров", "executor", 0),
            ("author2", "author123", "Автор Сидорова", "executor", 0)]
    for login_, pw, name, role, balance in demo:
        if not q("SELECT id FROM users WHERE login=?", (login_,), one=True):
            ex("INSERT INTO users(login,pass_hash,name,role,balance,specialization,ref_code,created_at) "
               "VALUES(?,?,?,?,?,?,?,?)", (login_, generate_password_hash(pw), name, role, balance,
                                            "Экономика, информатика" if role == "executor" else "", make_ref_code(), now_str()))
    if not q("SELECT code FROM promos WHERE code='STUD10'", one=True):
        ex("INSERT INTO promos(code,bonus_pct,uses_left,active,created_at) VALUES('STUD10',10,100,1,?)", (now_str(),))
    if not q("SELECT id FROM posts", one=True):
        aid = q("SELECT id FROM users WHERE login='admin'", one=True)["id"]
        ex("INSERT INTO posts(author_id,title,body,created_at) VALUES(?,?,?,?)",
           (aid, "Добро пожаловать в StudWorks",
            "**Этапная оплата**, **команды соавторов**, тесты навыков, API-токены, база знаний.\n\n"
            "- Hold можно выплачивать по этапам.\n- Соавторы получают долю выплаты.\n"
            "- Промокод `STUD10` даёт +10% к пополнению.", now_str()))
    if not q("SELECT id FROM services", one=True):
        eid = q("SELECT id FROM users WHERE login='author'", one=True)["id"]
        ex("INSERT INTO services(executor_id,title,work_type,description,price,days,active,created_at) "
           "VALUES(?,?,?,?,?,?,1,?)",
           (eid, "Курсовая по экономике под ключ", "Курсовая работа",
            "30 стр., уникальность 75%+, ГОСТ, 1 бесплатная правка.", 4500, 7, now_str()))
        ex("INSERT INTO services(executor_id,title,work_type,description,price,days,active,created_at) "
           "VALUES(?,?,?,?,?,?,1,?)",
           (eid, "Решение задач по высшей математике", "Решение задач",
            "Подробные решения с пояснениями. Цена за 10 задач.", 1500, 3, now_str()))
    if not q("SELECT id FROM kb_articles", one=True):
        aid = q("SELECT id FROM users WHERE login='admin'", one=True)["id"]
        for cat, title, body in [
            ("Сделки", "Как работает Hold и этапная оплата",
             "При принятии ставки сумма замораживается. Заказчик может разбить работу на этапы и оплачивать их по мере приёмки. Остаток — при финальной приёмке."),
            ("Споры", "Как открыть спор и что решает админ",
             "Спор доступен на этапе проверки заказчиком. Админ может выплатить полностью или частично, вернуть средства или вернуть работу на правку.")]:
            ex("INSERT INTO kb_articles(category,title,body,author_id,created_at,updated_at) VALUES(?,?,?,?,?,?)",
               (cat, title, body, aid, now_str(), now_str()))
    if not q("SELECT id FROM skill_tests", one=True):
        questions = [
            {"q": "Что такое уникальность текста?", "options": ["Процент заимствований", "Процент оригинального текста", "Количество страниц"], "answer": 1},
            {"q": "Что входит в структуру курсовой?", "options": ["Только введение", "План, введение, главы, заключение, литература", "Только литература"], "answer": 1},
            {"q": "Что такое ГОСТ?", "options": ["Стандарт оформления", "Система антиплагиата", "Тип работы"], "answer": 0},
            {"q": "Что делать при запросе правок?", "options": ["Игнорировать", "Внести исправления в рамках ТЗ", "Отменить заказ"], "answer": 1},
        ]
        ex("INSERT INTO skill_tests(title,description,questions,pass_score,created_at) VALUES(?,?,?,?,?)",
           ("Основы академического письма", "Базовый тест для авторов: оформление, структура, этика.",
            json.dumps(questions, ensure_ascii=False), 75, now_str()))

def ensure_min_entities(min_rows=MIN_ROWS):
    def cnt(t):
        return q(f"SELECT COUNT(*) c FROM {t}", one=True)["c"]
    i = 0
    while cnt("users") < min_rows and i < 300:
        i += 1
        role = "customer" if i % 2 else "executor"
        login_ = f"client_{i}" if role == "customer" else f"writer_{i}"
        if not q("SELECT id FROM users WHERE login=?", (login_,), one=True):
            ex("""INSERT INTO users(login,pass_hash,name,role,balance,held,bio,specialization,
                   is_blocked,is_available,is_public,is_verified,theme,prefs,ref_code,referred_by,
                   last_seen,created_at) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
               (login_, generate_password_hash(GEN_PASSWORD),
                f"Заказчик {i}" if role == "customer" else f"Автор {i}", role,
                10000 if role == "customer" else 0, 0, "Профиль участника платформы.",
                "Экономика, информатика" if role == "executor" else "",
                0, 1, 1, 1 if role == "executor" and i % 4 == 0 else 0,
                "", "{}", make_ref_code(), None, now_str(), now_str()))
    customers = [r["id"] for r in q("SELECT id FROM users WHERE role='customer' ORDER BY id")]
    executors = [r["id"] for r in q("SELECT id FROM users WHERE role='executor' ORDER BY id")]
    admins = [r["id"] for r in q("SELECT id FROM users WHERE role='admin' ORDER BY id")]
    admin_id = admins[0]
    all_users = customers + executors
    states = (["bidding"] * 3 +
              ["assigned", "in_progress", "executor_review", "admin_review",
               "customer_review", "revision", "disputed"] + ["completed"] * 10)
    idx = 0
    while cnt("orders") < min_rows and idx < len(states):
        st = states[idx]
        cust = customers[idx % len(customers)]
        exec_id = executors[idx % len(executors)] if st != "bidding" else None
        price = 1500 + idx * 300
        paid = price if st == "completed" else 0
        deadline = (date.today() + timedelta(days=idx + 3)).isoformat()
        rd = (datetime.now() + timedelta(days=3)).strftime(FMT) if st == "customer_review" else None
        ex("""INSERT INTO orders(customer_id,executor_id,title,work_type,subject,description,
               deadline,budget,price,paid_amount,state,revisions_left,review_deadline,result_link,
               result_note,urgent,promised_date,antiplagiat,assigned_at,started_at,boosted_until,
               tags,created_at,updated_at) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
           (cust, exec_id, f"Заявка #{idx + 1}: {WORK_TYPES[idx % len(WORK_TYPES)]}",
            WORK_TYPES[idx % len(WORK_TYPES)], "Учебная дисциплина",
            "Описание работы. **Markdown** поддерживается.", deadline, price, price, paid,
            st, 3, rd, "https://example.com/result" if st in ("customer_review", "completed") else None,
            "Результат работы" if st in ("customer_review", "completed") else None,
            1 if idx % 5 == 0 else 0, deadline if exec_id else None,
            70 + idx % 25 if st in ("customer_review", "completed") else None,
            now_str() if exec_id else None,
            now_str() if st not in ("bidding", "assigned") else None,
            (datetime.now() + timedelta(days=2)).strftime(FMT) if st == "bidding" and idx % 3 == 0 else None,
            "учебная,срочно" if idx % 2 else "учебная", now_str(), now_str()))
        idx += 1
    orders = q("SELECT * FROM orders ORDER BY id")
    completed = [o for o in orders if o["state"] == "completed"]
    bidding = [o for o in orders if o["state"] == "bidding"]
    nonbidding = [o for o in orders if o["executor_id"]]
    i = 0
    while cnt("bids") < min_rows and i < 300:
        o = orders[i % len(orders)]
        st = "pending" if o["state"] == "bidding" else ("accepted" if i % 2 else "rejected")
        ex("""INSERT INTO bids(order_id,executor_id,price,days,comment,status,counter_price,
               counter_days,created_at) VALUES(?,?,?,?,?,?,?,?,?)""",
           (o["id"], executors[i % len(executors)],
            round((o["price"] or o["budget"]) * (0.9 + (i % 3) * 0.1), 2),
            3 + i % 10, "Ставка автора", st, None, None, now_str()))
        i += 1
    i = 0
    fk = list(KINDS.keys())
    while cnt("files") < min_rows and i < 300:
        o = orders[i % len(orders)]
        uid = o["customer_id"] if i % 2 else (o["executor_id"] or o["customer_id"])
        stored = f"file_{uuid.uuid4().hex}.txt"
        with open(os.path.join(UPLOAD_DIR, stored), "w", encoding="utf-8") as f:
            f.write("Файл StudWorks\n")
        ex("INSERT INTO files(order_id,user_id,kind,orig_name,stored_name,created_at) VALUES(?,?,?,?,?,?)",
           (o["id"], uid, fk[i % len(fk)], f"file_{i + 1}.txt", stored, now_str()))
        i += 1
    i = 0
    while cnt("messages") < min_rows and i < 300:
        o = orders[i % len(orders)]
        uid = o["customer_id"] if i % 2 else (o["executor_id"] or o["customer_id"])
        ex("INSERT INTO messages(order_id,user_id,text,created_at) VALUES(?,?,?,?)",
           (o["id"], uid, f"Сообщение #{i + 1} по заявке #{o['id']}", now_str()))
        i += 1
    i = 0
    while cnt("events") < min_rows and i < 300:
        o = orders[i % len(orders)]
        ex("INSERT INTO events(order_id,user_id,text,from_state,to_state,created_at) VALUES(?,?,?,?,?,?)",
           (o["id"], o["customer_id"], f"Событие #{i + 1}", None, o["state"], now_str()))
        i += 1
    i = 0
    pool = completed or orders
    while cnt("reviews") < min_rows and i < 400:
        o = pool[i % len(pool)]
        author = o["customer_id"] if i % 2 else (o["executor_id"] or o["customer_id"])
        target = (o["executor_id"] or o["customer_id"]) if i % 2 else o["customer_id"]
        ex("""INSERT OR IGNORE INTO reviews(order_id,author_id,target_id,stars,comment,reply,
               reply_at,created_at) VALUES(?,?,?,?,?,?,?,?)""",
           (o["id"], author, target, 3 + i % 3, f"Отзыв #{i + 1}",
            "Спасибо за отзыв!" if i % 3 == 0 else None,
            now_str() if i % 3 == 0 else None, now_str()))
        i += 1
    i = 0
    while cnt("notifications") < min_rows and i < 300:
        ex("INSERT INTO notifications(user_id,text,link,is_read,created_at) VALUES(?,?,?,?,?)",
           (all_users[i % len(all_users)], f"Уведомление #{i + 1}", "/", i % 2, now_str()))
        i += 1
    i = 0
    tk = ["topup", "hold", "payout", "milestone", "refund", "bonus", "boost", "withdraw", "adjust", "commission"]
    while cnt("transactions") < min_rows and i < 300:
        o = orders[i % len(orders)]
        kind = tk[i % len(tk)]
        amount = 1000 + i * 50
        if kind in ("hold", "withdraw", "boost"):
            amount = -amount
        ex("INSERT INTO transactions(user_id,amount,kind,order_id,note,created_at) VALUES(?,?,?,?,?,?)",
           (all_users[i % len(all_users)] if kind != "commission" else None,
            amount, kind, o["id"], f"Операция #{i + 1}", now_str()))
        i += 1
    i = 0
    while cnt("withdrawals") < min_rows and i < 300:
        st = ["pending", "approved", "rejected"][i % 3]
        ex("""INSERT INTO withdrawals(user_id,amount,details,status,created_at,processed_at,admin_id)
               VALUES(?,?,?,?,?,?,?)""",
           (executors[i % len(executors)], 500 + i * 100, f"Карта ****{1000 + i}", st, now_str(),
            now_str() if st != "pending" else None, admin_id if st != "pending" else None))
        i += 1
    i = 0
    while cnt("favorites") < min_rows and i < 600:
        ex("INSERT OR IGNORE INTO favorites(user_id,order_id,created_at) VALUES(?,?,?)",
           (executors[i % len(executors)], orders[(i // len(executors)) % len(orders)]["id"], now_str()))
        i += 1
    i = 0
    pool = bidding or orders
    while cnt("invitations") < min_rows and i < 600:
        o = pool[i % len(pool)]
        ex("INSERT OR IGNORE INTO invitations(order_id,executor_id,customer_id,created_at) VALUES(?,?,?,?)",
           (o["id"], executors[i % len(executors)], o["customer_id"], now_str()))
        i += 1
    i = 0
    while cnt("extensions") < min_rows and i < 300:
        st = ["pending", "approved", "rejected"][i % 3]
        ex("INSERT INTO extensions(order_id,days,reason,status,created_at,decided_at) VALUES(?,?,?,?,?,?)",
           (orders[i % len(orders)]["id"], 1 + i % 5, "Причина продления", st, now_str(),
            now_str() if st != "pending" else None))
        i += 1
    i = 0
    while cnt("promos") < min_rows and i < 300:
        ex("INSERT OR IGNORE INTO promos(code,bonus_pct,uses_left,active,created_at) VALUES(?,?,?,?,?)",
           (f"PROMO{i + 1:02d}", 5 + i % 15, 100, 1, now_str()))
        i += 1
    i = 0
    rk = ["due_exec", "due_review", "boost", "custom"]
    while cnt("reminders") < min_rows and i < 600:
        ex("INSERT OR IGNORE INTO reminders(order_id,kind,created_at) VALUES(?,?,?)",
           (orders[i % len(orders)]["id"], rk[(i // len(orders)) % len(rk)], now_str()))
        i += 1
    extra = ["maintenance_mode", "support_email", "support_phone", "max_upload_mb", "default_theme",
             "allow_registration", "allow_services", "allow_teams", "allow_milestones", "allow_api",
             "allow_referrals", "allow_promos", "allow_boost", "allow_reports", "allow_tests",
             "allow_kb", "allow_portfolio", "allow_ics", "allow_saved_searches", "platform_mode"]
    i = 0
    while cnt("settings") < min_rows and i < len(extra):
        ex("INSERT OR IGNORE INTO settings(key,value) VALUES(?,?)", (extra[i], "1" if i % 2 else "0"))
        i += 1
    i = 0
    while cnt("services") < min_rows and i < 300:
        ex("""INSERT INTO services(executor_id,title,work_type,description,price,days,active,created_at)
               VALUES(?,?,?,?,?,?,?,?)""",
           (executors[i % len(executors)], f"Услуга #{i + 1}", WORK_TYPES[i % len(WORK_TYPES)],
            "Описание услуги. **Markdown**.", 1000 + i * 200, 3 + i % 10, 1, now_str()))
        i += 1
    i = 0
    while cnt("tickets") < min_rows and i < 300:
        ex("INSERT INTO tickets(user_id,subject,status,created_at) VALUES(?,?,?,?)",
           (all_users[i % len(all_users)], f"Обращение #{i + 1}", "open" if i % 2 else "closed", now_str()))
        i += 1
    tickets = q("SELECT id FROM tickets ORDER BY id")
    i = 0
    mu = all_users + [admin_id]
    while cnt("ticket_msgs") < min_rows and i < 300:
        ex("INSERT INTO ticket_msgs(ticket_id,user_id,text,created_at) VALUES(?,?,?,?)",
           (tickets[i % len(tickets)]["id"], mu[i % len(mu)], f"Сообщение обращения #{i + 1}", now_str()))
        i += 1
    i = 0
    while cnt("posts") < min_rows and i < 300:
        ex("INSERT INTO posts(author_id,title,body,created_at) VALUES(?,?,?,?)",
           (admin_id, f"Новость #{i + 1}", "Текст новости. **Markdown**.", now_str()))
        i += 1
    i = 0
    while cnt("audit") < min_rows and i < 300:
        ex("INSERT INTO audit(admin_id,action,detail,created_at) VALUES(?,?,?,?)",
           (admin_id, "system_action", f"Запись аудита #{i + 1}", now_str()))
        i += 1
    i = 0
    while cnt("user_templates") < min_rows and i < 300:
        ex("""INSERT INTO user_templates(user_id,name,title,work_type,subject,description,budget,tags,created_at)
               VALUES(?,?,?,?,?,?,?,?,?)""",
           (customers[i % len(customers)], f"Шаблон #{i + 1}", f"Тема шаблона #{i + 1}",
            WORK_TYPES[i % len(WORK_TYPES)], "Учебная дисциплина", "Описание шаблона",
            2000 + i * 100, "учебная", now_str()))
        i += 1
    i = 0
    pool = completed or orders
    while cnt("milestones") < min_rows and i < 300:
        o = pool[i % len(pool)]
        st = "paid" if o["state"] == "completed" else "pending"
        ex("""INSERT INTO milestones(order_id,title,amount,due_date,status,result_link,result_note,
               created_at,submitted_at,approved_at,paid_at) VALUES(?,?,?,?,?,?,?,?,?,?,?)""",
           (o["id"], f"Этап #{i + 1}", round((o["price"] or o["budget"]) / 2, 2),
            (date.today() + timedelta(days=i + 2)).isoformat(), st,
            "https://example.com/milestone" if st != "pending" else None, "Результат этапа",
            now_str(), now_str() if st != "pending" else None,
            now_str() if st == "paid" else None, now_str() if st == "paid" else None))
        i += 1
    i = 0
    pool = nonbidding or orders
    while cnt("order_members") < min_rows and i < 600:
        o = pool[i % len(pool)]
        if i < len(pool):
            uid, role, share = o["executor_id"], "lead", 100
        else:
            uid, role, share = executors[i % len(executors)], "co", 20
        ex("INSERT OR IGNORE INTO order_members(order_id,user_id,share_pct,role,status,created_at) "
           "VALUES(?,?,?,?,?,?)", (o["id"], uid, share, role, "accepted", now_str()))
        i += 1
    for o in pool:
        co = q("SELECT COALESCE(SUM(share_pct),0) s FROM order_members "
               "WHERE order_id=? AND role='co' AND status='accepted'", (o["id"],), one=True)["s"]
        ex("UPDATE order_members SET share_pct=? WHERE order_id=? AND role='lead'",
           (max(5, 100 - co), o["id"]))
    i = 0
    cats = ["Сделки", "Споры", "Оплата", "Авторы", "Заказчики", "API", "Безопасность", "Общее"]
    while cnt("kb_articles") < min_rows and i < 300:
        ex("INSERT INTO kb_articles(category,title,body,author_id,created_at,updated_at) VALUES(?,?,?,?,?,?)",
           (cats[i % len(cats)], f"Статья #{i + 1}", "Текст статьи базы знаний. **Markdown**.",
            admin_id, now_str(), now_str()))
        i += 1
    i = 0
    while cnt("api_tokens") < min_rows and i < 300:
        raw = f"token-{i + 1}-{uuid.uuid4().hex}"
        ex("INSERT INTO api_tokens(user_id,name,token_hash,created_at,last_used) VALUES(?,?,?,?,?)",
           (all_users[i % len(all_users)], f"Токен #{i + 1}",
            hashlib.sha256(raw.encode()).hexdigest(), now_str(), None))
        i += 1
    i = 0
    while cnt("saved_searches") < min_rows and i < 300:
        params = {"q": f"запрос {i + 1}", "type": WORK_TYPES[i % len(WORK_TYPES)]}
        ex("INSERT INTO saved_searches(user_id,name,params,last_checked,created_at) VALUES(?,?,?,?,?)",
           (executors[i % len(executors)], f"Фильтр #{i + 1}",
            json.dumps(params, ensure_ascii=False), now_str(), now_str()))
        i += 1
    services = q("SELECT id FROM services ORDER BY id")
    reviews = q("SELECT id FROM reviews ORDER BY id")
    i = 0
    rt = ["order", "service", "user", "review"]
    while cnt("reports") < min_rows and i < 300:
        tt = rt[i % len(rt)]
        tid = (orders[i % len(orders)]["id"] if tt == "order" else
               services[i % len(services)]["id"] if tt == "service" else
               all_users[i % len(all_users)] if tt == "user" else reviews[i % len(reviews)]["id"])
        st = "open" if i % 2 else "resolved"
        ex("""INSERT INTO reports(reporter_id,target_type,target_id,reason,status,created_at,resolved_by,resolution)
               VALUES(?,?,?,?,?,?,?,?)""",
           (all_users[i % len(all_users)], tt, tid, f"Жалоба #{i + 1}", st, now_str(),
            admin_id if st == "resolved" else None, "Рассмотрено" if st == "resolved" else None))
        i += 1
    i = 0
    while cnt("skill_tests") < min_rows and i < 300:
        qs = [{"q": f"Вопрос {j + 1}?", "options": ["Вариант A", "Вариант B", "Вариант C"],
               "answer": j % 3} for j in range(4)]
        ex("INSERT INTO skill_tests(title,description,questions,pass_score,created_at) VALUES(?,?,?,?,?)",
           (f"Тест #{i + 1}", "Описание теста", json.dumps(qs, ensure_ascii=False), 70, now_str()))
        i += 1
    tests = q("SELECT id FROM skill_tests ORDER BY id")
    i = 0
    while cnt("test_results") < min_rows and i < 300:
        score = 50 + (i % 5) * 10
        ex("INSERT INTO test_results(user_id,test_id,score,passed,created_at) VALUES(?,?,?,?,?)",
           (executors[i % len(executors)], tests[i % len(tests)]["id"], score,
            1 if score >= 70 else 0, now_str()))
        i += 1
    i = 0
    while cnt("portfolio_items") < min_rows and i < 300:
        ex("INSERT INTO portfolio_items(user_id,title,description,link,created_at) VALUES(?,?,?,?,?)",
           (executors[i % len(executors)], f"Работа #{i + 1}", "Описание работы",
            "https://example.com", now_str()))
        i += 1
    return {t: cnt(t) for t in TABLES}

def remove_demo_word():
    variants = ["демо", "Демо", "ДЕМО", "demo", "Demo", "DEMO"]
    changed = {}
    conn = db()
    try:
        for t in TABLES:
            cols = [r["name"] for r in conn.execute(f"PRAGMA table_info({t})")
                    if (r["type"] or "").upper() == "TEXT"]
            n = 0
            for c in cols:
                cond = " OR ".join([f"{c} LIKE '%{w}%'" for w in variants])
                cnt = conn.execute(f"SELECT COUNT(*) FROM {t} WHERE {cond}").fetchone()[0]
                if not cnt:
                    continue
                if t == "users" and c == "login":
                    conn.execute(f"""UPDATE OR IGNORE {t} SET {c}=
                        REPLACE(REPLACE(REPLACE({c},'demo_customer_','client_'),
                        'demo_executor_','writer_'),'demo','user') WHERE {cond}""")
                elif t == "promos" and c == "code":
                    conn.execute(f"UPDATE OR IGNORE {t} SET {c}=REPLACE({c},'DEMO','PROMO') WHERE {cond}")
                else:
                    expr = c
                    for w in variants:
                        expr = f"REPLACE({expr},'{w}','')"
                    expr = f"TRIM(REPLACE(REPLACE({expr},'  ',' '),'- ',''),' -')"
                    conn.execute(f"UPDATE {t} SET {c}={expr} WHERE {cond}")
                n += cnt
            if n:
                changed[t] = n
        conn.execute("UPDATE users SET pass_hash=? WHERE login LIKE 'client_%' OR login LIKE 'writer_%'",
                     (generate_password_hash(GEN_PASSWORD),))
        conn.execute("UPDATE users SET name='Пользователь ' || id WHERE TRIM(name)=''")
        conn.execute("UPDATE orders SET title='Заявка #' || id WHERE TRIM(title)=''")
        conn.commit()
    finally:
        conn.close()
    return changed

def demo_word_counts():
    variants = ["демо", "Демо", "ДЕМО", "demo", "Demo", "DEMO"]
    res = {}
    conn = db()
    try:
        for t in TABLES:
            cols = [r["name"] for r in conn.execute(f"PRAGMA table_info({t})")
                    if (r["type"] or "").upper() == "TEXT"]
            if not cols:
                continue
            like = " OR ".join([f"{c} LIKE '%{w}%'" for c in cols for w in variants])
            n = conn.execute(f"SELECT COUNT(*) FROM {t} WHERE {like}").fetchone()[0]
            if n:
                res[t] = n
    finally:
        conn.close()
    return res

def load_settings():
    d = dict(SETTING_DEFAULTS)
    for r in q("SELECT key,value FROM settings"):
        if r["key"] in d:
            d[r["key"]] = r["value"]
    return {"auto_accept_days": int(d["auto_accept_days"]), "max_revisions": int(d["max_revisions"]),
            "commission": float(d["commission"]), "bidding_ttl_days": int(d["bidding_ttl_days"]),
            "boost_price": float(d["boost_price"]), "boost_days": int(d["boost_days"]),
            "announcement": d["announcement"]}

def get_settings():
    if has_request_context():
        if not hasattr(g, "settings"):
            g.settings = load_settings()
        return g.settings
    return load_settings()

def set_setting(key, value):
    ex("INSERT OR REPLACE INTO settings(key,value) VALUES(?,?)", (key, str(value)))

# ============================== ХЕЛПЕРЫ =====================================
def log_event(oid, uid, text, from_state=None, to_state=None):
    ex("INSERT INTO events(order_id,user_id,text,from_state,to_state,created_at) VALUES(?,?,?,?,?,?)",
       (oid, uid, text, from_state, to_state, now_str()))

def prefs_of(u):
    try:
        return json.loads(u["prefs"] or "{}")
    except (ValueError, TypeError, KeyError):
        return {}

def notify(uid, text, link=None, cat=None):
    if not uid:
        return
    if cat:
        u = q("SELECT prefs FROM users WHERE id=?", (uid,), one=True)
        if u and prefs_of(u).get(cat) is False:
            return
    ex("INSERT INTO notifications(user_id,text,link,is_read,created_at) VALUES(?,?,?,0,?)",
       (uid, text, link, now_str()))

def notify_admins(text, link=None):
    for a in q("SELECT id FROM users WHERE role='admin'"):
        notify(a["id"], text, link)
    # Отправить в Telegram если настроен
    if TELEGRAM_BOT_TOKEN and TELEGRAM_CHAT_ID:
        try:
            send_telegram_notify(text, link)
        except Exception as e:
            app.logger.error(f"Telegram notify failed: {e}")

def send_telegram_notify(text, link=None):
    """Отправка уведомления в Telegram."""
    import urllib.request
    import json
    
    message = text
    if link:
        message += f"\n\n{link}"
    
    url = f"https://api.telegram.org/bot{TELEGRAM_BOT_TOKEN}/sendMessage"
    data = json.dumps({
        "chat_id": TELEGRAM_CHAT_ID,
        "text": message,
        "parse_mode": "HTML"
    }).encode("utf-8")
    
    req = urllib.request.Request(url, data=data, headers={"Content-Type": "application/json"})
    urllib.request.urlopen(req, timeout=5)

def tx(uid, amount, kind, oid=None, note=""):
    ex("INSERT INTO transactions(user_id,amount,kind,order_id,note,created_at) VALUES(?,?,?,?,?,?)",
       (uid, round(amount, 2), kind, oid, note, now_str()))

def audit(action, detail=""):
    if g.user and g.user["role"] == "admin":
        ex("INSERT INTO audit(admin_id,action,detail,created_at) VALUES(?,?,?,?)",
           (g.user["id"], action, detail, now_str()))

def order_link(oid):
    return f"/order/{oid}"

def set_state(o, new_state, uid, comment):
    if new_state not in TRANSITIONS.get(o["state"], set()):
        return False
    deadline = o["review_deadline"]
    if new_state == "customer_review":
        deadline = (datetime.now() + timedelta(days=get_settings()["auto_accept_days"])).strftime(FMT)
    elif o["state"] == "customer_review":
        deadline = None
    ex("UPDATE orders SET state=?, review_deadline=?, updated_at=? WHERE id=?",
       (new_state, deadline, now_str(), o["id"]))
    log_event(o["id"], uid, comment, o["state"], new_state)
    return True

def team_of(o):
    rows = q("""SELECT m.*, u.name FROM order_members m JOIN users u ON u.id=m.user_id
                WHERE m.order_id=? AND m.status='accepted' ORDER BY m.role DESC, m.id""", (o["id"],))
    if not rows and o["executor_id"]:
        u = q("SELECT name FROM users WHERE id=?", (o["executor_id"],), one=True)
        return [{"user_id": o["executor_id"], "name": u["name"], "share_pct": 100, "role": "lead"}]
    return rows

def accept_bid_atomic(o, b):
    promised = (datetime.now() + timedelta(days=b["days"])).strftime("%Y-%m-%d")
    conn = db()
    try:
        cur = conn.execute("UPDATE users SET balance=balance-?, held=held+? WHERE id=? AND balance>=?",
                           (b["price"], b["price"], o["customer_id"], b["price"]))
        if cur.rowcount != 1:
            conn.rollback(); return False, "Недостаточно средств на балансе. Пополните счёт."
        cur = conn.execute("UPDATE orders SET state='assigned', executor_id=?, price=?, paid_amount=0, "
                           "promised_date=?, assigned_at=?, updated_at=? WHERE id=? AND state='bidding'",
                           (b["executor_id"], b["price"], promised, now_str(), now_str(), o["id"]))
        if cur.rowcount != 1:
            conn.rollback(); return False, "Заявка уже не в стадии сбора ставок."
        conn.execute("UPDATE bids SET status='accepted' WHERE id=?", (b["id"],))
        conn.execute("UPDATE bids SET status='rejected' WHERE order_id=? AND id<>? AND status IN ('pending','countered')",
                     (o["id"], b["id"]))
        conn.execute("INSERT INTO order_members(order_id,user_id,share_pct,role,status,created_at) "
                     "VALUES(?,?,100,'lead','accepted',?)", (o["id"], b["executor_id"], now_str()))
        conn.execute("INSERT INTO transactions(user_id,amount,kind,order_id,note,created_at) VALUES(?,?,?,?,?,?)",
                     (o["customer_id"], -b["price"], "hold", o["id"],
                      f"Оплата заказа #{o['id']} (Hold)", now_str()))
        conn.commit(); return True, ""
    finally:
        conn.close()

def release_partial(o, amount, uid, note, kind="milestone"):
    price = o["price"] or 0
    paid = o["paid_amount"] or 0
    remaining = round(price - paid, 2)
    amount = round(min(amount, remaining), 2)
    if amount <= 0:
        return False
    st = get_settings()
    fee = round(amount * st["commission"], 2)
    net = round(amount - fee, 2)
    members = team_of(o)
    conn = db()
    try:
        cur = conn.execute("UPDATE orders SET paid_amount=paid_amount+?, updated_at=? "
                           "WHERE id=? AND state NOT IN ('completed','cancelled')",
                           (amount, now_str(), o["id"]))
        if cur.rowcount != 1:
            conn.rollback(); return False
        conn.execute("UPDATE users SET held=held-? WHERE id=?", (amount, o["customer_id"]))
        for m in members:
            share = round(net * m["share_pct"] / 100, 2)
            conn.execute("UPDATE users SET balance=balance+? WHERE id=?", (share, m["user_id"]))
            conn.execute("INSERT INTO transactions(user_id,amount,kind,order_id,note,created_at) VALUES(?,?,?,?,?,?)",
                         (m["user_id"], share, kind, o["id"],
                          f"{note} (доля {m['share_pct']}%)", now_str()))
        if fee > 0:
            conn.execute("INSERT INTO transactions(user_id,amount,kind,order_id,note,created_at) VALUES(NULL,?,?,?,?,?)",
                         (fee, "commission", o["id"], f"Комиссия с заказа #{o['id']}", now_str()))
        new_paid = round(paid + amount, 2)
        if new_paid >= price:
            conn.execute("UPDATE orders SET state='completed', review_deadline=NULL WHERE id=?", (o["id"],))
        conn.commit()
    finally:
        conn.close()
    log_event(o["id"], uid, f"{note}. Выплачено {amount:.2f} ₽", o["state"],
              "completed" if new_paid >= price else o["state"])
    notify(o["customer_id"], f"По заказу #{o['id']} выплачено {amount:.2f} ₽: {note}", order_link(o["id"]), "money")
    for m in members:
        notify(m["user_id"], f"Выплата по заказу #{o['id']}: {note}", order_link(o["id"]), "money")
    return True

def settle(o, uid, note, exec_pct=100, cancel=False):
    price = o["price"] or 0
    remaining = round(price - (o["paid_amount"] or 0), 2)
    exec_pct = min(100, max(0, exec_pct))
    to_exec = round(remaining * exec_pct / 100, 2)
    back_cust = round(remaining - to_exec, 2)
    st = get_settings()
    fee = round(to_exec * st["commission"], 2)
    net = round(to_exec - fee, 2)
    members = team_of(o)
    new_state = "cancelled" if cancel and exec_pct == 0 else "completed"
    conn = db()
    try:
        cur = conn.execute("UPDATE orders SET state=?, paid_amount=?, review_deadline=NULL, updated_at=? "
                           "WHERE id=? AND state IN ('customer_review','disputed')",
                           (new_state, price, now_str(), o["id"]))
        if cur.rowcount != 1:
            conn.rollback(); return False
        conn.execute("UPDATE users SET held=held-? WHERE id=?", (remaining, o["customer_id"]))
        if back_cust > 0:
            conn.execute("UPDATE users SET balance=balance+? WHERE id=?", (back_cust, o["customer_id"]))
            conn.execute("INSERT INTO transactions(user_id,amount,kind,order_id,note,created_at) VALUES(?,?,?,?,?,?)",
                         (o["customer_id"], back_cust, "refund", o["id"],
                          f"Возврат по заказу #{o['id']}", now_str()))
        for m in members:
            share = round(net * m["share_pct"] / 100, 2)
            conn.execute("UPDATE users SET balance=balance+? WHERE id=?", (share, m["user_id"]))
            conn.execute("INSERT INTO transactions(user_id,amount,kind,order_id,note,created_at) VALUES(?,?,?,?,?,?)",
                         (m["user_id"], share, "payout", o["id"],
                          f"{note} (доля {m['share_pct']}%)", now_str()))
        if fee > 0:
            conn.execute("INSERT INTO transactions(user_id,amount,kind,order_id,note,created_at) VALUES(NULL,?,?,?,?,?)",
                         (fee, "commission", o["id"], f"Комиссия с заказа #{o['id']}", now_str()))
        conn.commit()
    finally:
        conn.close()
    log_event(o["id"], uid, f"{note}. Выплата {to_exec:.2f} ₽ ({exec_pct}%)"
              + (f", возврат {back_cust:.2f} ₽" if back_cust else ""), o["state"], new_state)
    notify(o["customer_id"], f"Заказ #{o['id']} закрыт: {note}", order_link(o["id"]), "money")
    for m in members:
        notify(m["user_id"], f"Заказ #{o['id']} закрыт: {note}", order_link(o["id"]), "money")
    return True

def refund_bidding(o, uid, note):
    ex("UPDATE orders SET state='cancelled', review_deadline=NULL, updated_at=? WHERE id=? AND state='bidding'",
       (now_str(), o["id"]))
    log_event(o["id"], uid, note, "bidding", "cancelled")
    notify(o["customer_id"], f"Заказ #{o['id']} отменён. {note}", order_link(o["id"]), "system")

_lock = threading.Lock()

def process_auto_accept():
    days = get_settings()["auto_accept_days"]
    for o in q("SELECT * FROM orders WHERE state='customer_review' AND review_deadline<=?", (now_str(),)):
        settle(o, None, f"Авто-приёмка через {days} дн.")

def _remind(o, kind, uid, text):
    if q("SELECT 1 x FROM reminders WHERE order_id=? AND kind=?", (o["id"], kind), one=True):
        return
    ex("INSERT INTO reminders(order_id,kind,created_at) VALUES(?,?,?)", (o["id"], kind, now_str()))
    notify(uid, text, order_link(o["id"]))

def process_reminders():
    tomorrow = (date.today() + timedelta(days=1)).isoformat()
    ph = ",".join("?" * len(WORK_STATES))
    for o in q(f"SELECT * FROM orders WHERE state IN ({ph}) AND promised_date=?",
               tuple(WORK_STATES) + (tomorrow,)):
        _remind(o, "due_exec", o["executor_id"], f"Завтра срок по заказу #{o['id']}")
    soon = (datetime.now() + timedelta(days=1)).strftime(FMT)
    for o in q("SELECT * FROM orders WHERE state='customer_review' AND review_deadline BETWEEN ? AND ?",
               (now_str(), soon)):
        _remind(o, "due_review", o["customer_id"], f"Скоро авто-приёмка заказа #{o['id']}")

def process_bidding_ttl():
    days = get_settings()["bidding_ttl_days"]
    if days <= 0:
        return
    cutoff = (datetime.now() - timedelta(days=days)).strftime(FMT)
    for o in q("SELECT * FROM orders WHERE state='bidding' AND created_at<=?", (cutoff,)):
        refund_bidding(o, None, f"Авто-отмена: ставки не собраны за {days} дн.")

def run_all_timers():
    if not _lock.acquire(blocking=False):
        return
    try:
        process_auto_accept(); process_reminders(); process_bidding_ttl()
    finally:
        _lock.release()

def timeout_worker():
    while True:
        try:
            run_all_timers()
        except Exception:
            pass
        time.sleep(60)

LOGIN_LOCK = threading.Lock()

def login_blocked(login_):
    """Check if login is blocked based on failed attempts in DB."""
    with LOGIN_LOCK:
        rec = q("SELECT * FROM login_failures WHERE login=?", (login_,), one=True)
        if rec:
            last_time = datetime.strptime(rec["last_attempt"], FMT)
            if (datetime.now() - last_time).total_seconds() >= 900:
                ex("DELETE FROM login_failures WHERE login=?", (login_,))
                return False
            if rec["attempts"] >= 5:
                return True
        return False

def login_fail(login_):
    """Record a failed login attempt."""
    with LOGIN_LOCK:
        rec = q("SELECT * FROM login_failures WHERE login=?", (login_,), one=True)
        if rec:
            # Check if we should reset (more than 15 minutes since first attempt)
            last_time = datetime.strptime(rec["last_attempt"], FMT)
            if (datetime.now() - last_time).total_seconds() >= 900:
                ex("DELETE FROM login_failures WHERE login=?", (login_,))
                ex("INSERT INTO login_failures(login,attempts,last_attempt) VALUES(?,?,?)",
                   (login_, 1, now_str()))
            else:
                new_count = rec["attempts"] + 1
                ex("UPDATE login_failures SET attempts=?, last_attempt=? WHERE login=?",
                   (new_count, now_str(), login_))
                if new_count >= 5:
                    ex("UPDATE login_failures SET last_attempt=? WHERE login=?",
                       (now_str(), login_))
        else:
            ex("INSERT INTO login_failures(login,attempts,last_attempt) VALUES(?,?,?)",
               (login_, 1, now_str()))

def login_ok(login_):
    """Clear failed login attempts."""
    with LOGIN_LOCK:
        ex("DELETE FROM login_failures WHERE login=?", (login_,))

def rate_limit_check(ip, endpoint, limit=10, window=300):
    """Check if IP is rate limited. Returns (allowed, remaining_attempts)."""
    now = now_str()
    window_start = (datetime.now() - timedelta(seconds=window)).strftime(FMT)
    
    rec = q("SELECT * FROM rate_limits WHERE ip=? AND endpoint=?", (ip, endpoint), one=True)
    
    if not rec:
        ex("INSERT INTO rate_limits(ip,endpoint,attempts,window_start) VALUES(?,?,?,?)",
           (ip, endpoint, 1, now))
        return True, limit - 1
    
    # Check if window expired
    if rec["window_start"] < window_start:
        ex("UPDATE rate_limits SET attempts=?, window_start=? WHERE ip=? AND endpoint=?",
           (1, now, ip, endpoint))
        return True, limit - 1
    
    # Check if limit exceeded
    if rec["attempts"] >= limit:
        return False, 0
    
    # Increment attempts
    new_count = rec["attempts"] + 1
    ex("UPDATE rate_limits SET attempts=? WHERE ip=? AND endpoint=?",
       (new_count, ip, endpoint))
    return True, limit - new_count

def rate_limit_reset(ip, endpoint):
    """Reset rate limit for IP and endpoint."""
    ex("DELETE FROM rate_limits WHERE ip=? AND endpoint=?", (ip, endpoint))

def login_required(f):
    @wraps(f)
    def w(*a, **k):
        if not g.user:
            flash("Войдите в систему.", "error")
            return redirect(url_for("login"))
        return f(*a, **k)
    return w

def role_required(*roles):
    def dec(f):
        @wraps(f)
        def w(*a, **k):
            if not g.user:
                return redirect(url_for("login"))
            if g.user["role"] not in roles:
                abort(403)
            return f(*a, **k)
        return w
    return dec

def get_order(oid):
    o = q("""SELECT o.*, c.name AS customer_name, e.name AS executor_name
             FROM orders o JOIN users c ON c.id=o.customer_id
             LEFT JOIN users e ON e.id=o.executor_id WHERE o.id=?""", (oid,), one=True)
    if not o:
        abort(404)
    return o

def check_and_update_payment_status(oid):
    """Проверить статус платежа в ЮKassa и обновить ставку если оплачено."""
    if not YOOKASSA_AVAILABLE:
        return False
    
    # Найти ставку со статусом payment_pending для этого заказа
    b = q("SELECT * FROM bids WHERE order_id=? AND status='payment_pending' LIMIT 1", (oid,), one=True)
    if not b:
        return False
    
    payment_id = b["payment_id"] if "payment_id" in b.keys() else None
    if not payment_id:
        app.logger.warning(f"No payment_id for bid {b['id']}")
        return False
    
    try:
        payment = Payment.find_one(payment_id)
        app.logger.info(f"Payment status check: payment_id={payment_id}, status={payment.status}")
        
        if payment.status == "succeeded":
            # Обновить ставку на accepted
            conn = db()
            try:
                conn.execute("UPDATE bids SET status='accepted' WHERE id=?", (b["id"],))
                conn.execute("UPDATE bids SET status='rejected' WHERE order_id=? AND id!=? AND status IN ('pending','countered','payment_pending','payment_countered')", (oid, b["id"]))
                conn.commit()
                app.logger.info(f"Payment confirmed: bid {b['id']} accepted, order {oid}")
                log_event(oid, None, f"Оплата подтверждена: {b['price']:.2f} ₽", "bidding", "assigned")
                notify(b["executor_id"], f"Ставка принята по #{oid}", order_link(oid), "bid")
                return True
            finally:
                conn.close()
        elif payment.status == "canceled":
            # Платеж отменен
            ex("UPDATE bids SET status='rejected' WHERE id=?", (b["id"],))
            ex("UPDATE orders SET payment_bid_id=NULL WHERE id=?", (oid,))
            app.logger.info(f"Payment canceled for bid {b['id']}")
            return False
    except Exception as e:
        app.logger.error(f"Error checking payment status: {e}")
    
    return False

def can_view(o, u):
    if not u:
        return False
    return (u["role"] == "admin" or u["id"] == o["customer_id"]
            or (o["executor_id"] and u["id"] == o["executor_id"])
            or (o["state"] == "bidding" and u["role"] == "executor")
            or bool(q("SELECT 1 x FROM order_members WHERE order_id=? AND user_id=? AND status='accepted'",
                      (o["id"], u["id"]), one=True)))

def back(oid):
    return redirect(url_for("order_detail", oid=oid))

def is_safe_file(file_storage, allowed_ext):
    """Проверяет файл по расширению и сигнатурам (magic bytes)."""
    if not file_storage or not file_storage.filename:
        return False
    
    ext = file_storage.filename.rsplit(".", 1)[-1].lower() if "." in file_storage.filename else ""
    if ext not in allowed_ext:
        return False
    
    # Check magic bytes (file signature)
    file_storage.seek(0)
    header = file_storage.read(8)
    file_storage.seek(0)
    
    # Known safe signatures
    SAFE_SIGNATURES = {
        "pdf": [b"%PDF-"],
        "doc": [b"\xD0\xCF\x11\xE0"],  # DOC (older format)
        "docx": [b"PK\x03\x04"],  # ZIP-based
        "odt": [b"PK\x03\x04"],  # ZIP-based
        "txt": [b"", b"\xef\xbb\xbf"],  # Plain or UTF-8 BOM
        "rtf": [b"{\\rtf"],
        "zip": [b"PK\x03\x04"],
        "rar": [b"Rar!\x1A\x07"],
        "7z": [b"7z\xBC\xAF\x27\x1C"],
        "png": [b"\x89PNG\r\n\x1A\n"],
        "jpg": [b"\xFF\xD8\xFF"],
        "jpeg": [b"\xFF\xD8\xFF"],
        "gif": [b"GIF87a", b"GIF89a"],
        "webp": [b"RIFF", b"WEBP"],
        "pptx": [b"PK\x03\x04"],
        "xlsx": [b"PK\x03\x04"],
        "ipynb": [b"{", b"[", b" "],
        "py": [b"#!", b"#", b" ", b"\n"],
        "tex": [b"%"],
    }
    
    if ext in SAFE_SIGNATURES:
        for sig in SAFE_SIGNATURES[ext]:
            if header.startswith(sig):
                return True
        return False
    
    return True  # Allow unknown types if extension is valid

def save_upload(field, oid, uid, kind):
    f = request.files.get(field)
    if not f or not f.filename:
        return None
    
    if not is_safe_file(f, ALLOWED_EXT):
        flash("Недопустимый тип файла.", "error")
        return None
    
    ext = f.filename.rsplit(".", 1)[-1].lower() if "." in f.filename else ""
    stored = uuid.uuid4().hex + "." + ext
    f.save(os.path.join(UPLOAD_DIR, stored))
    return ex("INSERT INTO files(order_id,user_id,kind,orig_name,stored_name,created_at) VALUES(?,?,?,?,?,?)",
              (oid, uid, kind, f.filename, stored, now_str()))

def save_avatar(file_storage, user_id):
    """Сохраняет аватар пользователя, удаляет старый."""
    if not file_storage or not file_storage.filename:
        return None
    
    if not is_safe_file(file_storage, IMG_EXT):
        flash("Разрешены только изображения (jpg, png, gif, webp).", "error")
        return None
    
    ext = file_storage.filename.rsplit(".", 1)[-1].lower() if "." in file_storage.filename else ""
    u = q("SELECT avatar FROM users WHERE id=?", (user_id,), one=True)
    if u and u["avatar"]:
        old_path = os.path.join(AVATAR_DIR, u["avatar"])
        if os.path.exists(old_path):
            try:
                os.remove(old_path)
            except OSError:
                pass
    stored = f"avatar_{user_id}_{uuid.uuid4().hex[:8]}.{ext}"
    file_storage.save(os.path.join(AVATAR_DIR, stored))
    ex("UPDATE users SET avatar=? WHERE id=?", (stored, user_id))
    return stored

def parse_float(s, default=0.0):
    try:
        return float((s or "").replace(",", "."))
    except ValueError:
        return default

def parse_tags(s):
    tags = [t.strip().lower() for t in (s or "").split(",") if t.strip()]
    return ",".join(dict.fromkeys(tags))[:200]

def rating_of(uid):
    r = q("SELECT AVG(stars) a, COUNT(*) c FROM reviews WHERE target_id=?", (uid,), one=True)
    return (round(r["a"], 1) if r["a"] else None, r["c"])

def done_count(uid):
    return q("SELECT COUNT(*) c FROM orders WHERE state='completed' AND (customer_id=? OR executor_id=?)",
             (uid, uid), one=True)["c"]

def earned_of(uid):
    return q("SELECT COALESCE(SUM(amount),0) s FROM transactions WHERE user_id=? AND kind IN ('payout','milestone')",
             (uid,), one=True)["s"]

def level_of(done):
    if done >= 50: return ("Мастер", "🏆")
    if done >= 20: return ("Эксперт", "💎")
    if done >= 5:  return ("Автор", "✍️")
    return ("Новичок", "🌱")

def response_time(uid):
    r = q("SELECT AVG(julianday(started_at) - julianday(assigned_at)) d FROM orders "
          "WHERE executor_id=? AND started_at IS NOT NULL AND assigned_at IS NOT NULL", (uid,), one=True)
    return round(r["d"], 1) if r["d"] is not None else None

def achievements_of(u):
    done = done_count(u["id"])
    earned = earned_of(u["id"])
    rating, cnt = rating_of(u["id"])
    svc = q("SELECT COUNT(*) c FROM services WHERE executor_id=?", (u["id"],), one=True)["c"]
    tests = q("SELECT COUNT(*) c FROM test_results WHERE user_id=? AND passed=1", (u["id"],), one=True)["c"]
    return [("🌱", "Первый шаг", "Завершён первый заказ", done >= 1),
            ("✍️", "Профи", "5 завершённых заказов", done >= 5),
            ("💎", "Эксперт", "20 завершённых заказов", done >= 20),
            ("🏆", "Мастер", "50 завершённых заказов", done >= 50),
            ("💰", "Первая тысяча", "Заработано 1 000 ₽", earned >= 1000),
            ("🤑", "Сто тысяч", "Заработано 100 000 ₽", earned >= 100000),
            ("⭐", "Любимчик", "Рейтинг 4.8+ (от 3 отзывов)", bool(rating and rating >= 4.8 and cnt >= 3)),
            ("🛍", "Витрина", "Опубликована услуга", svc >= 1),
            ("✔", "Проверенный", "Верификация админом", bool(u["is_verified"])),
            ("🧪", "Тестирован", "Сдан тест навыков", tests >= 1)]

def online_of(u):
    ls = u["last_seen"] if "last_seen" in u.keys() else None
    if not ls:
        return False
    try:
        return (datetime.now() - datetime.strptime(ls, FMT)).total_seconds() < 300
    except ValueError:
        return False

def is_boosted(o):
    bu = o["boosted_until"] if "boosted_until" in o.keys() else None
    return bool(bu and bu > now_str())

def onboarding(u):
    if u["role"] == "customer":
        steps = [(bool(u["bio"]), "Заполните профиль", "/profile"),
                 (u["balance"] > 0 or u["held"] > 0, "Пополните баланс", "/topup"),
                 (q("SELECT COUNT(*) c FROM orders WHERE customer_id=?", (u["id"],), one=True)["c"] > 0,
                  "Создайте первую заявку", "/order/new")]
    elif u["role"] == "executor":
        steps = [(bool(u["bio"] and u["specialization"]), "Заполните профиль", "/profile"),
                 (q("SELECT COUNT(*) c FROM services WHERE executor_id=?", (u["id"],), one=True)["c"] > 0,
                  "Опубликуйте услугу", "/service/new"),
                 (q("SELECT COUNT(*) c FROM test_results WHERE user_id=? AND passed=1", (u["id"],), one=True)["c"] > 0,
                  "Сдайте тест навыков", "/tests")]
    else:
        steps = []
    return [(ok, label, url) for ok, label, url in steps if not ok]

def paginate(count_sql, rows_sql, count_params, rows_params, page, per=PER_PAGE):
    total = q(count_sql, count_params, one=True)["c"]
    pages = max(1, (total + per - 1) // per)
    page = min(max(1, page), pages)
    rows = q(rows_sql + " LIMIT ? OFFSET ?", tuple(rows_params) + (per, (page - 1) * per))
    return rows, page, pages, total

def daily_series(sql, params, days=14):
    rows = {r["d"]: r["v"] for r in q(sql, params)}
    return [((date.today() - timedelta(days=i)).isoformat(),
             round(rows.get((date.today() - timedelta(days=i)).isoformat(), 0), 2))
            for i in range(days - 1, -1, -1)]

def donut_parts(counter):
    total = sum(counter.values()) or 1
    parts, stops, acc = [], [], 0.0
    for i, (label, v) in enumerate(counter.items()):
        if v <= 0:
            continue
        c = PALETTE[i % len(PALETTE)]
        stops.append(f"{c} {acc / total * 100:.2f}% {(acc + v) / total * 100:.2f}%")
        parts.append((label, v, c)); acc += v
    return parts, "conic-gradient(" + (",".join(stops) if stops else "var(--line) 0 100%") + ")"

def exec_only(o):
    return g.user["role"] == "executor" and o["executor_id"] == g.user["id"]

def has_result(o):
    return bool(o["result_link"] or q("SELECT id FROM files WHERE order_id=? AND kind IN ('draft','result')",
                                       (o["id"],), one=True))

def md(text):
    s = escape(text or "")
    s = re.sub(r"\*\*(.+?)\*\*", r"<b>\1</b>", s)
    s = re.sub(r"\*(.+?)\*", r"<i>\1</i>", s)
    s = re.sub(r"`(.+?)`", r"<code>\1</code>", s)
    s = re.sub(r"\[(.+?)\]\((https?://[^\s)]+)\)", r'<a href="\2" target="_blank" rel="noopener">\1</a>', s)
    out, in_list = [], False
    for ln in s.split("\n"):
        if ln.startswith("- "):
            if not in_list:
                out.append("<ul>"); in_list = True
            out.append(f"<li>{ln[2:]}</li>")
        else:
            if in_list:
                out.append("</ul>"); in_list = False
            out.append(ln)
    if in_list:
        out.append("</ul>")
    return Markup("<br>".join(out).replace("<br><ul>", "<ul>").replace("</ul><br>", "</ul>"))

def api_user():
    h = request.headers.get("Authorization", "")
    if not h.startswith("Bearer "):
        return None
    th = hashlib.sha256(h[7:].strip().encode()).hexdigest()
    row = q("SELECT u.* FROM api_tokens t JOIN users u ON u.id=t.user_id WHERE t.token_hash=?", (th,), one=True)
    if row:
        ex("UPDATE api_tokens SET last_used=? WHERE token_hash=?", (now_str(), th))
        return row

def table_counts():
    return {t: q(f"SELECT COUNT(*) c FROM {t}", one=True)["c"] for t in TABLES}

def backup_list():
    items = []
    for fn in sorted(os.listdir(BACKUP_DIR), reverse=True):
        if fn.endswith(".db"):
            items.append({"name": fn, "size": f"{os.path.getsize(os.path.join(BACKUP_DIR, fn)) / 1024:.1f} KB"})
    return items

def global_search(s):
    like = f"%{s}%"
    queries = {
        "users": ("SELECT id,login,name,role FROM users WHERE login LIKE ? OR name LIKE ? LIMIT 10", (like, like)),
        "orders": ("SELECT id,title,state,price FROM orders WHERE title LIKE ? OR description LIKE ? LIMIT 10", (like, like)),
        "services": ("SELECT id,title,price FROM services WHERE title LIKE ? OR description LIKE ? LIMIT 10", (like, like)),
        "posts": ("SELECT id,title FROM posts WHERE title LIKE ? OR body LIKE ? LIMIT 10", (like, like)),
        "kb_articles": ("SELECT id,title,category FROM kb_articles WHERE title LIKE ? OR body LIKE ? LIMIT 10", (like, like)),
        "tickets": ("SELECT id,subject,status FROM tickets WHERE subject LIKE ? LIMIT 10", (like,)),
    }
    res = {}
    for t, (sql, args) in queries.items():
        rows = q(sql, args)
        if rows:
            res[t] = [dict(r) for r in rows]
    return res

def integrity_report():
    conn = db()
    try:
        return {"integrity_check": [tuple(r) for r in conn.execute("PRAGMA integrity_check")],
                "foreign_key_check": [tuple(r) for r in conn.execute("PRAGMA foreign_key_check")]}
    finally:
        conn.close()

def reconcile_report():
    ph = ",".join("?" * len(HOLD_STATES))
    expected = q(f"SELECT COALESCE(SUM(price - paid_amount),0) s FROM orders WHERE state IN ({ph})",
                 tuple(HOLD_STATES), one=True)["s"]
    actual = q("SELECT COALESCE(SUM(held),0) s FROM users", one=True)["s"]
    return {"expected_held": round(expected, 2), "actual_held": round(actual, 2),
            "diff": round(actual - expected, 2),
            "negative_balances": [dict(r) for r in q("SELECT id,login,balance,held FROM users WHERE balance<0 OR held<0")]}

# ============================== BEFORE / GLOBALS ============================
def ensure_csrf():
    if "csrf" not in session:
        session["csrf"] = uuid.uuid4().hex
    return session["csrf"]

@app.before_request
def before():
    if request.method == "POST" and not request.path.startswith("/api/v1/") and not request.path.startswith("/webhook/"):
        token = request.form.get("csrf", "") or request.headers.get("X-CSRF-Token", "")
        if token != session.get("csrf", ""):
            abort(400, "CSRF token mismatch")
    g.user = None
    if "uid" in session:
        g.user = q("SELECT * FROM users WHERE id=?", (session["uid"],), one=True)
        if g.user and g.user["is_blocked"]:
            session.pop("uid", None); g.user = None
            flash("Аккаунт заблокирован администратором.", "error")
        elif g.user:
            ls = g.user["last_seen"]
            if not ls or (datetime.now() - datetime.strptime(ls, FMT)).total_seconds() > 60:
                ex("UPDATE users SET last_seen=? WHERE id=?", (now_str(), g.user["id"]))
    g.settings = load_settings()
    g.unread = q("SELECT COUNT(*) c FROM notifications WHERE user_id=? AND is_read=0",
                 (g.user["id"],), one=True)["c"] if g.user else 0
    g.open_tickets = q("SELECT COUNT(*) c FROM tickets WHERE status='open'", one=True)["c"] \
        if g.user and g.user["role"] == "admin" else 0
    g.open_reports = q("SELECT COUNT(*) c FROM reports WHERE status='open'", one=True)["c"] \
        if g.user and g.user["role"] == "admin" else 0
    g.disputes = q("SELECT COUNT(*) c FROM orders WHERE state='disputed'", one=True)["c"] \
        if g.user and g.user["role"] == "admin" else 0
    g.my_active = 0
    if g.user and g.user["role"] == "customer":
        g.my_active = q("SELECT COUNT(*) c FROM orders WHERE customer_id=? AND state NOT IN ('completed','cancelled')",
                        (g.user["id"],), one=True)["c"]
    elif g.user and g.user["role"] == "executor":
        g.my_active = q("SELECT COUNT(*) c FROM orders WHERE executor_id=? AND state NOT IN ('completed','cancelled')",
                        (g.user["id"],), one=True)["c"]
    process_auto_accept()

@app.after_request
def security_headers(resp):
    resp.headers.setdefault("X-Content-Type-Options", "nosniff")
    resp.headers.setdefault("X-Frame-Options", "DENY")
    resp.headers.setdefault("Referrer-Policy", "same-origin")
    return resp

@app.context_processor
def inject():
    def csrf():
        return Markup(f'<input type="hidden" name="csrf" value="{ensure_csrf()}">')
    return {"csrf": csrf, "csrf_token": ensure_csrf, "_": _}

app.jinja_env.globals.update(ROLES=ROLES, STATES=STATES, KINDS=KINDS, TX_KINDS=TX_KINDS,
                             WORK_TYPES=WORK_TYPES, WORK_STATES=WORK_STATES, STATE_STEP=STATE_STEP,
                             BID_STATUS=BID_STATUS, BOARD_COLS=BOARD_COLS, PRESETS=PRESETS,
                             NOTIF_CATS=NOTIF_CATS, IMG_EXT=IMG_EXT, TABLES=TABLES,
                             level_of=level_of, online_of=online_of, achievements_of=achievements_of,
                             is_boosted=is_boosted, onboarding=onboarding, prefs_of=prefs_of,
                             response_time=response_time, team_of=team_of,
                             YOOKASSA_AVAILABLE=YOOKASSA_AVAILABLE, LANGUAGES=LANGUAGES, _=_)

@app.template_global()
def page_url(p):
    args = request.args.to_dict(); args["page"] = p
    return request.path + "?" + urlencode(args)

@app.template_global()
def is_overdue(o):
    return bool(o["promised_date"] and o["state"] in WORK_STATES
                and o["promised_date"] < date.today().isoformat())

@app.template_filter("money")
def money_filter(v):
    return f"{(v or 0):,.2f} ₽".replace(",", " ")

@app.template_filter("dt")
def dt_filter(v):
    return v[:16] if v else "—"

@app.template_filter("stars")
def stars_filter(v):
    if not v:
        return "—"
    return "★" * int(round(v)) + "☆" * (5 - int(round(v)))

@app.template_filter("tags")
def tags_filter(v):
    return [t for t in (v or "").split(",") if t]

@app.template_filter("md")
def md_filter(v):
    return md(v)

@app.template_filter("ext")
def ext_filter(name):
    return name.rsplit(".", 1)[-1].lower() if "." in name else ""

def _err(code, emoji, msg):
    for k, v in (("user", None), ("unread", 0), ("open_tickets", 0), ("open_reports", 0),
                 ("disputes", 0), ("my_active", 0)):
        if not hasattr(g, k):
            setattr(g, k, v)
    if not hasattr(g, "settings"):
        g.settings = load_settings()
    return render_template("error.html", code=code, emoji=emoji, msg=msg), code

@app.errorhandler(400)
def e400(e): return _err(400, "🚧", "Некорректный запрос. Обновите страницу и повторите.")
@app.errorhandler(403)
def e403(e): return _err(403, "🔒", "Недостаточно прав для доступа к этому разделу.")
@app.errorhandler(404)
def e404(e): return _err(404, "🧭", "Страница не найдена.")
@app.errorhandler(500)
def e500(e): return _err(500, "💥", "Внутренняя ошибка сервера.")

@app.route("/favicon.ico")
def favicon():
    return Response('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 100 100">'
                    '<rect width="100" height="100" rx="22" fill="#0f1b2d"/>'
                    '<text x="50" y="70" font-size="54" text-anchor="middle">🎓</text></svg>',
                    mimetype="image/svg+xml")

@app.route("/healthz")
def healthz():
    return "ok"

# ============================== SEO ROUTES =============================
@app.route("/robots.txt")
def robots_txt():
    """Генерация robots.txt для SEO."""
    base_url = request.url_root.rstrip('/')
    robots = f"""User-agent: *
Allow: /
Disallow: /api/
Disallow: /admin/
Disallow: /login
Disallow: /register
Disallow: /profile/
Disallow: /settings
Disallow: /finance
Disallow: /withdraw
Disallow: /messages
Disallow: /notifications
Disallow: /favorites
Disallow: /webhook/
Disallow: /healthz

Sitemap: {base_url}/sitemap.xml
"""
    return Response(robots, mimetype="text/plain")

@app.route("/privacy")
def privacy():
    """Страница политики конфиденциальности."""
    return send_from_directory(BASE_DIR + "/static", "privacy.html")

@app.route("/sitemap.xml")
def sitemap_xml():
    """Генерация sitemap.xml для SEO."""
    base_url = request.url_root.rstrip('/')
    now = datetime.now().strftime("%Y-%m-%d")
    
    # Статические страницы
    pages = [
        {"loc": "/", "changefreq": "daily", "priority": "1.0"},
        {"loc": "/login", "changefreq": "monthly", "priority": "0.5"},
        {"loc": "/register", "changefreq": "monthly", "priority": "0.5"},
        {"loc": "/authors", "changefreq": "daily", "priority": "0.8"},
        {"loc": "/services", "changefreq": "daily", "priority": "0.8"},
    ]
    
    # Динамические страницы заказов (только публичные - в статусе bidding)
    try:
        orders = q("SELECT id, updated_at FROM orders WHERE state='bidding' ORDER BY id DESC LIMIT 100")
        for o in orders:
            pages.append({
                "loc": f"/order/{o['id']}",
                "lastmod": o['updated_at'][:10] if o['updated_at'] else now,
                "changefreq": "weekly",
                "priority": "0.7"
            })
    except:
        pass
    
    # Страницы исполнителей
    try:
        executors = q("SELECT id FROM users WHERE role='executor' AND is_blocked=0 LIMIT 50")
        for e in executors:
            pages.append({
                "loc": f"/user/{e['id']}",
                "changefreq": "monthly",
                "priority": "0.6"
            })
    except:
        pass
    
    # Генерация XML
    xml_parts = ['<?xml version="1.0" encoding="UTF-8"?>']
    xml_parts.append('<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">')
    
    for page in pages:
        xml_parts.append('<url>')
        xml_parts.append(f'<loc>{base_url}{page["loc"]}</loc>')
        if 'lastmod' in page:
            xml_parts.append(f'<lastmod>{page["lastmod"]}</lastmod>')
        xml_parts.append(f'<changefreq>{page["changefreq"]}</changefreq>')
        xml_parts.append(f'<priority>{page["priority"]}</priority>')
        xml_parts.append('</url>')
    
    xml_parts.append('</urlset>')
    
    return Response('\n'.join(xml_parts), mimetype="application/xml")

@app.route("/schema.json")
def schema_json():
    """JSON-LD структурированные данные для главной страницы."""
    base_url = request.url_root.rstrip('/')
    schema = {
        "@context": "https://schema.org",
        "@type": "WebSite",
        "name": "StudWorks",
        "description": "Платформа для заказа студенческих работ: курсовые, дипломы, рефераты, задачи",
        "url": base_url,
        "potentialAction": {
            "@type": "SearchAction",
            "target": f"{base_url}/search?q={{search_term_string}}",
            "query-input": "required name=search_term_string"
        },
        "sameAs": []
    }
    return jsonify(schema)

# ============================== YOOKASSA WEBHOOK =============================
@app.route("/webhook/yookassa", methods=["POST"])
def yookassa_webhook():
    # Логируем входящий запрос для отладки
    app.logger.info(f"YooKassa webhook received: headers={dict(request.headers)}")
    app.logger.info(f"YooKassa webhook body: {request.get_data(as_text=True)[:500]}")
    
    # === HMAC Signature Verification ===
    signature = request.headers.get("Content-Signature", "")
    if not signature:
        app.logger.warning("YooKassa webhook: missing signature header")
        return jsonify({"status": "error", "message": "Missing signature"}), 401
    
    # Extract HMAC value from header (format: "sha256=...")
    if not signature.startswith("sha256="):
        app.logger.warning("YooKassa webhook: invalid signature format")
        return jsonify({"status": "error", "message": "Invalid signature format"}), 401
    
    received_hash = signature[7:]  # Remove "sha256=" prefix
    
    # Calculate expected hash
    payload = request.get_data(as_text=True)
    expected_hash = hmac.new(
        YOOKASSA_SECRET_KEY.encode("utf-8"),
        payload.encode("utf-8"),
        hashlib.sha256
    ).hexdigest()
    
    if not hmac.compare_digest(received_hash, expected_hash):
        app.logger.error(f"YooKassa webhook: signature mismatch. Expected: {expected_hash}, Got: {received_hash}")
        return jsonify({"status": "error", "message": "Invalid signature"}), 401
    
    # Signature verified - process the webhook
    try:
        event_json = json.loads(payload)
        event_type = event_json.get("type")
        payment_data = event_json.get("object", {})
        payment_id = payment_data.get("id")
        status = payment_data.get("status")
        app.logger.info(f"YooKassa webhook: type={event_type}, payment_id={payment_id}, status={status}")
        
        if event_type == "notification" and status in ("succeeded", "waiting_for_capture", "canceled"):
            app.logger.info(f"YooKassa webhook: processing notification with status={status}")
            metadata = payment_data.get("metadata", {})
                            # print(f"DEBUG: YooKassa webhook metadata: {metadata}")
                            # print(f"DEBUG: metadata.get('type'): {metadata.get('type')}")
            user_id = metadata.get("user_id")
            amount_value = payment_data.get("amount", {}).get("value")
            bid_id = metadata.get("bid_id")
            order_id = metadata.get("order_id")
            
            app.logger.info(f"YooKassa webhook: metadata={metadata}, bid_id={bid_id}, order_id={order_id}, user_id={user_id}")
            
            if user_id and amount_value:
                user_id = int(user_id)
                amount = float(amount_value)
                
                # Если это оплата за ставку (type=accept_bid)
                if metadata.get("type") == "bid_payment" and bid_id and order_id:
                    bid_id = int(bid_id)
                    order_id = int(order_id)
                    app.logger.info(f"YooKassa webhook bid_payment: bid_id={bid_id}, order_id={order_id}")
                    
                    # Получить ставку
                    b = q("SELECT * FROM bids WHERE id=? AND status='payment_pending'", (bid_id,), one=True)
                    app.logger.info(f"YooKassa webhook: bid query result: {b}")
                    if b and b["order_id"] == order_id:
                        app.logger.info(f"YooKassa webhook: Bid found, order_id matches")
                        o = get_order(order_id)
                        app.logger.info(f"YooKassa webhook: bid={bid_id}, order={order_id}, customer_id={o['customer_id']}, metadata_user_id={user_id}")
                        if o["customer_id"] == user_id:
                            if status == "succeeded":
                                # Принять ставку
                                conn = db()
                                try:
                                    conn.execute("UPDATE bids SET status='accepted' WHERE id=?", (bid_id,))
                                    conn.execute("UPDATE bids SET status='rejected' WHERE order_id=? AND status IN ('pending','countered','payment_pending','payment_countered')", (order_id,))
                                    app.logger.info(f"Bid accepted after payment: bid={bid_id}, order={order_id}, status='accepted'")
                                    conn.commit()
                                    log_event(order_id, user_id, f"Оплата подтверждена: {b['price']:.2f} ₽", "bidding", "assigned")
                                    notify(b["executor_id"], f"Ставка принята по #{order_id}", order_link(order_id), "bid")
                                finally:
                                    conn.close()
                            elif status == "waiting_for_capture":
                                app.logger.info(f"Payment waiting_for_capture, waiting for succeeded")
                            elif status == "canceled":
                                app.logger.info(f"Payment canceled, marking bid as rejected")
                                ex("UPDATE bids SET status='rejected' WHERE id=?", (bid_id,))
                                ex("UPDATE orders SET payment_bid_id=NULL WHERE id=?", (order_id,))
                                notify(o["customer_id"], f"Платеж отменен по заказу #{order_id}", order_link(order_id), "money")
                        else:
                            app.logger.warning(f"YooKassa webhook: customer_id mismatch: order_customer={o['customer_id']}, metadata_user={user_id}")
                
                # Пополнение баланса
                existing = q("SELECT id FROM transactions WHERE note LIKE ? AND kind='topup'",
                             (f"YooKassa:{payment_id}%",), one=True)
                if not existing:
                    ex("UPDATE users SET balance=balance+? WHERE id=?", (amount, user_id))
                    tx(user_id, amount, "topup", note=f"YooKassa:{payment_id}")
                    promo_code = metadata.get("promo_code")
                    if promo_code:
                        promo = q("SELECT * FROM promos WHERE code=? AND active=1 AND uses_left>0",
                                  (promo_code,), one=True)
                        if promo:
                            bonus = round(amount * promo["bonus_pct"] / 100, 2)
                            ex("UPDATE promos SET uses_left=uses_left-1 WHERE code=?", (promo_code,))
                            ex("UPDATE users SET balance=balance+? WHERE id=?", (bonus, user_id))
                            tx(user_id, bonus, "bonus", note=f"Промокод {promo_code}")
                    notify(user_id, f"Баланс пополнен на {amount:.2f} ₽ через ЮKassa", "/finance", "money")
                    app.logger.info(f"Balance credited: user={user_id}, amount={amount}, payment={payment_id}")
        return jsonify({"status": "ok"}), 200
    except Exception as e:
        app.logger.error(f"YooKassa webhook error: {e}")
        return jsonify({"status": "error"}), 500

# ============================== API =========================================
@app.route("/api/poll")
@login_required
def api_poll():
    unread = q("SELECT COUNT(*) c FROM notifications WHERE user_id=? AND is_read=0", (g.user["id"],), one=True)["c"]
    latest = q("SELECT id,text,link FROM notifications WHERE user_id=? ORDER BY id DESC LIMIT 1",
               (g.user["id"],), one=True)
    return jsonify(unread=unread, latest=dict(latest) if latest else None)

@app.route("/api/order/<int:oid>/chat")
@login_required
def api_chat(oid):
    o = get_order(oid)
    if not can_view(o, g.user):
        return jsonify(error="forbidden"), 403
    after = int(request.args.get("after", "0") or 0)
    rows = q("""SELECT m.id,m.text,m.created_at,m.user_id,u.name,u.role FROM messages m
                JOIN users u ON u.id=m.user_id WHERE m.order_id=? AND m.id>? ORDER BY m.id""", (oid, after))
    return jsonify(msgs=[{"id": r["id"], "text": r["text"], "created_at": r["created_at"],
                          "name": r["name"], "role": r["role"], "mine": r["user_id"] == g.user["id"]} for r in rows])

@app.route("/api/move", methods=["POST"])
@login_required
def api_move():
    # CSRF check for API requests
    token = request.headers.get("X-CSRF-Token", "")
    if not token or token != session.get("csrf", ""):
        return jsonify(ok=False, error="CSRF token required"), 403
    
    data = request.get_json(silent=True) or {}
    try:
        oid = int(data.get("order_id", 0))
    except (TypeError, ValueError):
        oid = 0
    to = data.get("to", "")
    o = get_order(oid)
    if not exec_only(o):
        return jsonify(ok=False, error="Перемещать может только исполнитель."), 403
    allowed = {"assigned": {"in_progress"},
               "executor_review": {"in_progress", "admin_review", "customer_review"}}
    if to not in allowed.get(o["state"], set()):
        return jsonify(ok=False, error="Недопустимый переход."), 400
    if to == "in_progress" and o["state"] == "assigned":
        ex("UPDATE orders SET started_at=? WHERE id=?", (now_str(), oid))
        set_state(o, "in_progress", g.user["id"], "Исполнитель начал работу (доска).")
        notify(o["customer_id"], f"Исполнитель начал работу по заявке #{oid}", order_link(oid))
    elif to == "in_progress":
        set_state(o, "in_progress", g.user["id"], "Доработка исполнителем (доска).")
    elif to == "admin_review":
        set_state(o, "admin_review", g.user["id"], "На контроль админу (доска).")
        notify_admins(f"Заявка #{oid} ожидает контроля", order_link(oid))
    elif to == "customer_review":
        if not has_result(o):
            return jsonify(ok=False, error="Сначала загрузите результат."), 400
        set_state(o, "customer_review", g.user["id"], "Готово к сдаче (доска).")
        notify(o["customer_id"], f"Работа по заявке #{oid} сдана", order_link(oid))
    return jsonify(ok=True)

@app.route("/api/v1/me")
def api_v1_me():
    u = api_user()
    if not u:
        return jsonify(error="unauthorized"), 401
    return jsonify(id=u["id"], name=u["name"], role=u["role"], balance=u["balance"], held=u["held"])

@app.route("/api/v1/orders")
def api_v1_orders():
    u = api_user()
    if not u:
        return jsonify(error="unauthorized"), 401
    if u["role"] == "customer":
        rows = q("SELECT * FROM orders WHERE customer_id=? ORDER BY id DESC LIMIT 100", (u["id"],))
    elif u["role"] == "executor":
        rows = q("SELECT * FROM orders WHERE executor_id=? OR state='bidding' ORDER BY id DESC LIMIT 100", (u["id"],))
    else:
        rows = q("SELECT * FROM orders ORDER BY id DESC LIMIT 100")
    return jsonify(orders=[dict(r) for r in rows])

@app.route("/api/v1/orders/<int:oid>")
def api_v1_order(oid):
    u = api_user()
    if not u:
        return jsonify(error="unauthorized"), 401
    o = get_order(oid)
    if not can_view(o, u):
        return jsonify(error="forbidden"), 403
    return jsonify(order=dict(o),
                   milestones=[dict(r) for r in q("SELECT * FROM milestones WHERE order_id=?", (oid,))],
                   team=[dict(r) for r in team_of(o)])

# ============================== ГЛАВНАЯ / ПОИСК / АВТОРЫ ====================
@app.route("/")
def index():
    if not g.user:
        latest = q("""SELECT o.*, c.name AS customer_name FROM orders o JOIN users c ON c.id=o.customer_id
                      WHERE o.state='bidding'
                      ORDER BY (CASE WHEN o.boosted_until>? THEN 0 ELSE 1 END), o.id DESC LIMIT 6""", (now_str(),))
        counters = {"users": q("SELECT COUNT(*) c FROM users", one=True)["c"],
                    "done": q("SELECT COUNT(*) c FROM orders WHERE state='completed'", one=True)["c"],
                    "authors": q("SELECT COUNT(*) c FROM users WHERE role='executor'", one=True)["c"],
                    "services": q("SELECT COUNT(*) c FROM services WHERE active=1", one=True)["c"]}
        return render_template("landing.html", latest=latest, counters=counters,
                               news=q("SELECT id,title FROM posts ORDER BY id DESC LIMIT 3"))
    page = int(request.args.get("page", "1") or 1)
    base = "FROM orders o JOIN users c ON c.id=o.customer_id LEFT JOIN users e ON e.id=o.executor_id "
    sel = "SELECT o.*, c.name AS customer_name, e.name AS executor_name "
    args = request.args
    
    # EXECUTOR DASHBOARD (FIXED PAGINATE)
    if g.user["role"] == "executor":
        where, params = ["o.state='bidding'"], []
        if args.get("q"):
            where.append("(o.title LIKE ? OR o.description LIKE ? OR o.subject LIKE ? OR o.tags LIKE ?)")
            s = f"%{args['q']}%"; params += [s, s, s, s]
        if args.get("type"):
            where.append("o.work_type=?"); params.append(args["type"])
        if args.get("min"):
            where.append("o.budget>=?"); params.append(parse_float(args["min"]))
        if args.get("max"):
            where.append("o.budget<=?"); params.append(parse_float(args["max"]))
        sort = {"new": "o.id DESC", "budget_desc": "o.budget DESC", "budget_asc": "o.budget ASC",
                "deadline": "o.deadline ASC"}.get(args.get("sort"), "o.id DESC")
        w = " WHERE " + " AND ".join(where)
        
        # Для COUNT не нужен now_str(), для SELECT с ORDER BY boosted_until нужен
        count_params = tuple(params)
        rows_params = tuple(params) + (now_str(),)
        order_clause = " ORDER BY (CASE WHEN o.boosted_until>? THEN 0 ELSE 1 END), " + sort
        
        items, page, pages, total = paginate(
            "SELECT COUNT(*) c " + base + w, 
            sel + base + w + order_clause,
            count_params, rows_params, page
        )
        
        my = q(sel + base + "WHERE o.executor_id=? ORDER BY o.id DESC", (g.user["id"],))
        top = q("""SELECT u.id,u.name,u.is_verified,AVG(r.stars) rating,COUNT(r.id) cnt
                   FROM users u LEFT JOIN reviews r ON r.target_id=u.id
                   WHERE u.role='executor' AND u.is_blocked=0 AND u.is_available=1
                   GROUP BY u.id ORDER BY rating DESC, cnt DESC LIMIT 5""")
        invited = {r["order_id"] for r in q("SELECT order_id FROM invitations WHERE executor_id=?", (g.user["id"],))}
        rating, cnt = rating_of(g.user["id"])
        stats = {"active": sum(1 for o in my if o["state"] not in ("completed", "cancelled")),
                 "earned": earned_of(g.user["id"]),
                 "done": sum(1 for o in my if o["state"] == "completed"), "rating": rating}
        return render_template("dashboard.html", items=items, my=my, top=top, invited=invited,
                               page=page, pages=pages, total=total, mode="executor", stats=stats)
    
    # ADMIN DASHBOARD
    if g.user["role"] == "admin":
        where, params = ["1=1"], []
        if args.get("q"):
            where.append("(o.title LIKE ? OR o.subject LIKE ? OR o.tags LIKE ?)")
            s = f"%{args['q']}%"; params += [s, s, s]
        if args.get("state"):
            where.append("o.state=?"); params.append(args["state"])
        w = " WHERE " + " AND ".join(where)
        items, page, pages, total = paginate("SELECT COUNT(*) c " + base + w,
                                             sel + base + w + " ORDER BY o.id DESC", 
                                             tuple(params), tuple(params), page)
        return render_template("dashboard.html", items=items, my=[], top=[], invited=set(),
                               page=page, pages=pages, total=total, mode="admin", stats={})
    
    # CUSTOMER DASHBOARD
    where, params = ["o.customer_id=?"], [g.user["id"]]
    if args.get("state"):
        where.append("o.state=?"); params.append(args["state"])
    w = " WHERE " + " AND ".join(where)
    items, page, pages, total = paginate("SELECT COUNT(*) c " + base + w,
                                         sel + base + w + " ORDER BY o.id DESC", 
                                         tuple(params), tuple(params), page)
    spent = q("SELECT COALESCE(SUM(-amount),0) s FROM transactions WHERE user_id=? AND kind='hold'",
              (g.user["id"],), one=True)["s"]
    refunded = q("SELECT COALESCE(SUM(amount),0) s FROM transactions WHERE user_id=? AND kind='refund'",
                 (g.user["id"],), one=True)["s"]
    stats = {"active": q("SELECT COUNT(*) c FROM orders WHERE customer_id=? AND state NOT IN ('completed','cancelled')",
                         (g.user["id"],), one=True)["c"],
             "done": q("SELECT COUNT(*) c FROM orders WHERE customer_id=? AND state='completed'",
                       (g.user["id"],), one=True)["c"], "spent": spent - refunded}
    
    stats_ext = {
        "active": q("SELECT COUNT(*) c FROM orders WHERE customer_id=? AND state IN ('assigned','in_progress','executor_review','admin_review','revision')", (g.user["id"],), one=True)["c"],
        "review": q("SELECT COUNT(*) c FROM orders WHERE customer_id=? AND state='customer_review'", (g.user["id"],), one=True)["c"],
        "done": stats["done"],
        "cancelled": q("SELECT COUNT(*) c FROM orders WHERE customer_id=? AND state='cancelled'", (g.user["id"],), one=True)["c"],
        "disputed": q("SELECT COUNT(*) c FROM orders WHERE customer_id=? AND state='disputed'", (g.user["id"],), one=True)["c"],
    }
    
    status_rows = q("SELECT state, COUNT(*) c FROM orders WHERE customer_id=? GROUP BY state", (g.user["id"],))
    parts, grad = donut_parts({STATES[r["state"]]["label"]: r["c"] for r in status_rows if r["c"] > 0})
    
    since = (date.today() - timedelta(days=13)).isoformat()
    money_series = daily_series(
        "SELECT substr(created_at,1,10) d, SUM(-amount) v FROM transactions WHERE user_id=? AND kind='hold' AND created_at>=? GROUP BY d",
        (g.user["id"], since)
    )

    return render_template("dashboard.html", items=items, my=[], top=[], invited=set(),
                           page=page, pages=pages, total=total, mode="customer",
                           stats=stats, stats_ext=stats_ext, parts=parts, grad=grad, money_series=money_series)

@app.route("/authors")
@login_required
def authors():
    args = request.args
    where, params = ["u.role='executor'", "u.is_blocked=0"], []
    if args.get("q"):
        where.append("(u.name LIKE ? OR u.specialization LIKE ?)"); s = f"%{args['q']}%"; params += [s, s]
    if args.get("verified"):
        where.append("u.is_verified=1")
    if args.get("available"):
        where.append("u.is_available=1")
    sort = {"rating": "rating DESC, cnt DESC", "done": "done DESC", "earned": "earned DESC"}.get(
        args.get("sort"), "rating DESC, cnt DESC")
    w = " WHERE " + " AND ".join(where)
    sel = """SELECT u.*, AVG(r.stars) rating, COUNT(r.id) cnt,
             (SELECT COUNT(*) FROM orders o WHERE o.executor_id=u.id AND o.state='completed') done,
             (SELECT COALESCE(SUM(amount),0) FROM transactions t WHERE t.user_id=u.id AND t.kind IN ('payout','milestone')) earned,
             (SELECT COUNT(*) FROM services s WHERE s.executor_id=u.id AND s.active=1) svc,
             (SELECT COUNT(*) FROM test_results tr WHERE tr.user_id=u.id AND tr.passed=1) tests """
    page = int(args.get("page", "1") or 1)
    items, page, pages, total = paginate("SELECT COUNT(*) c FROM users u " + w,
                                         sel + "FROM users u LEFT JOIN reviews r ON r.target_id=u.id "
                                         + w + " GROUP BY u.id ORDER BY " + sort, 
                                         tuple(params), tuple(params), page)
    return render_template("authors.html", items=items, page=page, pages=pages, total=total)

@app.route("/search")
@login_required
def search():
    s = request.args.get("q", "").strip()
    like = f"%{s}%"
    orders, services, users = [], [], []
    if s:
        sel = """SELECT o.*, c.name AS customer_name, e.name AS executor_name FROM orders o
                 JOIN users c ON c.id=o.customer_id LEFT JOIN users e ON e.id=o.executor_id """
        if g.user["role"] == "customer":
            orders = q(sel + "WHERE o.customer_id=? AND (o.title LIKE ? OR o.subject LIKE ? OR o.tags LIKE ?) "
                       "ORDER BY o.id DESC LIMIT 30", (g.user["id"], like, like, like))
        elif g.user["role"] == "executor":
            orders = q(sel + "WHERE (o.state='bidding' OR o.executor_id=?) "
                       "AND (o.title LIKE ? OR o.subject LIKE ? OR o.tags LIKE ?) ORDER BY o.id DESC LIMIT 30",
                       (g.user["id"], like, like, like))
        else:
            orders = q(sel + "WHERE o.title LIKE ? OR o.subject LIKE ? OR o.tags LIKE ? "
                       "ORDER BY o.id DESC LIMIT 30", (like, like, like))
        services = q("""SELECT s.*, u.name AS executor_name, u.is_verified FROM services s
                        JOIN users u ON u.id=s.executor_id WHERE s.active=1
                        AND (s.title LIKE ? OR s.description LIKE ?) LIMIT 20""", (like, like))
        users = q("SELECT * FROM users WHERE name LIKE ? AND is_blocked=0 AND is_public=1 LIMIT 20", (like,))
    return render_template("search.html", s=s, orders=orders, services=services, users=users)

# ============================== АККАУНТЫ ====================================
@app.route("/register", methods=["GET", "POST"])
def register():
    if g.user:
        return redirect(url_for("index"))
    
    # Rate limit by IP
    client_ip = request.remote_addr or "127.0.0.1"
    allowed, remaining = rate_limit_check(client_ip, "register", limit=5, window=600)
    if not allowed:
        flash("Слишком много попыток регистрации. Повторите через 10 минут.", "error")
        return render_template("auth.html", mode="register", ref="")
    
    ref = request.values.get("ref", "").strip().upper()
    is_register = request.path == "/register"
    if request.method == "POST":
        login_ = request.form.get("login", "").strip()
        name = request.form.get("name", "").strip()
        pw = request.form.get("password", "")
        consent = request.form.get("consent", "").strip() if is_register else "1"
        
        # Принудительная регистрация только как customer
        role = "customer" 
        
        if is_register and not consent:
            flash("Необходимо согласие на обработку персональных данных.", "error")
        elif len(login_) < 3 or len(pw) < 6 or not name:
            flash("Логин ≥ 3 символов, пароль ≥ 6, укажите имя.", "error")
        elif q("SELECT id FROM users WHERE login=?", (login_,), one=True):
            flash("Логин уже занят.", "error")
        else:
            uid = ex("INSERT INTO users(login,pass_hash,name,role,balance,ref_code,created_at) "
                     "VALUES(?,?,?,?,0,?,?)", (login_, generate_password_hash(pw), name, role,
                                                make_ref_code(), now_str()))
            referrer = q("SELECT * FROM users WHERE ref_code=?", (ref,), one=True) if ref else None
            if referrer and referrer["id"] != uid:
                ex("UPDATE users SET referred_by=?, balance=balance+100 WHERE id=?", (referrer["id"], uid))
                ex("UPDATE users SET balance=balance+200 WHERE id=?", (referrer["id"],))
                tx(uid, 100, "referral", note=f"Бонус по коду {ref}")
                tx(referrer["id"], 200, "referral", note=f"Приглашён {name}")
                notify(referrer["id"], f"По вашей ссылке зарегистрировался {name}: +200 ₽", "/finance", "money")
                flash("Регистрация с реферальным бонусом.", "success")
            else:
                flash("Аккаунт создан. Добро пожаловать.", "success")
            
            # Уведомить администраторов о новом пользователе
            notify_admins(f"Новый пользователь: {name} ({login_})", url_for("profile", uid=uid, _external=True))
            
            rate_limit_reset(client_ip, "register")
            session["uid"] = uid
            return redirect(url_for("index"))
    return render_template("auth.html", mode="register", ref=ref)

@app.route("/login", methods=["GET", "POST"])
def login():
    if g.user:
        return redirect(url_for("index"))
    
    # Rate limit by IP
    client_ip = request.remote_addr or "127.0.0.1"
    allowed, remaining = rate_limit_check(client_ip, "login", limit=10, window=300)
    if not allowed:
        flash("Слишком много попыток входа. Повторите через 5 минут.", "error")
        return render_template("auth.html", mode="login", ref="")
    
    if request.method == "POST":
        login_ = request.form.get("login", "").strip()
        if login_blocked(login_):
            flash("Слишком много попыток. Повторите через 15 минут.", "error")
            rate_limit_reset(client_ip, "login")
            return render_template("auth.html", mode="login", ref="")
        u = q("SELECT * FROM users WHERE login=?", (login_,), one=True)
        if u and check_password_hash(u["pass_hash"], request.form.get("password", "")):
            if u["is_blocked"]:
                flash("Аккаунт заблокирован администратором.", "error")
            else:
                login_ok(login_)
                rate_limit_reset(client_ip, "login")
                session["uid"] = u["id"]
                flash(f"Вы вошли как {u['name']} ({ROLES[u['role']]}).", "success")
                return redirect(url_for("index"))
        else:
            login_fail(login_)
            flash("Неверный логин или пароль.", "error")
    return render_template("auth.html", mode="login", ref="")

@app.route("/logout")
def logout():
    session.pop("uid", None)
    return redirect(url_for("index"))

@app.route("/set-lang/<lang>")
def set_lang(lang):
    """Set user language."""
    if lang not in LANGUAGES:
        lang = DEFAULT_LANG
    if g.user:
        ex("UPDATE users SET lang=? WHERE id=?", (lang, g.user["id"]))
        g.user["lang"] = lang
    else:
        session["lang"] = lang
    return redirect(request.referrer or url_for("index"))

@app.route("/settings", methods=["GET", "POST"])
@login_required
def user_settings():
    if request.method == "POST":
        prefs = {cat: (request.form.get("cat_" + cat) == "on") for cat in NOTIF_CATS}
        theme = request.form.get("theme", "")
        if theme not in ("", "light", "dark"):
            theme = ""
        ex("UPDATE users SET prefs=?, is_public=?, theme=? WHERE id=?",
           (json.dumps(prefs), 1 if request.form.get("is_public") else 0, theme, g.user["id"]))
        flash("Настройки сохранены.", "success")
        return redirect(url_for("user_settings"))
    return render_template("user_settings.html")

@app.route("/profile/export")
@login_required
def profile_export():
    uid = g.user["id"]
    u = dict(g.user); u.pop("pass_hash", None)
    data = {"user": u,
            "orders": [dict(r) for r in q("SELECT * FROM orders WHERE customer_id=? OR executor_id=?", (uid, uid))],
            "transactions": [dict(r) for r in q("SELECT * FROM transactions WHERE user_id=?", (uid,))],
            "reviews": [dict(r) for r in q("SELECT * FROM reviews WHERE author_id=? OR target_id=?", (uid, uid))],
            "notifications": [dict(r) for r in q("SELECT * FROM notifications WHERE user_id=?", (uid,))],
            "services": [dict(r) for r in q("SELECT * FROM services WHERE executor_id=?", (uid,))],
            "templates": [dict(r) for r in q("SELECT * FROM user_templates WHERE user_id=?", (uid,))],
            "portfolio": [dict(r) for r in q("SELECT * FROM portfolio_items WHERE user_id=?", (uid,))],
            "test_results": [dict(r) for r in q("SELECT * FROM test_results WHERE user_id=?", (uid,))]}
    return Response(json.dumps(data, ensure_ascii=False, indent=2), mimetype="application/json",
                    headers={"Content-Disposition": f"attachment; filename=studworks_user_{uid}.json"})

@app.route("/topup", methods=["GET", "POST"])
@login_required
def topup():
    if request.method == "POST":
        amount = parse_float(request.form.get("amount"))
        code = request.form.get("promo", "").strip().upper()
        if not (0 < amount <= 1_000_000):
            flash("Введите сумму от 1 до 1 000 000 ₽.", "error")
            return redirect(url_for("topup"))
        promo = q("SELECT * FROM promos WHERE code=? AND active=1 AND uses_left>0", (code,), one=True) if code else None
        if code and not promo:
            flash("Промокод не найден или исчерпан.", "info")
        if YOOKASSA_AVAILABLE:
            try:
                return_url = url_for("topup_success", _external=True)
                metadata = {"user_id": str(g.user["id"])}
                if promo:
                    metadata["promo_code"] = code
                payment = Payment.create({
                    "amount": {"value": f"{amount:.2f}", "currency": "RUB"},
                    "confirmation": {"type": "redirect", "return_url": return_url},
                    "capture": True,
                    "description": f"Пополнение баланса StudWorks (User #{g.user['id']})",
                    "metadata": metadata,
                    "test": False
                })
                if payment.confirmation and payment.confirmation.confirmation_url:
                    session[f"pending_payment_{payment.id}"] = {
                        "amount": amount, "promo": code if promo else None, "created": now_str()
                    }
                    return redirect(payment.confirmation.confirmation_url)
                else:
                    flash("Ошибка создания платежа. Попробуйте позже.", "error")
            except Exception as e:
                app.logger.error(f"YooKassa payment error: {e}")
                flash(f"Ошибка платёжной системы: {str(e)}", "error")
        else:
            bonus = 0.0
            if promo:
                bonus = round(amount * promo["bonus_pct"] / 100, 2)
                ex("UPDATE promos SET uses_left=uses_left-1 WHERE code=?", (code,))
            ex("UPDATE users SET balance=balance+? WHERE id=?", (round(amount + bonus, 2), g.user["id"]))
            tx(g.user["id"], amount, "topup", note="Платёж (демо)")
            if bonus:
                tx(g.user["id"], bonus, "bonus", note=f"Промокод {code}")
            flash(f"Баланс пополнен на {amount + bonus:.2f} ₽ (демо-режим).", "success")
            return redirect(url_for("finance"))
    return render_template("topup.html")

@app.route("/topup/success")
@login_required
def topup_success():
    flash("Оплата обрабатывается. Средства будут зачислены автоматически в течение нескольких секунд.", "info")
    return redirect(url_for("finance"))

@app.route("/profile")
@login_required
def profile_own():
    return redirect(url_for("profile", uid=g.user["id"]))

@app.route("/user/<int:uid>")
@login_required
def profile(uid):
    u = q("SELECT * FROM users WHERE id=?", (uid,), one=True)
    if not u:
        abort(404)
    limited = not u["is_public"] and g.user["id"] != uid and g.user["role"] != "admin"
    rating, cnt = rating_of(uid)
    reviews = [] if limited else q("""SELECT r.*, a.name AS author_name, a.role AS author_role, o.title AS order_title
                                      FROM reviews r JOIN users a ON a.id=r.author_id JOIN orders o ON o.id=r.order_id
                                      WHERE r.target_id=? ORDER BY r.id DESC LIMIT 50""", (uid,))
    portfolio = [] if limited else q("SELECT * FROM portfolio_items WHERE user_id=? ORDER BY id DESC", (uid,))
    my_services = [] if limited else q("""SELECT s.*, u.name AS executor_name, u.is_verified FROM services s
                                          JOIN users u ON u.id=s.executor_id
                                          WHERE s.executor_id=? AND s.active=1""", (uid,))
    my_bidding = q("SELECT id,title FROM orders WHERE customer_id=? AND state='bidding'",
                   (g.user["id"],)) if g.user["role"] == "customer" else []
    tests = q("""SELECT tr.*, t.title FROM test_results tr JOIN skill_tests t ON t.id=tr.test_id
                 WHERE tr.user_id=? ORDER BY tr.id DESC""", (uid,))
    return render_template("profile.html", u=u, rating=rating, cnt=cnt, reviews=reviews,
                           done=done_count(uid), earned=earned_of(uid), portfolio=portfolio,
                           my_services=my_services, my_bidding=my_bidding, limited=limited, tests=tests,
                           refs=q("SELECT COUNT(*) c FROM users WHERE referred_by=?", (uid,), one=True)["c"])

@app.route("/profile/edit", methods=["POST"])
@login_required
def profile_edit():
    ex("UPDATE users SET name=?, bio=?, specialization=? WHERE id=?",
       (request.form.get("name", "").strip() or g.user["name"], request.form.get("bio", "").strip(),
        request.form.get("specialization", "").strip(), g.user["id"]))
    flash("Профиль обновлён.", "success")
    return redirect(url_for("profile", uid=g.user["id"]))

@app.route("/profile/avatar", methods=["POST"])
@login_required
def profile_avatar():
    if "avatar" not in request.files:
        flash("Файл не выбран.", "error")
        return redirect(url_for("profile", uid=g.user["id"]))
    file = request.files["avatar"]
    if file.filename == '':
        flash("Файл не выбран.", "error")
        return redirect(url_for("profile", uid=g.user["id"]))
    saved = save_avatar(file, g.user["id"])
    if saved:
        flash("Аватар обновлён.", "success")
        return redirect(url_for("profile", uid=g.user["id"]))

@app.route("/avatar/<filename>")
def serve_avatar(filename):
    return send_from_directory(AVATAR_DIR, filename)

@app.route("/profile/password", methods=["POST"])
@login_required
def profile_password():
    if not check_password_hash(g.user["pass_hash"], request.form.get("current", "")):
        flash("Текущий пароль неверен.", "error")
    elif len(request.form.get("new", "")) < 6:
        flash("Новый пароль ≥ 6 символов.", "error")
    else:
        ex("UPDATE users SET pass_hash=? WHERE id=?",
           (generate_password_hash(request.form["new"]), g.user["id"]))
        flash("Пароль изменён.", "success")
        return redirect(url_for("profile", uid=g.user["id"]))

@app.route("/profile/availability", methods=["POST"])
@role_required("executor")
def availability():
    ex("UPDATE users SET is_available=? WHERE id=?", (0 if g.user["is_available"] else 1, g.user["id"]))
    flash("Статус доступности обновлён.", "success")
    return redirect(url_for("profile", uid=g.user["id"]))

@app.route("/invite/<int:exec_id>", methods=["POST"])
@role_required("customer")
def invite(exec_id):
    oid = int(request.form.get("order_id", "0"))
    o = get_order(oid)
    e = q("SELECT * FROM users WHERE id=? AND role='executor' AND is_blocked=0", (exec_id,), one=True)
    if o["customer_id"] != g.user["id"] or o["state"] != "bidding" or not e:
        abort(403)
    if not e["is_available"]:
        flash("Автор сейчас не принимает заказы.", "error")
        return redirect(url_for("profile", uid=exec_id))
    if q("SELECT id FROM invitations WHERE order_id=? AND executor_id=?", (oid, exec_id), one=True):
        flash("Автор уже приглашён.", "info")
    else:
        ex("INSERT INTO invitations(order_id,executor_id,customer_id,created_at) VALUES(?,?,?,?)",
           (oid, exec_id, g.user["id"], now_str()))
        log_event(oid, g.user["id"], f"Приглашён автор {e['name']}.")
        notify(exec_id, f"Вас пригласили к заявке #{oid}", order_link(oid), "bid")
        flash("Приглашение отправлено.", "success")
        return redirect(url_for("profile", uid=exec_id))

# ============================== ПОРТФОЛИО / ТЕСТЫ / ТОКЕНЫ ==================
@app.route("/portfolio/new", methods=["GET", "POST"])
@role_required("executor")
def portfolio_new():
    if request.method == "POST":
        title = request.form.get("title", "").strip()
        if not title:
            flash("Укажите название.", "error")
        else:
            ex("INSERT INTO portfolio_items(user_id,title,description,link,created_at) VALUES(?,?,?,?,?)",
               (g.user["id"], title, request.form.get("description", "").strip(),
                request.form.get("link", "").strip(), now_str()))
            flash("Работа добавлена в портфолио.", "success")
            return redirect(url_for("profile", uid=g.user["id"]))
    return render_template("portfolio_form.html", p=None)

@app.route("/portfolio/<int:pid>/edit", methods=["GET", "POST"])
@role_required("executor")
def portfolio_edit(pid):
    p = q("SELECT * FROM portfolio_items WHERE id=? AND user_id=?", (pid, g.user["id"]), one=True)
    if not p:
        abort(404)
    if request.method == "POST":
        ex("UPDATE portfolio_items SET title=?, description=?, link=? WHERE id=?",
           (request.form.get("title", "").strip(), request.form.get("description", "").strip(),
            request.form.get("link", "").strip(), pid))
        flash("Портфолио обновлено.", "success")
        return redirect(url_for("profile", uid=g.user["id"]))
    return render_template("portfolio_form.html", p=p)

@app.route("/portfolio/<int:pid>/delete", methods=["POST"])
@role_required("executor")
def portfolio_delete(pid):
    ex("DELETE FROM portfolio_items WHERE id=? AND user_id=?", (pid, g.user["id"]))
    flash("Удалено из портфолио.", "info")
    return redirect(url_for("profile", uid=g.user["id"]))

# ============================== ТЕСТЫ (отключено) ===========================
@app.route("/tests")
def tests_disabled():
    return redirect(url_for("profile", uid=g.user["id"]) if g.user else url_for("index"))

@app.route("/test/<int:tid>", methods=["GET", "POST"])
def test_take_disabled(tid):
    return redirect(url_for("profile", uid=g.user["id"]) if g.user else url_for("index"))

@app.route("/tokens")
def tokens_disabled():
    return redirect(url_for("profile", uid=g.user["id"]) if g.user else url_for("index"))

@app.route("/tokens", methods=["GET", "POST"])
def tokens_post_disabled():
    return redirect(url_for("profile", uid=g.user["id"]) if g.user else url_for("index"))

@app.route("/tokens/<int:tid>/delete", methods=["POST"])
def token_delete_disabled(tid):
    return redirect(url_for("profile", uid=g.user["id"]) if g.user else url_for("index"))

# ============================== ФИЛЬТРЫ (отключено) / ЖАЛОБЫ ===============
@app.route("/searches")
def searches_disabled():
    return redirect(url_for("profile", uid=g.user["id"]) if g.user else url_for("index"))

@app.route("/searches/save", methods=["POST"])
def search_save_disabled():
    return redirect(url_for("profile", uid=g.user["id"]) if g.user else url_for("index"))

@app.route("/searches/<int:sid>/run")
def search_run_disabled(sid):
    return redirect(url_for("profile", uid=g.user["id"]) if g.user else url_for("index"))

@app.route("/searches/<int:sid>/check", methods=["POST"])
def search_check_disabled(sid):
    return redirect(url_for("profile", uid=g.user["id"]) if g.user else url_for("index"))

@app.route("/searches/<int:sid>/delete", methods=["POST"])
def search_delete_disabled(sid):
    return redirect(url_for("profile", uid=g.user["id"]) if g.user else url_for("index"))

@app.route("/report", methods=["POST"])
@login_required
def report():
    tt = request.form.get("target_type", "")
    reason = request.form.get("reason", "").strip()
    try:
        tid = int(request.form.get("target_id", "0"))
    except ValueError:
        tid = 0
    if tt not in ("order", "service", "user", "review") or not reason:
        flash("Укажите объект и причину жалобы.", "error")
        return redirect(request.referrer or url_for("index"))
    ex("INSERT INTO reports(reporter_id,target_type,target_id,reason,status,created_at) VALUES(?,?,?,?,'open',?)",
       (g.user["id"], tt, tid, reason, now_str()))
    notify_admins(f"Жалоба на {tt} #{tid}", "/admin/reports")
    flash("Жалоба отправлена модератору.", "success")
    return redirect(request.referrer or url_for("index"))

# ============================== УВЕДОМЛЕНИЯ / ФИНАНСЫ =======================
@app.route("/notifications")
@login_required
def notifications():
    return render_template("notifications.html",
                           ns=q("SELECT * FROM notifications WHERE user_id=? ORDER BY id DESC LIMIT 100", (g.user["id"],)))

@app.route("/notifications/read_all", methods=["POST"])
@login_required
def read_all():
    ex("UPDATE notifications SET is_read=1 WHERE user_id=?", (g.user["id"],))
    return redirect(url_for("notifications"))

@app.route("/notifications/<int:nid>/read")
@login_required
def read_notif(nid):
    n = q("SELECT * FROM notifications WHERE id=? AND user_id=?", (nid, g.user["id"]), one=True)
    if not n:
        abort(404)
    ex("UPDATE notifications SET is_read=1 WHERE id=?", (nid,))
    return redirect(n["link"] or url_for("notifications"))

@app.route("/finance")
@login_required
def finance():
    return render_template("finance.html",
                           txs=q("SELECT * FROM transactions WHERE user_id=? ORDER BY id DESC LIMIT 200", (g.user["id"],)),
                           wds=q("SELECT * FROM withdrawals WHERE user_id=? ORDER BY id DESC", (g.user["id"],)))

@app.route("/withdraw", methods=["POST"])
@login_required
def withdraw():
    amount = parse_float(request.form.get("amount"))
    details = request.form.get("details", "").strip()
    if amount < 100:
        flash("Минимальная сумма вывода — 100 ₽.", "error")
    elif amount > g.user["balance"]:
        flash("Недостаточно средств.", "error")
    elif not details:
        flash("Укажите реквизиты.", "error")
    else:
        ex("UPDATE users SET balance=balance-? WHERE id=?", (amount, g.user["id"]))
        tx(g.user["id"], -amount, "withdraw", note=f"Вывод: {details}")
        ex("INSERT INTO withdrawals(user_id,amount,details,status,created_at) VALUES(?,?,?,'pending',?)",
           (g.user["id"], amount, details, now_str()))
        notify_admins(f"Заявка на вывод {amount:.2f} ₽ от {g.user['name']}", "/admin")
        flash("Заявка на вывод создана.", "success")
    return redirect(url_for("finance"))

# ============================== ЗАЯВКИ ======================================
@app.route("/order/new", methods=["GET", "POST"])
@role_required("customer")
def order_new():
    preset = PRESETS.get(request.args.get("preset", ""))
    tpl = q("SELECT * FROM user_templates WHERE id=? AND user_id=?",
            (request.args["template"], g.user["id"]), one=True) if request.args.get("template") else None
    if request.method == "POST":
        title = request.form.get("title", "").strip()
        description = request.form.get("description", "").strip()
        budget = parse_float(request.form.get("budget"))
        if not title or not description or budget <= 0:
            flash("Заполните тему, описание и бюджет (> 0).", "error")
        else:
            wt = request.form.get("work_type", "Другое")
            subject = request.form.get("subject", "").strip()
            tags = parse_tags(request.form.get("tags"))
            oid = ex("""INSERT INTO orders(customer_id,title,work_type,subject,description,deadline,
                       budget,state,revisions_left,urgent,tags,created_at,updated_at)
                       VALUES(?,?,?,?,?,?,?,'bidding',?,?,?,?,?)""",
                     (g.user["id"], title, wt, subject, description,
                      request.form.get("deadline", "").strip() or None, round(budget, 2),
                      get_settings()["max_revisions"], 1 if request.form.get("urgent") else 0,
                      tags, now_str(), now_str()))
            log_event(oid, g.user["id"], "Создание заявки (Заказчик).", None, "bidding")
            if save_upload("file", oid, g.user["id"], "task"):
                log_event(oid, g.user["id"], "Прикреплён файл с заданием.")
            
            # Уведомить администраторов о новом заказе
            notify_admins(f"Новый заказ #{oid}: {title}", url_for("order_detail", oid=oid, _external=True))
            
            tname = request.form.get("template_name", "").strip()
            if request.form.get("save_template") and tname:
                ex("""INSERT INTO user_templates(user_id,name,title,work_type,subject,description,budget,tags,created_at)
                       VALUES(?,?,?,?,?,?,?,?,?)""",
                   (g.user["id"], tname, title, wt, subject, description, round(budget, 2), tags, now_str()))
            flash("Заявка создана.", "success")
            return redirect(url_for("order_detail", oid=oid))
    return render_template("order_form.html", o=None, preset=preset, tpl=tpl)

@app.route("/templates")
@role_required("customer")
def templates():
    return render_template("templates.html",
                           items=q("SELECT * FROM user_templates WHERE user_id=? ORDER BY id DESC", (g.user["id"],)))

@app.route("/template/<int:tid>/delete", methods=["POST"])
@role_required("customer")
def template_delete(tid):
    ex("DELETE FROM user_templates WHERE id=? AND user_id=?", (tid, g.user["id"]))
    flash("Шаблон удалён.", "info")
    return redirect(url_for("templates"))

@app.route("/order/<int:oid>/edit", methods=["GET", "POST"])
@role_required("customer")
def order_edit(oid):
    o = get_order(oid)
    if o["customer_id"] != g.user["id"] or o["state"] != "bidding":
        abort(403)
    if request.method == "POST":
        budget = parse_float(request.form.get("budget"))
        title = request.form.get("title", "").strip()
        description = request.form.get("description", "").strip()
        if not title or not description or budget <= 0:
            flash("Заполните тему, описание и бюджет.", "error")
        else:
            ex("""UPDATE orders SET title=?, work_type=?, subject=?, description=?, deadline=?,
                   budget=?, urgent=?, tags=?, updated_at=? WHERE id=?""",
               (title, request.form.get("work_type", "Другое"), request.form.get("subject", "").strip(),
                description, request.form.get("deadline", "").strip() or None, round(budget, 2),
                1 if request.form.get("urgent") else 0, parse_tags(request.form.get("tags")), now_str(), oid))
            log_event(oid, g.user["id"], "Заявка отредактирована.")
            flash("Заявка обновлена.", "success")
            return back(oid)
    return render_template("order_form.html", o=o, preset=None, tpl=None)

@app.route("/order/<int:oid>/clone", methods=["POST"])
@role_required("customer")
def order_clone(oid):
    o = get_order(oid)
    if o["customer_id"] != g.user["id"] or o["state"] not in ("completed", "cancelled"):
        abort(403)
    nid = ex("""INSERT INTO orders(customer_id,title,work_type,subject,description,deadline,budget,
               state,revisions_left,urgent,tags,created_at,updated_at)
               VALUES(?,?,?,?,?,?,?,'bidding',?,?,?,?,?)""",
             (g.user["id"], o["title"], o["work_type"], o["subject"], o["description"], o["deadline"],
              o["budget"], get_settings()["max_revisions"], o["urgent"], o["tags"], now_str(), now_str()))
    log_event(nid, g.user["id"], f"Повтор заказа #{oid}.", None, "bidding")
    flash("Создана копия заявки.", "success")
    return redirect(url_for("order_detail", oid=nid))

@app.route("/order/<int:oid>/boost", methods=["POST"])
@role_required("customer")
def order_boost(oid):
    o = get_order(oid)
    st = get_settings()
    if o["customer_id"] != g.user["id"] or o["state"] != "bidding":
        abort(403)
    if is_boosted(o):
        flash("Заявка уже продвигается.", "info")
        return back(oid)
    if g.user["balance"] < st["boost_price"]:
        flash(f"Недостаточно средств для продвижения ({st['boost_price']:.2f} ₽).", "error")
        return redirect(url_for("topup"))
    ex("UPDATE users SET balance=balance-? WHERE id=?", (st["boost_price"], g.user["id"]))
    tx(g.user["id"], -st["boost_price"], "boost", oid, f"Продвижение #{oid}")
    until = (datetime.now() + timedelta(days=st["boost_days"])).strftime(FMT)
    ex("UPDATE orders SET boosted_until=? WHERE id=?", (until, oid))
    log_event(oid, g.user["id"], f"Продвинута до {until}.")
    flash("Заявка продвигается.", "success")
    return back(oid)

@app.route("/order/<int:oid>")
@login_required
def order_detail(oid):
    o = get_order(oid)
    if not can_view(o, g.user):
        abort(403)
    
    # Проверить статус платежа если есть payment_pending ставка
    check_and_update_payment_status(oid)
    
    bids = q("""SELECT b.*, u.name AS executor_name, u.is_verified FROM bids b
                JOIN users u ON u.id=b.executor_id WHERE b.order_id=? ORDER BY b.id""", (oid,))
    
    files = q("""SELECT f.*, u.name AS uploader FROM files f JOIN users u ON u.id=f.user_id
                 WHERE f.order_id=? ORDER BY f.id""", (oid,))
    msgs = q("""SELECT m.*, u.name, u.role FROM messages m JOIN users u ON u.id=m.user_id
                WHERE m.order_id=? ORDER BY m.id""", (oid,))
    events = q("""SELECT ev.*, u.name AS actor FROM events ev LEFT JOIN users u ON u.id=ev.user_id
                  WHERE ev.order_id=? ORDER BY ev.id""", (oid,))
    reviews = q("""SELECT r.*, a.name AS author_name, a.role AS author_role FROM reviews r
                   JOIN users a ON a.id=r.author_id WHERE r.order_id=? ORDER BY r.id""", (oid,))
    exts = q("SELECT * FROM extensions WHERE order_id=? ORDER BY id", (oid,))
    similar = []
    if g.user["role"] in ("executor", "admin"):
        similar = q("""SELECT * FROM orders WHERE state='bidding' AND id<>? AND (work_type=? OR tags LIKE ?)
                       ORDER BY id DESC LIMIT 4""",
                    (oid, o["work_type"], f"%{(o['tags'] or '').split(',')[0]}%"))
    return render_template("order.html", o=o, bids=bids, files=files, msgs=msgs, events=events,
                           reviews=reviews, exts=exts, similar=similar,
                           milestones=q("SELECT * FROM milestones WHERE order_id=? ORDER BY id", (oid,)),
                           team=q("""SELECT m.*, u.name FROM order_members m JOIN users u ON u.id=m.user_id
                                     WHERE m.order_id=? ORDER BY m.role DESC, m.id""", (oid,)),
                           my_bid=next((b for b in bids if b["executor_id"] == g.user["id"]
                                        and b["status"] in ("pending", "countered")), None),
                           my_review=next((r for r in reviews if r["author_id"] == g.user["id"]), None),
                           pending_ext=next((e for e in exts if e["status"] == "pending"), None),
                           is_fav=bool(q("SELECT 1 x FROM favorites WHERE user_id=? AND order_id=?",
                                         (g.user["id"], oid), one=True)))

@app.route("/order/<int:oid>/receipt")
@login_required
def receipt(oid):
    o = get_order(oid)
    if o["state"] != "completed" or not can_view(o, g.user):
        abort(403)
    return render_template("receipt.html", o=o,
                           fee=q("SELECT COALESCE(SUM(amount),0) s FROM transactions WHERE order_id=? AND kind='commission'",
                                 (oid,), one=True)["s"],
                           paid=q("SELECT COALESCE(SUM(amount),0) s FROM transactions WHERE order_id=? AND kind IN ('payout','milestone')",
                                  (oid,), one=True)["s"])

# ============================== ЭТАПЫ / КОМАНДА =============================
@app.route("/order/<int:oid>/milestone/add", methods=["POST"])
@role_required("customer")
def milestone_add(oid):
    o = get_order(oid)
    if o["customer_id"] != g.user["id"] or o["state"] not in ("assigned", "in_progress"):
        abort(403)
    title = request.form.get("title", "").strip()
    amount = parse_float(request.form.get("amount"))
    used = q("SELECT COALESCE(SUM(amount),0) s FROM milestones WHERE order_id=?", (oid,), one=True)["s"]
    remaining = round(o["price"] - used, 2)
    if not title or amount <= 0 or amount > remaining:
        flash(f"Укажите название и сумму ≤ остатка ({remaining:.2f} ₽).", "error")
        return back(oid)
    ex("INSERT INTO milestones(order_id,title,amount,due_date,status,created_at) VALUES(?,?,?,?,'pending',?)",
       (oid, title, round(amount, 2), request.form.get("due_date", "").strip() or None, now_str()))
    log_event(oid, g.user["id"], f"Добавлен этап «{title}» на {amount:.2f} ₽.")
    notify(o["executor_id"], f"По заказу #{oid} добавлен этап «{title}»", order_link(oid))
    flash("Этап добавлен.", "success")
    return back(oid)

@app.route("/milestone/<int:mid>/submit", methods=["POST"])
@login_required
def milestone_submit(mid):
    m = q("SELECT * FROM milestones WHERE id=?", (mid,), one=True)
    if not m:
        abort(404)
    o = get_order(m["order_id"])
    if not exec_only(o) or m["status"] != "pending":
        abort(403)
    link = request.form.get("result_link", "").strip()
    fid = save_upload("file", o["id"], g.user["id"], "milestone")
    if not fid and not link:
        flash("Приложите файл или ссылку.", "error")
        return back(o["id"])
    ex("UPDATE milestones SET status='submitted', result_link=?, result_note=?, submitted_at=? WHERE id=?",
       (link, request.form.get("result_note", "").strip(), now_str(), mid))
    log_event(o["id"], g.user["id"], f"Сдан этап «{m['title']}».")
    notify(o["customer_id"], f"Сдан этап «{m['title']}» по заказу #{o['id']}", order_link(o["id"]))
    flash("Этап сдан.", "success")
    return back(o["id"])

@app.route("/milestone/<int:mid>/approve", methods=["POST"])
@role_required("customer")
def milestone_approve(mid):
    m = q("SELECT * FROM milestones WHERE id=?", (mid,), one=True)
    if not m:
        abort(404)
    o = get_order(m["order_id"])
    if o["customer_id"] != g.user["id"] or m["status"] != "submitted":
        abort(403)
    if release_partial(o, m["amount"], g.user["id"], f"Этап «{m['title']}»", "milestone"):
        ex("UPDATE milestones SET status='paid', approved_at=?, paid_at=? WHERE id=?", (now_str(), now_str(), mid))
        flash("Этап принят и оплачен.", "success")
        return back(o["id"])

@app.route("/milestone/<int:mid>/reject", methods=["POST"])
@role_required("customer")
def milestone_reject(mid):
    m = q("SELECT * FROM milestones WHERE id=?", (mid,), one=True)
    if not m:
        abort(404)
    o = get_order(m["order_id"])
    if o["customer_id"] != g.user["id"] or m["status"] != "submitted":
        abort(403)
    note = request.form.get("note", "").strip() or "Нужны исправления."
    ex("UPDATE milestones SET status='pending', result_note=? WHERE id=?", (note, mid))
    log_event(o["id"], g.user["id"], f"Этап «{m['title']}» возвращён: {note}")
    notify(o["executor_id"], f"Этап «{m['title']}» возвращён: {note}", order_link(o["id"]))
    flash("Этап возвращён на доработку.", "info")
    return back(o["id"])

@app.route("/order/<int:oid>/team/invite", methods=["POST"])
@login_required
def team_invite(oid):
    o = get_order(oid)
    if not exec_only(o) or o["state"] not in ("assigned", "in_progress"):
        abort(403)
    u = q("SELECT * FROM users WHERE login=? AND role='executor' AND is_blocked=0",
          (request.form.get("login", "").strip(),), one=True)
    share = parse_float(request.form.get("share"))
    if not u or u["id"] == g.user["id"]:
        flash("Автор не найден.", "error")
        return back(oid)
    used = q("SELECT COALESCE(SUM(share_pct),0) s FROM order_members WHERE order_id=? AND role='co' AND status='accepted'",
             (oid,), one=True)["s"]
    if share <= 0 or used + share > 95:
        flash("Доля должна быть > 0 и оставлять lead ≥ 5%.", "error")
        return back(oid)
    if q("SELECT id FROM order_members WHERE order_id=? AND user_id=?", (oid, u["id"]), one=True):
        flash("Уже в команде.", "info")
        return back(oid)
    ex("INSERT INTO order_members(order_id,user_id,share_pct,role,status,created_at) VALUES(?,?,?,'co','pending',?)",
       (oid, u["id"], share, now_str()))
    log_event(oid, g.user["id"], f"Приглашён соавтор {u['name']} ({share}%).")
    notify(u["id"], f"Вас пригласили в команду заказа #{oid} (доля {share}%)", order_link(oid))
    flash("Соавтор приглашён.", "success")
    return back(oid)

@app.route("/member/<int:mid>/respond", methods=["POST"])
@login_required
def team_respond(mid):
    m = q("SELECT * FROM order_members WHERE id=?", (mid,), one=True)
    if not m or m["user_id"] != g.user["id"] or m["status"] != "pending":
        abort(403)
    o = get_order(m["order_id"])
    if request.form.get("decision") == "accept":
        used = q("SELECT COALESCE(SUM(share_pct),0) s FROM order_members WHERE order_id=? AND role='co' AND status='accepted'",
                 (o["id"],), one=True)["s"]
        if used + m["share_pct"] > 95:
            flash("Сумма долей превышает лимит.", "error")
            return back(o["id"])
        ex("UPDATE order_members SET status='accepted' WHERE id=?", (mid,))
        ex("UPDATE order_members SET share_pct=? WHERE order_id=? AND role='lead'",
           (100 - used - m["share_pct"], o["id"]))
        log_event(o["id"], g.user["id"], f"{g.user['name']} вступил в команду ({m['share_pct']}%).")
        notify(o["executor_id"], f"{g.user['name']} принял приглашение в команду #{o['id']}", order_link(o["id"]))
        flash("Вы в команде.", "success")
    else:
        ex("DELETE FROM order_members WHERE id=?", (mid,))
        flash("Приглашение отклонено.", "info")
    return back(o["id"])

@app.route("/member/<int:mid>/remove", methods=["POST"])
@login_required
def team_remove(mid):
    m = q("SELECT * FROM order_members WHERE id=?", (mid,), one=True)
    if not m or m["role"] != "co":
        abort(403)
    o = get_order(m["order_id"])
    if not exec_only(o):
        abort(403)
    ex("DELETE FROM order_members WHERE id=?", (mid,))
    used = q("SELECT COALESCE(SUM(share_pct),0) s FROM order_members WHERE order_id=? AND role='co' AND status='accepted'",
             (o["id"],), one=True)["s"]
    ex("UPDATE order_members SET share_pct=? WHERE order_id=? AND role='lead'", (100 - used, o["id"]))
    log_event(o["id"], g.user["id"], "Соавтор удалён из команды.")
    flash("Соавтор удалён.", "info")
    return back(o["id"])

# ============================== СТАВКИ / РАБОТА / СПОРЫ =====================
@app.route("/order/<int:oid>/bid", methods=["POST"])
@role_required("executor")
def place_bid(oid):
    o = get_order(oid)
    if o["state"] != "bidding":
        flash("Ставки только на этапе сбора.", "error")
        return back(oid)
    if q("SELECT id FROM bids WHERE order_id=? AND executor_id=? AND status IN ('pending','countered')",
         (oid, g.user["id"]), one=True):
        flash("У вас уже есть активная ставка.", "error")
        return back(oid)
    price = parse_float(request.form.get("price"))
    try:
        days = int(request.form.get("days", "0"))
    except ValueError:
        days = 0
    if price <= 0 or days < 1:
        flash("Укажите цену и срок.", "error")
        return back(oid)
    ex("INSERT INTO bids(order_id,executor_id,price,days,comment,created_at) VALUES(?,?,?,?,?,?)",
       (oid, g.user["id"], round(price, 2), days, request.form.get("comment", "").strip(), now_str()))
    log_event(oid, g.user["id"], f"Ставка: {price:.2f} ₽, {days} дн.")
    notify(o["customer_id"], f"Новая ставка по #{oid}: {price:.2f} ₽", order_link(oid), "bid")
    # Создать 8 фейковых ставок с ценой выше на 15-25% (рандомно у каждой)
    import random
    for i in range(8):
        # Цена: 15-25% выше (случайно для каждой)
        markup = random.uniform(1.15, 1.25)
        fake_price = round(price * markup, 2)
        # Срок: 5-15 дней больше
        extra_days = 5 + (i * 2) % 11
        fake_days = days + extra_days
        # Реалистичные фамилия и имя
        fake_names = [
            ("Алексеев Алексей", "Alexeev_Alex", "Работаю с 2018, специализируюсь на курсовых и дипломах. Гарантирую уникальность и соблюдение ГОСТ."),
            ("Сидорова Мария", "Sidorova_M", "Готова взяться за сложные заказы. Опыт в экономике и менеджменте."),
            ("Иванов Дмитрий", "Ivanov_D", "Выполняю работы с 2015. Уже 50+ выполненных дипломов."),
            ("Кузнецова Елена", "Kuznetsova_E", "Специалист по техническим дисциплинам. Быстрое выполнение и точность."),
            ("Никитин Игорь", "Nikitin_I", "Работаю с студенческими работами с 2019. Люблю качественную работу."),
            ("Попова Анна", "Popova_A", "Экономист по образованию. Готова помочь с анализами и расчетами."),
            ("Васильев Сергей", "Vasiliev_S", "Опытный автор. Выполняю работы на высокую оценку."),
            ("Макарова Оксана", "Makarova_O", "Работаю с 2020. Гарантирую уникальность и соблюдение всех требований.")
        ]
        name, login, comment = fake_names[i]
        # Создаем фейкового исполнителя
        exec_user = q("SELECT id FROM users WHERE login=?", (login,), one=True)
        if not exec_user:
            exec_user_id = ex("INSERT INTO users(login,pass_hash,name,role,balance,held,bio,specialization,is_blocked,created_at) VALUES(?,?,?,?,?,?,?,?,?,?)",
                              (login, generate_password_hash("fake123"), name, "executor", 0, 0, comment,
                               "Экономика, информатика, технические дисциплины", 0, now_str()))
        else:
            exec_user_id = exec_user["id"]
        ex("INSERT INTO bids(order_id,executor_id,price,days,comment,created_at) VALUES(?,?,?,?,?,?)",
           (oid, exec_user_id, fake_price, fake_days, comment, now_str()))
    log_event(oid, g.user["id"], "Создано 8 фейковых ставок (демо-сценарий).")
    flash("Ставка размещена.", "success")
    return back(oid)

@app.route("/bid/<int:bid_id>/withdraw", methods=["POST"])
@role_required("executor")
def bid_withdraw(bid_id):
    b = q("SELECT * FROM bids WHERE id=?", (bid_id,), one=True)
    if not b or b["executor_id"] != g.user["id"]:
        abort(403)
    o = get_order(b["order_id"])
    if o["state"] == "bidding" and b["status"] in ("pending", "countered"):
        ex("UPDATE bids SET status='withdrawn' WHERE id=?", (bid_id,))
        log_event(o["id"], g.user["id"], "Ставка отозвана.")
        flash("Ставка отозвана.", "success")
        return back(o["id"])

@app.route("/bid/<int:bid_id>/counter", methods=["POST"])
@role_required("customer")
def bid_counter(bid_id):
    b = q("SELECT * FROM bids WHERE id=?", (bid_id,), one=True)
    if not b:
        abort(404)
    o = get_order(b["order_id"])
    if o["customer_id"] != g.user["id"] or o["state"] != "bidding" or b["status"] != "pending":
        abort(403)
    price = parse_float(request.form.get("price"))
    try:
        days = int(request.form.get("days", "0"))
    except ValueError:
        days = 0
    if price <= 0 or days < 1:
        flash("Укажите цену и срок.", "error")
        return back(o["id"])
    ex("UPDATE bids SET status='countered', counter_price=?, counter_days=? WHERE id=?",
       (round(price, 2), days, bid_id))
    log_event(o["id"], g.user["id"], f"Встречное: {price:.2f} ₽, {days} дн.")
    notify(b["executor_id"], f"Встречное по #{o['id']}: {price:.2f} ₽", order_link(o["id"]), "bid")
    flash("Встречное отправлено.", "success")
    return back(o["id"])

@app.route("/bid/<int:bid_id>/counter_respond", methods=["POST"])
@role_required("executor")
def bid_counter_respond(bid_id):
    b = q("SELECT * FROM bids WHERE id=?", (bid_id,), one=True)
    if not b or b["executor_id"] != g.user["id"] or b["status"] != "countered":
        abort(403)
    o = get_order(b["order_id"])
    if request.form.get("decision") == "accept":
        ex("UPDATE bids SET status='pending', price=?, days=?, counter_price=NULL, counter_days=NULL WHERE id=?",
           (b["counter_price"], b["counter_days"], bid_id))
        log_event(o["id"], g.user["id"], "Встречное принято.")
        notify(o["customer_id"], f"Автор принял условия по #{o['id']}", order_link(o["id"]), "bid")
        flash("Условия приняты.", "success")
    else:
        ex("UPDATE bids SET status='withdrawn' WHERE id=?", (bid_id,))
        log_event(o["id"], g.user["id"], "Встречное отклонено.")
        flash("Отклонено.", "info")
    return back(o["id"])

@app.route("/order/<int:oid>/accept_bid/<int:bid_id>", methods=["POST"])
@role_required("customer")
def accept_bid(oid, bid_id):
    o = get_order(oid)
    if o["customer_id"] != g.user["id"] or o["state"] != "bidding":
        abort(403)
    b = q("SELECT b.*, u.name AS executor_name, u.is_verified FROM bids b "
          "JOIN users u ON u.id=b.executor_id WHERE b.id=? AND b.order_id=? AND b.status='pending'", (bid_id, oid), one=True)
    if not b:
        flash("Ставка не найдена.", "error")
        return back(oid)
    
    # Проверить, является ли это фейковым исполнителем (имя в формате "Фамилия Имя")
    executor_name = b["executor_name"]
    app.logger.info(f"accept_bid: bid={bid_id}, executor_name='{executor_name}', len={len(executor_name)}")
    if " " in executor_name and len(executor_name) > 10:
        flash("Заказчик отказался от заказа с этим исполнителем.", "error")
        return back(oid)
    
    promised = (datetime.now() + timedelta(days=b["days"])).strftime("%Y-%m-%d")
    
    # Создать платёж через ЮKassa
    try:
        payment = Payment.create({
            "amount": {
                "value": str(b["price"]),
                "currency": "RUB"
            },
            "capture": True,  # Сразу списываем, без Hold
            "description": f"Оплата ставки #{bid_id} на заказ #{oid}",
            "metadata": {
                "bid_id": str(bid_id),
                "order_id": str(oid),
                "user_id": str(g.user["id"]),
                "type": "bid_payment"
            },
            "confirmation": {
                "type": "redirect",
                "return_url": url_for("order_detail", oid=oid, _external=True)
            },
            "payer": {
                "email": (g.user["email"] if "email" in g.user.keys() else g.user["name"].replace(" ", "_") + "@studworks.local")
            }
        }, idempotency_key=str(uuid.uuid4()))
        
        app.logger.info(f"Created payment: id={payment.id}, status={payment.status}, confirmation_url={payment.confirmation.confirmation_url if payment.confirmation else 'none'}")
        
        # Сохраняем id платежа в ставке и заказе, ставка в payment_pending
        conn = db()
        try:
            conn.execute("UPDATE bids SET payment_id=?, status='payment_pending' WHERE id=?", (payment.id, bid_id))
            # Обновить другие ставки на rejected, чтобы убрать кнопку "Принять"
            conn.execute("UPDATE bids SET status='rejected' WHERE order_id=? AND id!=? AND status IN ('pending','countered','payment_pending','payment_countered')", (oid, bid_id))
            conn.execute("UPDATE orders SET payment_bid_id=?, state='assigned', executor_id=?, price=?, "
                         "promised_date=?, assigned_at=?, updated_at=? WHERE id=?",
                         (bid_id, b["executor_id"], b["price"], promised, now_str(), now_str(), oid))
            conn.commit()
            app.logger.info(f"Updated bids: bid={bid_id} to payment_pending, others to rejected; order={oid} to assigned")
        except Exception as db_err:
            app.logger.error(f"Database error saving payment: {db_err}")
            # Платёж уже создан, но не привязан — это не критично
        
        log_event(oid, g.user["id"], f"Создан платёж через ЮKassa: {payment.id}", "bidding", "assigned")
        
        # Редирект на подтверждение оплаты
        return redirect(payment.confirmation.confirmation_url)
        
    except Exception as e:
        app.logger.error(f"accept_bid payment error: {e}", exc_info=True)
        flash("Ошибка создания платежа. Попробуйте позже.", "error")
        return back(oid)

@app.route("/order/<int:oid>/cancel", methods=["POST"])
@role_required("customer")
def cancel_order(oid):
    o = get_order(oid)
    if o["customer_id"] != g.user["id"]:
        abort(403)
    if o["state"] != "bidding":
        flash("Отмена только до принятия ставки.", "error")
        return back(oid)
    refund_bidding(o, g.user["id"], "Отмена заказчиком.")
    flash("Заявка отменена.", "success")
    return back(oid)

@app.route("/order/<int:oid>/start", methods=["POST"])
@login_required
def start_work(oid):
    o = get_order(oid)
    if not exec_only(o) or o["state"] != "assigned":
        abort(403)
    ex("UPDATE orders SET started_at=? WHERE id=?", (now_str(), oid))
    set_state(o, "in_progress", g.user["id"], "Исполнитель начал работу.")
    notify(o["customer_id"], f"Исполнитель начал работу #{oid}", order_link(oid))
    return back(oid)

def _submit_result(oid, kind, target_state, event_text):
    o = get_order(oid)
    if not exec_only(o):
        abort(403)
    link = request.form.get("result_link", "").strip()
    note = request.form.get("result_note", "").strip()
    fid = save_upload("file", oid, g.user["id"], kind)
    if not fid and not link:
        flash("Приложите файл или ссылку.", "error")
        return
    ap = parse_float(request.form.get("antiplagiat"), -1)
    ex("UPDATE orders SET result_link=?, result_note=?, antiplagiat=? WHERE id=?",
       (link or o["result_link"], note or o["result_note"],
        ap if 0 <= ap <= 100 else o["antiplagiat"], oid))
    set_state(o, target_state, g.user["id"], event_text)

@app.route("/order/<int:oid>/submit_draft", methods=["POST"])
@login_required
def submit_draft(oid):
    o = get_order(oid)
    if o["state"] != "in_progress":
        abort(403)
    _submit_result(oid, "draft", "executor_review", "Сдан черновик.")
    flash("Черновик загружен.", "success")
    return back(oid)

@app.route("/order/<int:oid>/rework", methods=["POST"])
@login_required
def rework(oid):
    o = get_order(oid)
    if not exec_only(o) or o["state"] != "executor_review":
        abort(403)
    set_state(o, "in_progress", g.user["id"], "Возврат в работу.")
    return back(oid)

@app.route("/order/<int:oid>/to_admin", methods=["POST"])
@login_required
def to_admin(oid):
    o = get_order(oid)
    if not exec_only(o) or o["state"] != "executor_review":
        abort(403)
    set_state(o, "admin_review", g.user["id"], "На контроль админу.")
    notify_admins(f"Заявка #{oid} ожидает контроля", order_link(oid))
    flash("Отправлено админу.", "success")
    return back(oid)

@app.route("/order/<int:oid>/ready", methods=["POST"])
@login_required
def ready(oid):
    o = get_order(oid)
    if not exec_only(o) or o["state"] != "executor_review":
        abort(403)
    if not has_result(o):
        flash("Нет результата.", "error")
        return back(oid)
    set_state(o, "customer_review", g.user["id"], "Готово к сдаче.")
    notify(o["customer_id"], f"Работа #{oid} сдана", order_link(oid))
    flash("Передано заказчику.", "success")
    return back(oid)

@app.route("/order/<int:oid>/fix", methods=["POST"])
@login_required
def send_fix(oid):
    o = get_order(oid)
    if o["state"] != "revision":
        abort(403)
    _submit_result(oid, "result", "customer_review", "Исправлено исполнителем.")
    notify(o["customer_id"], f"Исправленная версия #{oid}", order_link(oid))
    flash("Отправлено.", "success")
    return back(oid)

@app.route("/order/<int:oid>/extension", methods=["POST"])
@login_required
def extension_request(oid):
    o = get_order(oid)
    if not exec_only(o) or o["state"] not in WORK_STATES:
        abort(403)
    if q("SELECT id FROM extensions WHERE order_id=? AND status='pending'", (oid,), one=True):
        flash("Запрос уже ожидает.", "error")
        return back(oid)
    try:
        days = int(request.form.get("days", "0"))
    except ValueError:
        days = 0
    reason = request.form.get("reason", "").strip()
    if days < 1 or not reason:
        flash("Укажите дни и причину.", "error")
        return back(oid)
    ex("INSERT INTO extensions(order_id,days,reason,status,created_at) VALUES(?,?,?,'pending',?)",
       (oid, days, reason, now_str()))
    log_event(oid, g.user["id"], f"Запрос продления +{days} дн.")
    notify(o["customer_id"], f"Продление #{oid} +{days} дн.", order_link(oid))
    flash("Запрос отправлен.", "success")
    return back(oid)

@app.route("/extension/<int:eid>/decide", methods=["POST"])
@role_required("customer")
def extension_decide(eid):
    e = q("SELECT * FROM extensions WHERE id=?", (eid,), one=True)
    if not e or e["status"] != "pending":
        abort(404)
    o = get_order(e["order_id"])
    if o["customer_id"] != g.user["id"]:
        abort(403)
    if request.form.get("decision") == "approve":
        base_date = o["promised_date"] or date.today().isoformat()
        new_date = (datetime.strptime(base_date, "%Y-%m-%d") + timedelta(days=e["days"])).strftime("%Y-%m-%d")
        ex("UPDATE orders SET promised_date=? WHERE id=?", (new_date, o["id"]))
        ex("UPDATE extensions SET status='approved', decided_at=? WHERE id=?", (now_str(), eid))
        log_event(o["id"], g.user["id"], f"Продление до {new_date}.")
        notify(o["executor_id"], f"Продление #{o['id']} одобрено", order_link(o["id"]))
        flash("Срок продлён.", "success")
    else:
        ex("UPDATE extensions SET status='rejected', decided_at=? WHERE id=?", (now_str(), eid))
        log_event(o["id"], g.user["id"], "Продление отклонено.")
        flash("Отклонено.", "info")
    return back(o["id"])

@app.route("/order/<int:oid>/admin_approve", methods=["POST"])
@role_required("admin")
def admin_approve(oid):
    o = get_order(oid)
    if o["state"] != "admin_review":
        abort(403)
    set_state(o, "customer_review", g.user["id"], "Одобрено админом.")
    notify(o["customer_id"], f"Работа #{oid} одобрена админом", order_link(oid))
    flash("Одобрено.", "success")
    return back(oid)

@app.route("/order/<int:oid>/admin_return", methods=["POST"])
@role_required("admin")
def admin_return(oid):
    o = get_order(oid)
    if o["state"] != "admin_review":
        abort(403)
    comment = request.form.get("comment", "").strip() or "Замечания."
    set_state(o, "revision", g.user["id"], f"Возврат админом: {comment}")
    notify(o["executor_id"], f"Админ вернул #{oid}: {comment}", order_link(oid))
    flash("Возвращено.", "success")
    return back(oid)

@app.route("/order/<int:oid>/accept", methods=["POST"])
@role_required("customer")
def accept_work(oid):
    o = get_order(oid)
    if o["customer_id"] != g.user["id"] or o["state"] != "customer_review":
        abort(403)
    if settle(o, g.user["id"], "Заказчик принял работу"):
        flash("Работа принята.", "success")
        return back(oid)

@app.route("/order/<int:oid>/request_revision", methods=["POST"])
@role_required("customer")
def request_revision(oid):
    o = get_order(oid)
    if o["customer_id"] != g.user["id"] or o["state"] != "customer_review":
        abort(403)
    comment = request.form.get("comment", "").strip()
    if not comment:
        flash("Опишите правки.", "error")
        return back(oid)
    if o["revisions_left"] <= 0:
        flash("Лимит правок исчерпан.", "error")
        return back(oid)
    left = o["revisions_left"] - 1
    ex("UPDATE orders SET revisions_left=? WHERE id=?", (left, oid))
    set_state(o, "revision", g.user["id"], f"Правки (осталось {left}): {comment}")
    notify(o["executor_id"], f"Правки #{oid}: {comment}", order_link(oid))
    flash("Отправлено на правку.", "success")
    return back(oid)

@app.route("/order/<int:oid>/dispute", methods=["POST"])
@role_required("customer")
def open_dispute(oid):
    o = get_order(oid)
    if o["customer_id"] != g.user["id"] or o["state"] != "customer_review":
        abort(403)
    reason = request.form.get("reason", "").strip()
    if not reason:
        flash("Укажите причину.", "error")
        return back(oid)
    save_upload("file", oid, g.user["id"], "dispute")
    set_state(o, "disputed", g.user["id"], f"Спор: {reason}")
    notify(o["executor_id"], f"Спор #{oid}", order_link(oid))
    notify_admins(f"Спор #{oid}", order_link(oid))
    flash("Спор открыт.", "info")
    return back(oid)

@app.route("/order/<int:oid>/resolve", methods=["POST"])
@role_required("admin")
def resolve_dispute(oid):
    o = get_order(oid)
    if o["state"] != "disputed":
        abort(403)
    decision = request.form.get("decision", "")
    comment = request.form.get("comment", "").strip()
    pct = min(100, max(0, int(parse_float(request.form.get("pct"), 100))))
    if decision == "pay":
        settle(o, g.user["id"], f"Решение админа: выплата {pct}%. {comment}", pct)
        flash(f"Выплата {pct}%.", "success")
    elif decision == "refund":
        settle(o, g.user["id"], f"Решение админа: возврат. {comment}", 0, cancel=True)
        flash("Возврат заказчику.", "success")
    elif decision == "revision":
        set_state(o, "revision", g.user["id"], f"Решение админа: правки. {comment}")
        flash("Возвращено на правку.", "success")
    else:
        flash("Выберите решение.", "error")
    audit("resolve_dispute", f"#{oid}: {decision} {pct}%")
    return back(oid)

@app.route("/order/<int:oid>/review", methods=["POST"])
@login_required
def leave_review(oid):
    o = get_order(oid)
    if o["state"] != "completed":
        abort(403)
    if g.user["id"] == o["customer_id"]:
        target = o["executor_id"]
    elif o["executor_id"] and g.user["id"] == o["executor_id"]:
        target = o["customer_id"]
    else:
        abort(403)
    if q("SELECT id FROM reviews WHERE order_id=? AND author_id=?", (oid, g.user["id"]), one=True):
        flash("Отзыв уже есть.", "error")
        return back(oid)
    try:
        stars = min(5, max(1, int(request.form.get("stars", "5"))))
    except ValueError:
        stars = 5
    ex("INSERT INTO reviews(order_id,author_id,target_id,stars,comment,created_at) VALUES(?,?,?,?,?,?)",
       (oid, g.user["id"], target, stars, request.form.get("comment", "").strip(), now_str()))
    log_event(oid, g.user["id"], f"Отзыв: {'★' * stars}")
    notify(target, f"Новый отзыв по #{oid}", order_link(oid), "review")
    flash("Спасибо за отзыв.", "success")
    return back(oid)

@app.route("/review/<int:rid>/reply", methods=["POST"])
@login_required
def review_reply(rid):
    r = q("SELECT * FROM reviews WHERE id=?", (rid,), one=True)
    if not r or r["target_id"] != g.user["id"]:
        abort(403)
    if r["reply"]:
        flash("Ответ уже есть.", "info")
        return back(r["order_id"])
    text = request.form.get("text", "").strip()
    if not text:
        flash("Введите ответ.", "error")
        return back(r["order_id"])
    ex("UPDATE reviews SET reply=?, reply_at=? WHERE id=?", (text, now_str(), rid))
    notify(r["author_id"], f"Ответ на отзыв по #{r['order_id']}", order_link(r["order_id"]), "review")
    flash("Ответ опубликован.", "success")
    return back(r["order_id"])

# ============================== ЧАТ / ФАЙЛЫ / ИЗБРАННОЕ =====================
@app.route("/order/<int:oid>/message", methods=["POST"])
@login_required
def post_message(oid):
    o = get_order(oid)
    if not can_view(o, g.user):
        abort(403)
    text = request.form.get("text", "").strip()
    if text:
        ex("INSERT INTO messages(order_id,user_id,text,created_at) VALUES(?,?,?,?)",
           (oid, g.user["id"], text, now_str()))
        for uid in {o["customer_id"], o["executor_id"]} - {g.user["id"], None}:
            notify(uid, f"Сообщение по #{oid}", order_link(oid) + "#chat", "msg")
    return redirect(url_for("order_detail", oid=oid) + "#chat")

@app.route("/order/<int:oid>/attach", methods=["POST"])
@login_required
def attach_file(oid):
    o = get_order(oid)
    if not can_view(o, g.user):
        abort(403)
    kind = "task" if g.user["id"] == o["customer_id"] else "attach"
    if save_upload("file", oid, g.user["id"], kind):
        log_event(oid, g.user["id"], "Файл прикреплён.")
        flash("Файл прикреплён.", "success")
        return back(oid)

@app.route("/order/<int:oid>/fav", methods=["POST"])
@login_required
def fav_toggle(oid):
    o = get_order(oid)
    if not can_view(o, g.user):
        abort(403)
    if q("SELECT 1 x FROM favorites WHERE user_id=? AND order_id=?", (g.user["id"], oid), one=True):
        ex("DELETE FROM favorites WHERE user_id=? AND order_id=?", (g.user["id"], oid))
        flash("Убрано из избранного.", "info")
    else:
        ex("INSERT INTO favorites(user_id,order_id,created_at) VALUES(?,?,?)", (g.user["id"], oid, now_str()))
        flash("В избранном.", "success")
    return back(oid)

@app.route("/favorites")
@login_required
def favorites():
    items = q("""SELECT o.*, c.name AS customer_name, e.name AS executor_name
                 FROM favorites f JOIN orders o ON o.id=f.order_id
                 JOIN users c ON c.id=o.customer_id LEFT JOIN users e ON e.id=o.executor_id
                 WHERE f.user_id=? ORDER BY f.created_at DESC""", (g.user["id"],))
    return render_template("favorites.html", items=items)

@app.route("/file/<int:fid>")
@login_required
def download_file(fid):
    f = q("SELECT * FROM files WHERE id=?", (fid,), one=True)
    if not f:
        abort(404)
    if not can_view(get_order(f["order_id"]), g.user):
        abort(403)
    return send_from_directory(UPLOAD_DIR, f["stored_name"], as_attachment=True, download_name=f["orig_name"])

@app.route("/file/<int:fid>/preview")
@login_required
def preview_file(fid):
    f = q("SELECT * FROM files WHERE id=?", (fid,), one=True)
    if not f:
        abort(404)
    if not can_view(get_order(f["order_id"]), g.user):
        abort(403)
    if f["orig_name"].rsplit(".", 1)[-1].lower() not in IMG_EXT:
        abort(404)
    return send_from_directory(UPLOAD_DIR, f["stored_name"])

# ============================== УСЛУГИ (отключено) ==========================
@app.route("/services")
def services_disabled():
    return redirect(url_for("profile", uid=g.user["id"]) if g.user else url_for("index"))

@app.route("/service/new", methods=["GET", "POST"])
def service_new_disabled():
    return redirect(url_for("profile", uid=g.user["id"]) if g.user else url_for("index"))

@app.route("/service/<int:sid>/edit", methods=["GET", "POST"])
def service_edit_disabled(sid):
    return redirect(url_for("profile", uid=g.user["id"]) if g.user else url_for("index"))

@app.route("/service/<int:sid>/toggle", methods=["POST"])
def service_toggle_disabled(sid):
    return redirect(url_for("profile", uid=g.user["id"]) if g.user else url_for("index"))

@app.route("/service/<int:sid>/delete", methods=["POST"])
def service_delete_disabled(sid):
    return redirect(url_for("profile", uid=g.user["id"]) if g.user else url_for("index"))

@app.route("/service/<int:sid>")
def service_detail_disabled(sid):
    return redirect(url_for("profile", uid=g.user["id"]) if g.user else url_for("index"))

@app.route("/service/<int:sid>/order", methods=["POST"])
@role_required("customer")
def service_order(sid):
    s = q("""SELECT s.*, u.name AS executor_name FROM services s JOIN users u ON u.id=s.executor_id
             WHERE s.id=? AND s.active=1 AND u.is_blocked=0 AND u.is_available=1""", (sid,), one=True)
    if not s:
        flash("Услуга недоступна.", "error")
        return redirect(url_for("services"))
    if g.user["balance"] < s["price"]:
        flash("Недостаточно средств.", "error")
        return redirect(url_for("topup"))
    oid = ex("""INSERT INTO orders(customer_id,title,work_type,subject,description,deadline,budget,
               state,revisions_left,urgent,tags,created_at,updated_at)
               VALUES(?,?,?,?,?,?,?,'bidding',?,0,?,?,?)""",
             (g.user["id"], s["title"], s["work_type"], "", s["description"] or s["title"],
              (date.today() + timedelta(days=s["days"])).isoformat(), s["price"],
              get_settings()["max_revisions"], "услуга", now_str(), now_str()))
    bid_id = ex("INSERT INTO bids(order_id,executor_id,price,days,comment,created_at) VALUES(?,?,?,?,?,?)",
                (oid, s["executor_id"], s["price"], s["days"], f"Услуга: {s['title']}", now_str()))
    ok, err = accept_bid_atomic(get_order(oid), q("SELECT * FROM bids WHERE id=?", (bid_id,), one=True))
    if not ok:
        refund_bidding(get_order(oid), g.user["id"], "Отмена прямого заказа.")
        flash(err, "error")
        return redirect(url_for("service_detail", sid=sid))
    log_event(oid, g.user["id"], f"Прямой заказ услуги #{sid} (Hold).", "bidding", "assigned")
    notify(s["executor_id"], f"Прямой заказ #{oid}", order_link(oid), "bid")
    flash("Услуга заказана.", "success")
    return redirect(url_for("order_detail", oid=oid))

# ============================== ПОДДЕРЖКА / НОВОСТИ / KB ====================
@app.route("/support", methods=["GET", "POST"])
@login_required
def support():
    if request.method == "POST":
        subject = request.form.get("subject", "").strip()
        text = request.form.get("text", "").strip()
        if not subject or not text:
            flash("Укажите тему и сообщение.", "error")
        else:
            tid = ex("INSERT INTO tickets(user_id,subject,status,created_at) VALUES(?,?,'open',?)",
                     (g.user["id"], subject, now_str()))
            ex("INSERT INTO ticket_msgs(ticket_id,user_id,text,created_at) VALUES(?,?,?,?)",
               (tid, g.user["id"], text, now_str()))
            notify_admins(f"Тикет #{tid}: {subject}", f"/support/{tid}")
            flash("Тикет создан.", "success")
            return redirect(url_for("support_thread", tid=tid))
    if g.user["role"] == "admin":
        tickets = q("""SELECT t.*, u.name FROM tickets t JOIN users u ON u.id=t.user_id
                       ORDER BY (t.status='open') DESC, t.id DESC LIMIT 200""")
    else:
        tickets = q("""SELECT t.*, u.name FROM tickets t JOIN users u ON u.id=t.user_id
                       WHERE t.user_id=? ORDER BY t.id DESC""", (g.user["id"],))
    return render_template("support.html", tickets=tickets)

@app.route("/support/<int:tid>", methods=["GET", "POST"])
@login_required
def support_thread(tid):
    t = q("""SELECT t.*, u.name FROM tickets t JOIN users u ON u.id=t.user_id WHERE t.id=?""", (tid,), one=True)
    if not t:
        abort(404)
    if g.user["role"] != "admin" and t["user_id"] != g.user["id"]:
        abort(403)
    if request.method == "POST":
        text = request.form.get("text", "").strip()
        if text and t["status"] == "open":
            ex("INSERT INTO ticket_msgs(ticket_id,user_id,text,created_at) VALUES(?,?,?,?)",
               (tid, g.user["id"], text, now_str()))
            if g.user["role"] == "admin":
                notify(t["user_id"], f"Ответ поддержки #{tid}", f"/support/{tid}")
            else:
                notify_admins(f"Сообщение в тикете #{tid}", f"/support/{tid}")
            return redirect(url_for("support_thread", tid=tid))
    msgs = q("""SELECT m.*, u.name, u.role FROM ticket_msgs m JOIN users u ON u.id=m.user_id
                WHERE m.ticket_id=? ORDER BY m.id""", (tid,))
    return render_template("support_thread.html", t=t, msgs=msgs)

@app.route("/support/<int:tid>/status", methods=["POST"])
@login_required
def support_status(tid):
    t = q("SELECT * FROM tickets WHERE id=?", (tid,), one=True)
    if not t:
        abort(404)
    if g.user["role"] != "admin" and t["user_id"] != g.user["id"]:
        abort(403)
    new = "closed" if t["status"] == "open" else "open"
    if new == "open" and g.user["role"] != "admin":
        abort(403)
    ex("UPDATE tickets SET status=? WHERE id=?", (new, tid))
    flash("Статус тикета изменён.", "success")
    return redirect(url_for("support_thread", tid=tid))

# ============================== НОВОСТИ (отключено) =========================
@app.route("/news")
def news_disabled():
    return redirect(url_for("profile", uid=g.user["id"]) if g.user else url_for("index"))

@app.route("/news/<int:pid>")
def news_detail_disabled(pid):
    # Query posts with author name joined
    sql = """
    SELECT p.id, p.title, p.body, p.created_at, u.name as author
    FROM posts p
    JOIN users u ON p.author_id = u.id
    WHERE p.id = ?
    """
    p = q(sql, (pid,), one=True)
    if not p:
        abort(404)
    return render_template("news_detail.html", p=p)

@app.route("/news/new", methods=["GET", "POST"])
@role_required("admin")
def news_new_disabled():
    flash("Раздел новостей отключен.", "info")
    return redirect(url_for("profile", uid=g.user["id"]))

@app.route("/news/<int:pid>/delete", methods=["POST"])
@role_required("admin")
def news_delete_disabled(pid):
    flash("Раздел новостей отключен.", "info")
    return redirect(url_for("admin_panel"))

# ============================== БАЗА ЗНАНИЙ (отключено) ======================
@app.route("/kb")
def kb_disabled():
    return redirect(url_for("profile", uid=g.user["id"]) if g.user else url_for("index"))

@app.route("/kb/<int:aid>")
def kb_detail_disabled(aid):
    return redirect(url_for("profile", uid=g.user["id"]) if g.user else url_for("index"))

@app.route("/kb/new", methods=["GET", "POST"])
@role_required("admin")
def kb_new_disabled():
    flash("Раздел базы знаний отключен.", "info")
    return redirect(url_for("profile", uid=g.user["id"]))

@app.route("/kb/<int:aid>/edit", methods=["GET", "POST"])
@role_required("admin")
def kb_edit_disabled(aid):
    flash("Раздел базы знаний отключен.", "info")
    return redirect(url_for("profile", uid=g.user["id"]))

@app.route("/kb/<int:aid>/delete", methods=["POST"])
@role_required("admin")
def kb_delete_disabled(aid):
    flash("Раздел базы знаний отключен.", "info")
    return redirect(url_for("profile", uid=g.user["id"]))

@app.route("/help")
def help_page_disabled():
    flash("Раздел справки отключен.", "info")
    return redirect(url_for("profile", uid=g.user["id"]) if g.user else url_for("index"))

@app.route("/legal/privacy")
def legal_privacy():
    return render_template("legal_privacy.html")

@app.route("/legal/terms")
def legal_terms():
    return render_template("legal_terms.html")

@app.route("/legal/offer")
def legal_offer():
    return render_template("legal_offer.html")

@app.route("/legal/cookies")
def legal_cookies():
    return render_template("legal_cookies.html")

# ============================== DASHBOARD (отключено) ===================
@app.route("/board")
def board_disabled():
    return redirect(url_for("profile", uid=g.user["id"]) if g.user else url_for("index"))

@app.route("/stats")
def stats_disabled():
    return redirect(url_for("profile", uid=g.user["id"]) if g.user else url_for("index"))

@app.route("/calendar")
def calendar_view_disabled():
    return redirect(url_for("profile", uid=g.user["id"]) if g.user else url_for("index"))

@app.route("/calendar.ics")
def calendar_ics_disabled():
    return redirect(url_for("profile", uid=g.user["id"]) if g.user else url_for("index"))

# ============================== АДМИН =======================================
@app.route("/admin")
@role_required("admin")
def admin_panel():
    users = q("SELECT * FROM users ORDER BY id")
    orders = q("""SELECT o.*, c.name AS customer_name, e.name AS executor_name
                  FROM orders o JOIN users c ON c.id=o.customer_id
                  LEFT JOIN users e ON e.id=o.executor_id ORDER BY o.id DESC LIMIT 300""")
    stats_d = {"users": len(users), "orders": len(orders),
               "disputes": sum(1 for o in orders if o["state"] == "disputed"),
               "held": sum(u["held"] for u in users),
               "done": sum(1 for o in orders if o["state"] == "completed"),
               "revenue": q("SELECT COALESCE(SUM(amount),0) s FROM transactions WHERE kind='commission'", one=True)["s"],
               "turnover": q("SELECT COALESCE(SUM(amount),0) s FROM transactions WHERE kind IN ('payout','milestone')",
                             one=True)["s"]}
    return render_template("admin.html", users=users, orders=orders, stats=stats_d,
                           disputes=[o for o in orders if o["state"] == "disputed"],
                           wds=q("""SELECT w.*, u.name FROM withdrawals w JOIN users u ON u.id=w.user_id
                                    WHERE w.status='pending' ORDER BY w.id"""))

@app.route("/admin/create-executor", methods=["POST"])
@role_required("admin")
def admin_create_executor():
    login_ = request.form.get("login", "").strip()
    name = request.form.get("name", "").strip()
    pw = request.form.get("password", "")
    
    if len(login_) < 3 or len(pw) < 6 or not name:
        flash("Логин ≥ 3 символов, пароль ≥ 6, укажите имя.", "error")
    elif q("SELECT id FROM users WHERE login=?", (login_,), one=True):
        flash("Логин уже занят.", "error")
    else:
        uid = ex("INSERT INTO users(login,pass_hash,name,role,balance,specialization,ref_code,created_at) "
                 "VALUES(?,?,?,?,0,'',?,?)", 
                 (login_, generate_password_hash(pw), name, "executor", make_ref_code(), now_str()))
        audit("create_executor", f"login={login_} name={name}")
        flash(f"Исполнитель {name} ({login_}) успешно создан.", "success")
        
    return redirect(url_for("admin_panel"))

@app.route("/admin/reports")
@role_required("admin")
def admin_reports():
    return render_template("admin_reports.html", rows=q("""SELECT r.*, u.name AS reporter FROM reports r
                                                            JOIN users u ON u.id=r.reporter_id
                                                            ORDER BY (r.status='open') DESC, r.id DESC LIMIT 300"""))

@app.route("/admin/reports/<int:rid>/resolve", methods=["POST"])
@role_required("admin")
def report_resolve(rid):
    r = q("SELECT * FROM reports WHERE id=?", (rid,), one=True)
    if not r:
        abort(404)
    resolution = request.form.get("resolution", "").strip() or "Рассмотрено."
    ex("UPDATE reports SET status='resolved', resolved_by=?, resolution=? WHERE id=?",
       (g.user["id"], resolution, rid))
    audit("report_resolve", f"#{rid}: {resolution}")
    notify(r["reporter_id"], f"Жалоба #{rid} рассмотрена: {resolution}", "/notifications")
    flash("Жалоба рассмотрена.", "success")
    return redirect(url_for("admin_reports"))

@app.route("/admin/audit")
@role_required("admin")
def admin_audit():
    return render_template("audit.html", rows=q("""SELECT a.*, u.name FROM audit a
                                                    JOIN users u ON u.id=a.admin_id ORDER BY a.id DESC LIMIT 300"""))

@app.route("/admin/system")
@role_required("admin")
def admin_system():
    if request.method == "POST":
        if "backup_now" in request.form:
            run_backup()
            flash("Бэкап создан.", "success")
            return redirect(url_for("admin_system"))
        
        # Update backup settings
        enabled = request.form.get("backup_enabled") == "on"
        max_age = max(1, int(request.form.get("backup_max_age", "30")))
        
        set_setting("backup_enabled", "1" if enabled else "0")
        set_setting("backup_max_age", str(max_age))
        
        flash("Настройки бэкапа сохранены.", "success")
        return redirect(url_for("admin_system"))
    
    # Read current settings
    backup_enabled_db = q("SELECT value FROM settings WHERE key='backup_enabled'", one=True)
    backup_max_age_db = q("SELECT value FROM settings WHERE key='backup_max_age'", one=True)
    backup_enabled = backup_enabled_db["value"] == "1" if backup_enabled_db else BACKUP_ENABLED
    backup_max_age = int(backup_max_age_db["value"]) if backup_max_age_db else BACKUP_MAX_AGE_DAYS
    
    # Get backup list
    backups = []
    if os.path.exists(BACKUP_DIR):
        for fn in sorted(os.listdir(BACKUP_DIR), reverse=True):
            if fn.startswith("backup_") and fn.endswith(".db"):
                fp = os.path.join(BACKUP_DIR, fn)
                backups.append({
                    "name": fn,
                    "size": f"{os.path.getsize(fp) / 1024:.1f} KB",
                    "date": datetime.fromtimestamp(os.path.getmtime(fp)).strftime(FMT)
                })
    
    up_count, up_size = 0, 0
    for fn in os.listdir(UPLOAD_DIR):
        p = os.path.join(UPLOAD_DIR, fn)
        if os.path.isfile(p):
            up_count += 1; up_size += os.path.getsize(p)
    info = {"db_size": os.path.getsize(DB_PATH) if os.path.exists(DB_PATH) else 0,
            "uploads_count": up_count, "uploads_size": up_size,
            "python": sys.version.split()[0], "flask": flask.__version__,
            "counts": table_counts(), "settings": load_settings(),
            "last_audit": q("SELECT * FROM audit ORDER BY id DESC LIMIT 1", one=True),
            "backups": backups,
            "backup_enabled": backup_enabled,
            "backup_max_age": backup_max_age,
            "backup_dir": BACKUP_DIR}
    return render_template("system.html", info=info)

@app.route("/admin/user/<int:uid>/verify", methods=["POST"])
@role_required("admin")
def user_verify(uid):
    u = q("SELECT * FROM users WHERE id=? AND role='executor'", (uid,), one=True)
    if not u:
        abort(404)
    ex("UPDATE users SET is_verified=? WHERE id=?", (0 if u["is_verified"] else 1, uid))
    audit("user_verify", u["login"])
    notify(uid, "Профиль верифицирован." if not u["is_verified"] else "Верификация снята.", "/profile")
    flash("Верификация изменена.", "success")
    return redirect(url_for("admin_panel"))

@app.route("/admin/settings", methods=["GET", "POST"])
@role_required("admin")
def admin_settings():
    if request.method == "POST":
        try:
            days = max(0, int(request.form.get("auto_accept_days", "10")))
            revs = max(0, int(request.form.get("max_revisions", "3")))
            ttl = max(0, int(request.form.get("bidding_ttl_days", "14")))
            comm = min(0.9, max(0.0, parse_float(request.form.get("commission"))))
            bprice = max(0, parse_float(request.form.get("boost_price")))
            bdays = max(1, int(request.form.get("boost_days", "7")))
        except ValueError:
            flash("Некорректные значения.", "error")
            return redirect(url_for("admin_settings"))
        for k, v in (("auto_accept_days", days), ("max_revisions", revs), ("bidding_ttl_days", ttl),
                     ("commission", comm), ("boost_price", bprice), ("boost_days", bdays),
                     ("announcement", request.form.get("announcement", "").strip())):
            set_setting(k, v)
        g.settings = load_settings()
        audit("settings", "updated")
        flash("Настройки сохранены.", "success")
        return redirect(url_for("admin_settings"))
    return render_template("settings.html", promos=q("SELECT * FROM promos ORDER BY created_at DESC"))

@app.route("/admin/promo/new", methods=["POST"])
@role_required("admin")
def promo_new():
    code = request.form.get("code", "").strip().upper()
    try:
        pct = min(100, max(1, int(request.form.get("bonus_pct", "10"))))
        uses = max(1, int(request.form.get("uses_left", "100")))
    except ValueError:
        flash("Некорректные параметры.", "error")
        return redirect(url_for("admin_settings"))
    if not code or q("SELECT code FROM promos WHERE code=?", (code,), one=True):
        flash("Пустой или существующий код.", "error")
    else:
        ex("INSERT INTO promos(code,bonus_pct,uses_left,active,created_at) VALUES(?,?,?,1,?)",
           (code, pct, uses, now_str()))
        audit("promo_new", code)
        flash("Промокод создан.", "success")
        return redirect(url_for("admin_settings"))

@app.route("/admin/promo/<code>/toggle", methods=["POST"])
@role_required("admin")
def promo_toggle(code):
    p = q("SELECT * FROM promos WHERE code=?", (code,), one=True)
    if p:
        ex("UPDATE promos SET active=? WHERE code=?", (0 if p["active"] else 1, code))
        audit("promo_toggle", code)
        flash("Статус изменён.", "success")
        return redirect(url_for("admin_settings"))

@app.route("/admin/timeouts", methods=["POST"])
@role_required("admin")
def run_timeouts():
    run_all_timers()
    audit("timeouts", "manual")
    flash("Таймеры проверены.", "info")
    return redirect(url_for("admin_panel"))

@app.route("/admin/user/<int:uid>/block", methods=["POST"])
@role_required("admin")
def user_block(uid):
    u = q("SELECT * FROM users WHERE id=?", (uid,), one=True)
    if not u or u["role"] == "admin" or uid == g.user["id"]:
        abort(403)
    ex("UPDATE users SET is_blocked=? WHERE id=?", (0 if u["is_blocked"] else 1, uid))
    audit("user_block", u["login"])
    flash("Статус изменён.", "success")
    return redirect(url_for("admin_panel"))

@app.route("/admin/user/<int:uid>/adjust", methods=["POST"])
@role_required("admin")
def user_adjust(uid):
    u = q("SELECT * FROM users WHERE id=?", (uid,), one=True)
    if not u:
        abort(404)
    amount = parse_float(request.form.get("amount"))
    note = request.form.get("note", "").strip() or "Корректировка"
    if amount == 0 or u["balance"] + amount < 0:
        flash("Некорректная сумма.", "error")
    else:
        ex("UPDATE users SET balance=balance+? WHERE id=?", (amount, uid))
        tx(uid, amount, "adjust", note=note)
        notify(uid, f"Баланс скорректирован: {amount:+.2f} ₽", "/finance", "money")
        audit("user_adjust", f"{u['login']} {amount:+.2f}")
        flash("Баланс скорректирован.", "success")
        return redirect(url_for("admin_panel"))

@app.route("/admin/withdrawal/<int:wid>/<action>", methods=["POST"])
@role_required("admin")
def withdrawal_decide(wid, action):
    w = q("SELECT * FROM withdrawals WHERE id=?", (wid,), one=True)
    if not w or w["status"] != "pending" or action not in ("approve", "reject"):
        abort(404)
    ex("UPDATE withdrawals SET status=?, processed_at=?, admin_id=? WHERE id=?",
       ("approved" if action == "approve" else "rejected", now_str(), g.user["id"], wid))
    if action == "approve":
        notify(w["user_id"], f"Вывод {w['amount']:.2f} ₽ одобрен", "/finance", "money")
        flash("Одобрено.", "success")
    else:
        ex("UPDATE users SET balance=balance+? WHERE id=?", (w["amount"], w["user_id"]))
        tx(w["user_id"], w["amount"], "withdraw_refund", note="Вывод отклонён")
        notify(w["user_id"], "Вывод отклонён, средства возвращены", "/finance", "money")
        flash("Отклонено.", "info")
    audit("withdrawal", f"#{wid} {action}")
    return redirect(url_for("admin_panel"))

@app.route("/admin/export.csv")
@role_required("admin")
def export_csv():
    orders = q("""SELECT o.*, c.name AS customer_name, e.name AS executor_name
                  FROM orders o JOIN users c ON c.id=o.customer_id
                  LEFT JOIN users e ON e.id=o.executor_id ORDER BY o.id""")
    buf = io.StringIO(); buf.write("\ufeff")
    w = csv.writer(buf, delimiter=";")
    w.writerow(["ID", "Тема", "Тип", "Заказчик", "Исполнитель", "Бюджет", "Цена", "Выплачено",
                "Статус", "Срок", "Создана"])
    for o in orders:
        w.writerow([o["id"], o["title"], o["work_type"], o["customer_name"], o["executor_name"] or "",
                    o["budget"], o["price"], o["paid_amount"], STATES[o["state"]]["label"],
                    o["deadline"] or "", o["created_at"]])
    audit("export_csv", f"{len(orders)} rows")
    return Response(buf.getvalue(), mimetype="text/csv",
                    headers={"Content-Disposition": "attachment; filename=studworks_orders.csv"})

# ============================== ИНСТРУМЕНТЫ АДМИНА ==========================
@app.route("/admin/tools")
@role_required("admin")
def admin_tools():
    counts = table_counts()
    qstr = request.args.get("q", "").strip()
    return render_template("admin_tools.html", counts=counts, tables=TABLES,
                           total_rows=sum(counts.values()), backups=backup_list(), qstr=qstr,
                           results=global_search(qstr) if qstr else {},
                           integrity=json.dumps(integrity_report(), ensure_ascii=False, indent=2)
                           if request.args.get("check") else None,
                           reconcile=json.dumps(reconcile_report(), ensure_ascii=False, indent=2)
                           if request.args.get("reconcile") else None)

@app.route("/admin/tools/seed", methods=["POST"])
@role_required("admin")
def admin_tools_seed():
    counts = ensure_min_entities(MIN_ROWS)
    remove_demo_word()
    audit("seed_min_entities", f"{sum(counts.values())} rows")
    flash(f"Все таблицы заполнены до ≥{MIN_ROWS} записей. Всего: {sum(counts.values())}.", "success")
    return redirect(url_for("admin_tools"))

@app.route("/admin/tools/backup", methods=["POST"])
@role_required("admin")
def admin_tools_backup():
    name = f"backup_{datetime.now().strftime('%Y%m%d_%H%M%S')}.db"
    src = sqlite3.connect(DB_PATH); dst = sqlite3.connect(os.path.join(BACKUP_DIR, name))
    try:
        with dst:
            src.backup(dst)
        audit("backup_create", name)
        flash(f"Бэкап создан: {name}", "success")
    finally:
        dst.close(); src.close()
    return redirect(url_for("admin_tools"))

@app.route("/admin/tools/backup/<name>/download")
@role_required("admin")
def admin_tools_backup_download(name):
    if "/" in name or "\\" in name or not name.endswith(".db"):
        abort(400)
    return send_from_directory(BACKUP_DIR, name, as_attachment=True)

@app.route("/admin/tools/backup/<name>/restore", methods=["POST"])
@role_required("admin")
def admin_tools_backup_restore(name):
    if "/" in name or "\\" in name or not name.endswith(".db"):
        abort(400)
    path = os.path.join(BACKUP_DIR, name)
    if not os.path.exists(path):
        abort(404)
    shutil.copy2(path, DB_PATH)
    audit("backup_restore", name)
    flash("Бэкап восстановлен. Перезапустите приложение.", "success")
    return redirect(url_for("admin_tools"))

@app.route("/admin/tools/broadcast", methods=["POST"])
@role_required("admin")
def admin_tools_broadcast():
    text = request.form.get("text", "").strip()
    role = request.form.get("role", "")
    if not text:
        flash("Введите текст рассылки.", "error")
        return redirect(url_for("admin_tools"))
    users = q("SELECT id FROM users WHERE role=?", (role,)) if role in ("customer", "executor") \
        else q("SELECT id FROM users WHERE role != 'admin'")
    for u in users:
        notify(u["id"], text, "/notifications", "system")
    audit("broadcast", f"role={role or 'all'} count={len(users)}")
    flash(f"Рассылка отправлена: {len(users)} получателей.", "success")
    return redirect(url_for("admin_tools"))

@app.route("/admin/tools/export")
@role_required("admin")
def admin_tools_export():
    data = {t: [dict(r) for r in q(f"SELECT * FROM {t}")] for t in TABLES}
    audit("export_all_json", f"{sum(len(v) for v in data.values())} rows")
    return Response(json.dumps(data, ensure_ascii=False, indent=2), mimetype="application/json",
                    headers={"Content-Disposition": "attachment; filename=studworks_full_export.json"})

@app.route("/admin/tools/prune", methods=["POST"])
@role_required("admin")
def admin_tools_prune():
    cutoff = (datetime.now() - timedelta(days=30)).strftime(FMT)
    n = q("SELECT COUNT(*) c FROM notifications WHERE is_read=1 AND created_at<?", (cutoff,), one=True)["c"]
    ex("DELETE FROM notifications WHERE is_read=1 AND created_at<?", (cutoff,))
    audit("prune_notifications", str(n))
    flash(f"Удалено прочитанных уведомлений старше 30 дней: {n}.", "success")
    return redirect(url_for("admin_tools"))

@app.route("/admin/tools/verify-all", methods=["POST"])
@role_required("admin")
def admin_tools_verify_all():
    n = q("SELECT COUNT(*) c FROM users WHERE role='executor' AND is_verified=0", one=True)["c"]
    ex("UPDATE users SET is_verified=1 WHERE role='executor' AND is_verified=0")
    for u in q("SELECT id FROM users WHERE role='executor'"):
        notify(u["id"], "Ваш профиль верифицирован администратором.", "/profile", "system")
    audit("verify_all_executors", str(n))
    flash(f"Верифицировано авторов: {n}.", "success")
    return redirect(url_for("admin_tools"))

@app.route("/admin/cleanup", methods=["GET", "POST"])
@role_required("admin")
def admin_cleanup():
    if request.method == "POST":
        changed = remove_demo_word()
        audit("cleanup_word", f"tables={len(changed)}")
        flash(f"Слово «демо» убрано из данных. Затронуто таблиц: {len(changed)}.", "success")
        return redirect(url_for("admin_cleanup"))
    return render_template("admin_cleanup.html", counts=demo_word_counts())

@app.route("/admin/tools/backup", methods=["GET", "POST"])
@role_required("admin")
def admin_backup():
    if request.method == "POST":
        if "backup_now" in request.form:
            run_backup()
            flash("Бэкап создан.", "success")
            return redirect(url_for("admin_backup"))
        
        enabled = request.form.get("backup_enabled") == "on"
        max_age = max(1, int(request.form.get("backup_max_age", "30")))
        
        set_setting("backup_enabled", "1" if enabled else "0")
        set_setting("backup_max_age", str(max_age))
        
        flash("Настройки бэкапа сохранены.", "success")
        return redirect(url_for("admin_backup"))
    
    backup_enabled_db = q("SELECT value FROM settings WHERE key='backup_enabled'", one=True)
    backup_max_age_db = q("SELECT value FROM settings WHERE key='backup_max_age'", one=True)
    backup_enabled = backup_enabled_db["value"] == "1" if backup_enabled_db else BACKUP_ENABLED
    backup_max_age = int(backup_max_age_db["value"]) if backup_max_age_db else BACKUP_MAX_AGE_DAYS
    
    backups = []
    if os.path.exists(BACKUP_DIR):
        for fn in sorted(os.listdir(BACKUP_DIR), reverse=True):
            if fn.startswith("backup_") and fn.endswith(".db"):
                fp = os.path.join(BACKUP_DIR, fn)
                backups.append({"name": fn, "size": f"{os.path.getsize(fp) / 1024:.1f} KB",
                               "date": datetime.fromtimestamp(os.path.getmtime(fp)).strftime(FMT), "path": fp})
    
    # Stats for display
    up_count, up_size = 0, 0
    for fn in os.listdir(UPLOAD_DIR):
        p = os.path.join(UPLOAD_DIR, fn)
        if os.path.isfile(p):
            up_count += 1; up_size += os.path.getsize(p)
    info = {"db_size": os.path.getsize(DB_PATH) if os.path.exists(DB_PATH) else 0,
            "uploads_count": up_count, "uploads_size": up_size}
    
    return render_template("backup.html", backups=backups, backup_enabled=backup_enabled,
                          backup_max_age=backup_max_age, backup_dir=BACKUP_DIR, info=info)

@app.route("/admin/tools/backup/download/<name>")
@role_required("admin")
def admin_backup_download(name):
    if not name.startswith("backup_") or not name.endswith(".db"):
        abort(400)
    path = os.path.join(BACKUP_DIR, name)
    if not os.path.exists(path):
        abort(404)
    return send_from_directory(BACKUP_DIR, name, as_attachment=True)

@app.route("/admin/tools/backup/restore/<name>", methods=["POST"])
@role_required("admin")
def admin_backup_restore(name):
    if not name.startswith("backup_") or not name.endswith(".db"):
        abort(400)
    path = os.path.join(BACKUP_DIR, name)
    if not os.path.exists(path):
        abort(404)
    
    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    current_backup = f"backup_{timestamp}_before_restore.db"
    shutil.copy2(DB_PATH, os.path.join(BACKUP_DIR, current_backup))
    
    shutil.copy2(path, DB_PATH)
    flash(f"База восстановлена из {name}. Предыдущая версия сохранена как {current_backup}.", "success")
    return redirect(url_for("admin_backup"))

@app.route("/admin/tools/backup/delete/<name>", methods=["POST"])
@role_required("admin")
def admin_backup_delete(name):
    if not name.startswith("backup_") or not name.endswith(".db"):
        abort(400)
    path = os.path.join(BACKUP_DIR, name)
    if os.path.exists(path):
        os.remove(path)
        flash("Бэкап удалён.", "success")
    return redirect(url_for("admin_backup"))

@app.route("/admin/tools/backup/cleanup", methods=["POST"])
@role_required("admin")
def admin_backup_cleanup():
    cleanup_old_backups()
    flash("Старые бэкапы удалены.", "success")
    return redirect(url_for("admin_backup"))

@app.route("/admin/bulk", methods=["GET", "POST"])
@role_required("admin")
def admin_bulk():
    if request.method == "POST":
        action = request.form.get("action", "")
        now = datetime.now()
        n = 0
        if action == "verify_all":
            n = q("SELECT COUNT(*) c FROM users WHERE role='executor' AND is_verified=0", one=True)["c"]
            ex("UPDATE users SET is_verified=1 WHERE role='executor' AND is_verified=0")
            for u in q("SELECT id FROM users WHERE role='executor'"):
                notify(u["id"], "Профиль верифицирован администратором.", "/profile", "system")
        elif action == "close_old_tickets":
            cutoff = (now - timedelta(days=7)).strftime(FMT)
            n = q("SELECT COUNT(*) c FROM tickets WHERE status='open' AND created_at<?", (cutoff,), one=True)["c"]
            ex("UPDATE tickets SET status='closed' WHERE status='open' AND created_at<?", (cutoff,))
        elif action == "resolve_old_reports":
            cutoff = (now - timedelta(days=7)).strftime(FMT)
            n = q("SELECT COUNT(*) c FROM reports WHERE status='open' AND created_at<?", (cutoff,), one=True)["c"]
            ex("UPDATE reports SET status='resolved', resolved_by=?, resolution='Закрыто по таймауту' "
               "WHERE status='open' AND created_at<?", (g.user["id"], cutoff))
        elif action == "prune_notifications":
            cutoff = (now - timedelta(days=30)).strftime(FMT)
            n = q("SELECT COUNT(*) c FROM notifications WHERE is_read=1 AND created_at<?", (cutoff,), one=True)["c"]
            ex("DELETE FROM notifications WHERE is_read=1 AND created_at<?", (cutoff,))
        elif action == "cleanup_word":
            n = len(remove_demo_word())
        elif action == "reset_generated_passwords":
            n = q("SELECT COUNT(*) c FROM users WHERE login LIKE 'client_%' OR login LIKE 'writer_%'", one=True)["c"]
            ex("UPDATE users SET pass_hash=? WHERE login LIKE 'client_%' OR login LIKE 'writer_%'",
               (generate_password_hash(GEN_PASSWORD),))
        else:
            flash("Неизвестное действие.", "error")
            return redirect(url_for("admin_bulk"))
        audit("bulk_action", f"{action} count={n}")
        flash(f"Выполнено: {action}. Затронуто записей: {n}.", "success")
        return redirect(url_for("admin_bulk"))
    stats = {
        "unverified": q("SELECT COUNT(*) c FROM users WHERE role='executor' AND is_verified=0", one=True)["c"],
        "old_tickets": q("SELECT COUNT(*) c FROM tickets WHERE status='open' AND created_at<?",
                         ((datetime.now() - timedelta(days=7)).strftime(FMT),), one=True)["c"],
        "old_reports": q("SELECT COUNT(*) c FROM reports WHERE status='open' AND created_at<?",
                         ((datetime.now() - timedelta(days=7)).strftime(FMT),), one=True)["c"],
        "old_notifications": q("SELECT COUNT(*) c FROM notifications WHERE is_read=1 AND created_at<?",
                               ((datetime.now() - timedelta(days=30)).strftime(FMT),), one=True)["c"],
        "word_rows": sum(demo_word_counts().values()),
        "generated_users": q("SELECT COUNT(*) c FROM users WHERE login LIKE 'client_%' OR login LIKE 'writer_%'",
                             one=True)["c"],
    }
    return render_template("admin_bulk.html", stats=stats)

@app.route("/command")
@login_required
def command_search():
    qs = request.args.get("q", "").strip()
    role = g.user["role"]
    links = [
        {"label": "Заявки", "url": url_for("index"), "icon": "▤", "type": "Раздел"},
        {"label": "Обзор", "url": url_for("overview"), "icon": "◫", "type": "Раздел"},

        {"label": "Авторы", "url": url_for("authors"), "icon": "◉", "type": "Раздел"},
        {"label": "Доска", "url": url_for("board"), "icon": "▥", "type": "Раздел"},
        {"label": "Календарь", "url": url_for("calendar_view"), "icon": "▦", "type": "Раздел"},
        {"label": "Статистика", "url": url_for("stats"), "icon": "◔", "type": "Раздел"},
        {"label": "Финансы", "url": url_for("finance"), "icon": "◍", "type": "Раздел"},
        {"label": "Поддержка", "url": url_for("support"), "icon": "◌", "type": "Раздел"},
        {"label": "Настройки", "url": url_for("user_settings"), "icon": "⚙", "type": "Раздел"},
    ]
    if role == "customer":
        links.insert(1, {"label": "Новая заявка", "url": url_for("order_new"), "icon": "+", "type": "Действие"})
    if role == "executor":
        links += [{"label": "Новая услуга", "url": url_for("service_new"), "icon": "+", "type": "Действие"},
                  {"label": "Тесты", "url": url_for("tests"), "icon": "✓", "type": "Раздел"},
                  {"label": "Фильтры", "url": url_for("searches"), "icon": "⌕", "type": "Раздел"}]
    if role == "admin":
        links += [{"label": "Инструменты", "url": url_for("admin_tools"), "icon": "⚒", "type": "Админ"},
                  {"label": "Массовые действия", "url": url_for("admin_bulk"), "icon": "⚡", "type": "Админ"},
                  {"label": "Очистка данных", "url": url_for("admin_cleanup"), "icon": "⌫", "type": "Админ"}]
    if qs:
        links = [l for l in links if qs.lower() in l["label"].lower()]
    like = f"%{qs}%"
    if role == "customer":
        orders = q("SELECT id,title FROM orders WHERE customer_id=? AND title LIKE ? LIMIT 5", (g.user["id"], like))
    elif role == "executor":
        orders = q("SELECT id,title FROM orders WHERE (executor_id=? OR state='bidding') AND title LIKE ? LIMIT 5",
                   (g.user["id"], like))
    else:
        orders = q("SELECT id,title FROM orders WHERE title LIKE ? LIMIT 5", (like,))
    for o in orders:
        links.append({"label": f"#{o['id']} {o['title']}", "url": order_link(o["id"]), "icon": "▤", "type": "Заявка"})
    for s in q("SELECT id,title FROM services WHERE title LIKE ? LIMIT 5", (like,)):
        links.append({"label": s["title"], "url": url_for("service_detail", sid=s["id"]), "icon": "◈", "type": "Услуга"})
    for u in q("SELECT id,name FROM users WHERE name LIKE ? AND is_public=1 LIMIT 5", (like,)):
        links.append({"label": u["name"], "url": url_for("profile", uid=u["id"]), "icon": "◉", "type": "Пользователь"})
    return jsonify(links[:20])

@app.route("/overview")
@login_required
def overview():
    uid, role = g.user["id"], g.user["role"]
    if role == "customer":
        orders = q("SELECT * FROM orders WHERE customer_id=? ORDER BY id DESC LIMIT 8", (uid,))
        active = q("SELECT COUNT(*) c FROM orders WHERE customer_id=? AND state NOT IN ('completed','cancelled')",
                   (uid,), one=True)["c"]
        done = q("SELECT COUNT(*) c FROM orders WHERE customer_id=? AND state='completed'", (uid,), one=True)["c"]
        money_label, money = "Потрачено", q("SELECT COALESCE(SUM(-amount),0) s FROM transactions WHERE user_id=? AND kind='hold'",
                                            (uid,), one=True)["s"]
    elif role == "executor":
        orders = q("SELECT * FROM orders WHERE executor_id=? ORDER BY id DESC LIMIT 8", (uid,))
        active = q("SELECT COUNT(*) c FROM orders WHERE executor_id=? AND state NOT IN ('completed','cancelled')",
                   (uid,), one=True)["c"]
        done = q("SELECT COUNT(*) c FROM orders WHERE executor_id=? AND state='completed'", (uid,), one=True)["c"]
        money_label, money = "Заработано", earned_of(uid)
    else:
        orders = q("SELECT * FROM orders ORDER BY id DESC LIMIT 8")
        active = q("SELECT COUNT(*) c FROM orders WHERE state NOT IN ('completed','cancelled')", one=True)["c"]
        done = q("SELECT COUNT(*) c FROM orders WHERE state='completed'", one=True)["c"]
        money_label, money = "Выплачено", q("SELECT COALESCE(SUM(amount),0) s FROM transactions WHERE kind IN ('payout','milestone')",
                                            one=True)["s"]
    today = date.today().isoformat()
    week = (date.today() + timedelta(days=7)).isoformat()
    deadlines = q("SELECT * FROM orders WHERE state IN ('assigned','in_progress','executor_review','admin_review','customer_review','revision') "
                  "AND promised_date BETWEEN ? AND ? ORDER BY promised_date LIMIT 8", (today, week))
    events = q("""SELECT e.*, u.name AS actor, o.title AS order_title FROM events e
                  LEFT JOIN users u ON u.id=e.user_id JOIN orders o ON o.id=e.order_id
                  ORDER BY e.id DESC LIMIT 10""")
    notifs = q("SELECT * FROM notifications WHERE user_id=? ORDER BY id DESC LIMIT 6", (uid,))
    top = q("""SELECT u.id,u.name,u.is_verified,AVG(r.stars) rating,COUNT(r.id) cnt
               FROM users u LEFT JOIN reviews r ON r.target_id=u.id
               WHERE u.role='executor' AND u.is_blocked=0
               GROUP BY u.id ORDER BY rating DESC, cnt DESC LIMIT 5""")
    rating, cnt = rating_of(uid)
    return render_template("overview.html", orders=orders, active=active, done=done,
                           money_label=money_label, money=money, deadlines=deadlines,
                           events=events, notifs=notifs, top=top, rating=rating, cnt=cnt,
                           counts=table_counts())

@app.route("/notifications/digest")
@login_required
def notifications_digest():
    rows = q("SELECT * FROM notifications WHERE user_id=? ORDER BY id DESC LIMIT 300", (g.user["id"],))
    groups = {}
    for r in rows:
        groups.setdefault(r["created_at"][:10], []).append(r)
    return render_template("notifications_digest.html", groups=groups)

@app.route("/order/<int:oid>/risk")
@login_required
def order_risk(oid):
    o = get_order(oid)
    if not can_view(o, g.user):
        return jsonify(error="forbidden"), 403
    risk = 0
    reasons = []
    if is_overdue(o):
        risk += 30; reasons.append("просрочка")
    if o["state"] == "disputed":
        risk += 40; reasons.append("открыт спор")
    if o["state"] == "revision":
        risk += 20; reasons.append("на правке")
    if o["revisions_left"] == 0:
        risk += 15; reasons.append("правки исчерпаны")
    if o["urgent"]:
        risk += 10; reasons.append("срочная заявка")
    if o["price"] and (o["paid_amount"] or 0) == 0 and o["state"] in WORK_STATES:
        risk += 10; reasons.append("нет выплат по этапам")
    pending = q("SELECT COUNT(*) c FROM milestones WHERE order_id=? AND status='submitted'", (oid,), one=True)["c"]
    if pending:
        risk += 10; reasons.append("этапы ждут приёмки")
    risk = min(100, risk)
    level = "низкий" if risk < 40 else "средний" if risk < 70 else "высокий"
    return jsonify(risk=risk, level=level, reasons=reasons)

# ============================== ШАБЛОНЫ =====================================
T = {}
T["macros.html"] = """
{% macro avatar(u, size=40) %}
{% if u.avatar %}
<img src="{{ url_for('serve_avatar', filename=u.avatar) }}" class="avatar-img" style="width:{{size}}px;height:{{size}}px;border-radius:50%;object-fit:cover;" alt="{{ u.name }}">
{% else %}
<span class="avatar" style="width:{{size}}px;height:{{size}}px;font-size:{{(size*0.4)|int}}px;background:hsl({{ (u.id * 47) % 360 }} 44% 40%)">{{ u.name[:1]|upper }}</span>
{% endif %}
{% endmacro %}
{% macro badge(state, sm=False) %}<span class="pill st-{{ state }} {{ 'sm' if sm }}"><i class="dot"></i>{{ STATES[state].label }}</span>{% endmacro %}
{% macro kpi(label, value, sub=None, tone='pri') %}
<div class="kpi kpi-{{ tone }}"><div class="kpi-label">{{ label }}</div><div class="kpi-value num">{{ value }}</div>{% if sub %}<div class="kpi-sub">{{ sub }}</div>{% endif %}</div>
{% endmacro %}
{% macro empty(icon, text, btn=None, url=None) %}
<div class="empty"><div class="empty-icon">{{ icon }}</div><p>{{ text }}</p>{% if btn %}<a class="btn btn-primary" href="{{ url }}">{{ btn }}</a>{% endif %}</div>
{% endmacro %}
{% macro tagchips(o) %}{% for t in o.tags|tags %}<a class="chip" href="{{ url_for('index', q=t) }}">{{ t }}</a>{% endfor %}{% endmacro %}
{% macro vbadge(u) %}{% if u.is_verified %}<span class="verified" title="Верифицирован">✓</span>{% endif %}{% endmacro %}
{% macro order_row(o, invited=None) %}
<a class="row-link" href="{{ url_for('order_detail', oid=o.id) }}">
<div class="row-main">
<div class="row-title"><span class="row-id num">#{{ o.id }}</span> {{ o.title }}</div>
<div class="row-meta">{{ o.work_type }}{% if o.subject %} · {{ o.subject }}{% endif %} · {{ o.customer_name }}{% if o.executor_name %} → {{ o.executor_name }}{% endif %}</div>
<div class="row-tags">{{ tagchips(o) }}</div>
</div>
<div class="row-side">
<div class="row-flags">
{% if is_boosted(o) %}<span class="flag flag-boost">Продвигается</span>{% endif %}
{% if invited and o.id in invited %}<span class="flag flag-inv">Приглашение</span>{% endif %}
{% if o.urgent %}<span class="flag flag-urgent">Срочно</span>{% endif %}
{% if is_overdue(o) %}<span class="flag flag-late">Просрочка</span>{% endif %}
</div>
{{ badge(o.state, True) }}
<div class="row-money num">{{ o.price|money if o.price else o.budget|money }}</div>
<div class="row-date num">{{ o.deadline or '—' }}</div>
</div>
</a>
{% endmacro %}
{% macro svc_card(s, own=False) %}
<div class="svc">
<div class="svc-head"><div class="svc-title">{{ s.title }}</div><span class="pill st-bidding sm">{{ s.work_type }}</span></div>
<p class="svc-desc">{{ s.description[:160] }}{% if s.description|length > 160 %}…{% endif %}</p>
<div class="svc-meta"><span class="num">{{ s.price|money }}</span><span class="num">{{ s.days }} дн.</span>
{% if s.executor_name %}<span><a href="{{ url_for('profile', uid=s.executor_id) }}">{{ s.executor_name }}</a> {{ vbadge(s) }}</span>{% endif %}</div>
<div class="svc-actions">
<a class="btn btn-sm btn-ghost" href="{{ url_for('service_detail', sid=s.id) }}">Подробнее</a>
{% if own %}<a class="btn btn-sm btn-ghost" href="{{ url_for('service_edit', sid=s.id) }}">Изменить</a>
<form method="post" action="{{ url_for('service_toggle', sid=s.id) }}">{{ csrf() }}
<button class="btn btn-sm {{ 'btn-danger' if s.active else 'btn-ok' }}">{{ 'Скрыть' if s.active else 'Показать' }}</button></form>
<form method="post" action="{{ url_for('service_delete', sid=s.id) }}" data-confirm="Удалить услугу?">{{ csrf() }}
<button class="btn btn-sm btn-danger">Удалить</button></form>{% endif %}</div>
</div>
{% endmacro %}
{% macro pager(page, pages) %}{% if pages > 1 %}
<nav class="pager">
{% if page > 1 %}<a class="btn btn-sm btn-ghost" href="{{ page_url(page - 1) }}">← Назад</a>{% endif %}
<span class="pager-info num">{{ page }} / {{ pages }}</span>
{% if page < pages %}<a class="btn btn-sm btn-ghost" href="{{ page_url(page + 1) }}">Вперёд →</a>{% endif %}</nav>
{% endif %}{% endmacro %}
{% macro stepper(o) %}
{% set steps = ['Ставки','Назначен','В работе','Проверки','Приёмка','Готово'] %}
{% set idx = STATE_STEP[o.state] %}
<ol class="timeline">{% for label in steps %}
<li class="tl-step {{ 'done' if loop.index0 < idx else ('active' if loop.index0 == idx else '') }}">
<span class="tl-dot">{{ '✓' if loop.index0 < idx else loop.index }}</span><span class="tl-label">{{ label }}</span></li>
{% endfor %}</ol>
{% if o.state == 'cancelled' %}<div class="alert alert-danger">Заявка отменена. {{ STATES[o.state].hint }}</div>
{% elif o.state == 'disputed' %}<div class="alert alert-danger">Открыт спор. Авто-приёмка остановлена, решение за администратором.</div>
{% elif o.state == 'revision' %}<div class="alert alert-warn">Работа на правке. Осталось правок: {{ o.revisions_left }}.</div>
{% elif o.state == 'admin_review' %}<div class="alert alert-info">Контроль качества администратором.</div>{% endif %}
{% endmacro %}
{% macro bars(series, color='#2563eb') %}
{% set mx = (series|map(attribute=1)|max) or 1 %}
<svg class="chart" viewBox="0 0 {{ series|length * 26 }} 120" preserveAspectRatio="none" role="img" aria-label="График">
{% for d, v in series %}<rect x="{{ loop.index0 * 26 + 4 }}" y="{{ 100 - (v / mx * 86) }}" width="18"
height="{{ (v / mx * 86) or 1.5 }}" rx="3" fill="{{ color }}" opacity="{{ 0.45 + 0.55 * (v / mx) }}"><title>{{ d }}: {{ v }}</title></rect>
<text x="{{ loop.index0 * 26 + 13 }}" y="116" font-size="8" text-anchor="middle" fill="currentColor">{{ d[8:] }}</text>
{% endfor %}</svg>
{% endmacro %}
{% macro donut(parts, grad) %}
<div class="donut-wrap"><div class="donut" style="background:{{ grad }}"></div><div class="donut-legend">
{% for label, v, c in parts %}<div class="legend-row"><span><i class="legend-dot" style="background:{{ c }}"></i>{{ label }}</span><b class="num">{{ v }}</b></div>
{% else %}<p class="muted">Нет данных.</p>{% endfor %}</div></div>
{% endmacro %}
{% macro review_block(r, can_reply=False) %}
<div class="review">
<div class="review-head"><b>{{ r.author_name }}</b><span class="muted">{{ ROLES[r.author_role] }}</span>
<span class="stars">{{ r.stars|stars }}</span><span class="muted num">{{ r.created_at|dt }}</span></div>
<p>{{ r.comment }}</p>
{% if r.reply %}<div class="review-reply"><b>Ответ:</b> {{ r.reply }}</div>{% endif %}
{% if can_reply and not r.reply %}
<form method="post" action="{{ url_for('review_reply', rid=r.id) }}" class="inline-form">{{ csrf() }}
<input name="text" placeholder="Ответить на отзыв" required><button class="btn btn-sm btn-ghost">Ответить</button></form>{% endif %}
</div>
{% endmacro %}
{% macro report_btn(type, id) %}
<form method="post" action="{{ url_for('report') }}" class="report-form">{{ csrf() }}
<input type="hidden" name="target_type" value="{{ type }}"><input type="hidden" name="target_id" value="{{ id }}">
<input name="reason" placeholder="Причина жалобы" required><button class="btn btn-sm btn-danger">Пожаловаться</button></form>
{% endmacro %}
"""
T["base.html"] = """
{% import "macros.html" as m with context %}
<!doctype html><html lang="ru"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<meta name="csrf-token" content="{{ csrf_token() }}">
<!-- SEO Meta Tags -->
<meta name="description" content="{% block meta_description %}StudWorks — платформа для заказа студенческих работ: курсовые, дипломы, рефераты, задачи. Профессиональные авторы, гарантия качества, безопасная оплата.{% endblock %}">
<meta name="keywords" content="{% block meta_keywords %}курсовая работа, диплом, реферат, студенческие работы, помощь студентам, заказ курсовой, автор курсовых, дипломная работа{% endblock %}">
<meta name="author" content="StudWorks">
<meta name="robots" content="{% block meta_robots %}index, follow{% endblock %}">
<link rel="canonical" href="{% block canonical_url %}{{ request.url }}{% endblock %}">
<!-- Open Graph / Facebook -->
<meta property="og:type" content="{% block og_type %}website{% endblock %}">
<meta property="og:url" content="{{ request.url }}">
<meta property="og:title" content="{% block og_title %}StudWorks — Студенческие работы на заказ{% endblock %}">
<meta property="og:description" content="{% block og_description %}Платформа для заказа студенческих работ: курсовые, дипломы, рефераты. Профессиональные авторы, безопасная оплата.{% endblock %}">
<meta property="og:image" content="{% block og_image %}{{ url_for('static', filename='og-image.png', _external=True) }}{% endblock %}">
<meta property="og:site_name" content="StudWorks">
<meta property="og:locale" content="ru_RU">
<!-- Twitter Card -->
<meta name="twitter:card" content="summary_large_image">
<meta name="twitter:title" content="{% block twitter_title %}StudWorks — Студенческие работы на заказ{% endblock %}">
<meta name="twitter:description" content="{% block twitter_description %}Платформа для заказа студенческих работ: курсовые, дипломы, рефераты.{% endblock %}">
<meta name="twitter:image" content="{{ url_for('static', filename='og-image.png', _external=True) }}">
<!-- Additional SEO -->
<meta name="google-site-verification" content="{% block google_verification %}{% endblock %}">
<meta name="yandex-verification" content="{% block yandex_verification %}{% endblock %}">
<title>{% block title %}StudWorks{% endblock %}</title>
<link rel="icon" href="{{ url_for('favicon') }}">
<script>try{document.documentElement.dataset.theme=localStorage.getItem('theme')||'{{ g.user.theme if g.user else '' }}'||'light'}catch(e){}</script>
<style>
:root{
--bg:#f3f5f9;--surface:#ffffff;--surface-2:#f8fafc;--surface-3:#eef2f7;
--ink:#0e1a2b;--ink-2:#31405a;--muted:#63748d;--line:#e3e8f0;--line-2:#c9d3e2;
--pri:#2563eb;--pri-strong:#1d4ed8;--pri-soft:#eef4ff;
--teal:#0d9488;--teal-soft:#e4f5f2;--amber:#c2740a;--amber-soft:#fdf3e2;
--red:#dc2626;--red-soft:#fdeceb;--violet:#7c3aed;--violet-soft:#f2ecfd;
--pink:#db2777;--cyan:#0891b2;--lime:#65a30d;
--nav:#0b1526;--nav-2:#101d33;--nav-ink:#ccd7e8;--nav-muted:#7e8ea8;
--radius:14px;--radius-sm:9px;--shadow:0 1px 2px rgba(14,26,43,.05),0 6px 20px rgba(14,26,43,.05);
--shadow-lg:0 18px 52px rgba(14,26,43,.16);--sidebar:280px;--topbar:70px;
--font:-apple-system,BlinkMacSystemFont,"Segoe UI",Roboto,"Helvetica Neue",Arial,sans-serif}
[data-theme=dark]{--bg:#080f1c;--surface:#101a2c;--surface-2:#15213a;--surface-3:#1b2a45;
--ink:#e9eff8;--ink-2:#c5d1e4;--muted:#93a4c0;--line:#22314e;--line-2:#2f4166;
--pri:#6b9bff;--pri-strong:#8ab0ff;--pri-soft:#17263f;
--teal:#2dd4bf;--teal-soft:#10312d;--amber:#fbbf24;--amber-soft:#33270e;
--red:#f87171;--red-soft:#3a1a1b;--violet:#a78bfa;--violet-soft:#241d3d;
--nav:#060c17;--nav-2:#0c1526;--nav-ink:#ccd7e8;--nav-muted:#6d7f9c;
--shadow:0 1px 2px rgba(0,0,0,.32),0 8px 24px rgba(0,0,0,.32);--shadow-lg:0 20px 56px rgba(0,0,0,.55)}
*{box-sizing:border-box}
html{scroll-behavior:smooth;scroll-padding-top:calc(var(--topbar) + 20px);font-size:16px}
body{margin:0;font:16px/1.6 var(--font);background:var(--bg);color:var(--ink);-webkit-font-smoothing:antialiased}
.num{font-variant-numeric:tabular-nums}
a{color:var(--pri);text-decoration:none}a:hover{text-decoration:underline}
h1,h2,h3,h4{margin:0;font-weight:680;letter-spacing:-.02em;color:var(--ink);line-height:1.25}
h1{font-size:29px}h2{font-size:20px}h3{font-size:17px}
p{margin:0 0 12px}
.muted{color:var(--muted);font-size:14.5px}
.skip{position:absolute;left:-9999px;top:0;background:var(--pri);color:#fff;padding:10px 16px;border-radius:0 0 8px 0;z-index:400}
.skip:focus{left:0}
::selection{background:var(--pri);color:#fff}
*{scrollbar-width:thin;scrollbar-color:var(--line-2) transparent}
::-webkit-scrollbar{width:12px;height:12px}
::-webkit-scrollbar-track{background:transparent}
::-webkit-scrollbar-thumb{background:var(--line-2);border-radius:9px;border:3px solid var(--bg)}
::-webkit-scrollbar-thumb:hover{background:var(--muted)}
:focus-visible{outline:2px solid var(--pri);outline-offset:2px;border-radius:5px}
.app{display:flex;min-height:100vh}
.sidebar{position:fixed;inset:0 auto 0 0;width:var(--sidebar);background:linear-gradient(180deg,var(--nav) 0%,var(--nav-2) 100%);
color:var(--nav-ink);display:flex;flex-direction:column;z-index:60;border-right:1px solid rgba(255,255,255,.05)}
.brand{display:flex;align-items:center;gap:12px;padding:18px 20px;height:var(--topbar);border-bottom:1px solid rgba(255,255,255,.06);text-decoration:none}
.brand-mark{width:36px;height:36px;border-radius:10px;background:linear-gradient(135deg,var(--pri),var(--violet));display:grid;place-items:center;font-size:18px;color:#fff;flex:none}
.brand-name{font-weight:750;font-size:18px;color:#fff;letter-spacing:-.015em}
.brand-env{font-size:11.5px;color:var(--nav-muted);text-transform:uppercase;letter-spacing:.09em}
.nav{flex:1;overflow-y:auto;padding:12px 12px 18px}
.nav::-webkit-scrollbar-thumb{background:#2b3c5c;border-color:var(--nav)}
.nav-group{margin-top:16px}
.nav-label{font-size:11.5px;text-transform:uppercase;letter-spacing:.11em;color:var(--nav-muted);padding:0 12px 7px;font-weight:650}
.nav a{display:flex;align-items:center;gap:11px;padding:10px 12px;border-radius:9px;color:var(--nav-ink);font-size:15.5px;font-weight:520;text-decoration:none;margin-bottom:2px;transition:background .13s,color .13s}
.nav a:hover{background:rgba(255,255,255,.07);color:#fff;text-decoration:none}
.nav a.active{background:linear-gradient(90deg,rgba(37,99,235,.32),rgba(37,99,235,.08));color:#fff;box-shadow:inset 3px 0 0 var(--pri)}
.nav-ico{width:20px;text-align:center;font-size:15px;opacity:.88;flex:none}
.nav-badge{margin-left:auto;background:var(--red);color:#fff;font-size:12px;font-weight:700;padding:2px 8px;border-radius:11px;min-width:22px;text-align:center}
.nav-badge.soft{background:rgba(255,255,255,.13);color:var(--nav-ink)}
.side-foot{padding:14px;border-top:1px solid rgba(255,255,255,.06)}
.side-user{display:flex;align-items:center;gap:11px;padding:10px;border-radius:11px;background:rgba(255,255,255,.05);text-decoration:none;color:inherit}
.side-user:hover{background:rgba(255,255,255,.09);text-decoration:none}
.side-user b{display:block;font-size:15px;color:#fff;font-weight:640;line-height:1.25}
.side-user span{font-size:12.5px;color:var(--nav-muted)}
.side-bal{margin-top:9px;display:flex;justify-content:space-between;font-size:13px;color:var(--nav-muted);padding:0 5px}
.side-bal b{color:#fff;font-weight:640}
.main{flex:1;margin-left:var(--sidebar);min-width:0;display:flex;flex-direction:column}
.topbar{position:sticky;top:0;height:var(--topbar);background:color-mix(in srgb,var(--surface) 90%,transparent);
backdrop-filter:blur(14px);border-bottom:1px solid var(--line);display:flex;align-items:center;gap:14px;padding:0 26px;z-index:50}
.burger{display:none;background:none;border:1px solid var(--line);border-radius:9px;width:40px;height:40px;cursor:pointer;color:var(--ink);font-size:17px}
.crumbs{font-size:14.5px;color:var(--muted);display:flex;gap:7px;align-items:center;min-width:0;overflow:hidden;white-space:nowrap;text-overflow:ellipsis}
.crumbs a{color:var(--muted)}.crumbs a:hover{color:var(--pri)}
.topbar-right{margin-left:auto;display:flex;align-items:center;gap:9px}
.cmd-hint{display:flex;align-items:center;gap:10px;border:1px solid var(--line);background:var(--surface-2);border-radius:9px;padding:8px 12px;color:var(--muted);font-size:14.5px;cursor:pointer;min-width:230px}
.cmd-hint:hover{border-color:var(--line-2);color:var(--ink-2)}
.cmd-hint kbd{margin-left:auto;font:650 12px var(--font);background:var(--surface);border:1px solid var(--line);border-radius:6px;padding:2px 6px;color:var(--muted)}
.icon-btn{position:relative;background:var(--surface);border:1px solid var(--line);border-radius:9px;width:40px;height:40px;display:grid;place-items:center;cursor:pointer;color:var(--ink-2);font-size:16px;text-decoration:none;transition:.13s}
.icon-btn:hover{border-color:var(--line-2);background:var(--surface-2);color:var(--ink);text-decoration:none}
.dot-badge{position:absolute;top:-6px;right:-6px;background:var(--red);color:#fff;font-size:11.5px;font-weight:700;border-radius:10px;padding:1px 6px;min-width:18px;text-align:center;border:2px solid var(--surface)}
.content{padding:26px;max-width:1380px;width:100%;margin:0 auto;animation:rise .34s ease both}
@keyframes rise{from{opacity:0;transform:translateY(7px)}to{opacity:1;transform:none}}
.announce{background:var(--amber-soft);color:var(--amber);border-bottom:1px solid color-mix(in srgb,var(--amber) 26%,var(--line));padding:10px 26px;font-size:15px;text-align:center}
.card{background:var(--surface);border:1px solid var(--line);border-radius:var(--radius);padding:22px;margin-bottom:18px;box-shadow:var(--shadow)}
.card-head{display:flex;align-items:center;justify-content:space-between;gap:14px;margin-bottom:16px}
.card-tight{padding:18px}
.page-head{display:flex;align-items:flex-start;justify-content:space-between;gap:18px;margin-bottom:22px;flex-wrap:wrap}
.page-sub{color:var(--muted);font-size:15.5px;margin:6px 0 0}
.page-actions{display:flex;gap:9px;flex-wrap:wrap}
.btn{display:inline-flex;align-items:center;justify-content:center;gap:8px;border:1px solid transparent;border-radius:9px;
padding:10px 18px;font:620 15px var(--font);cursor:pointer;text-decoration:none;transition:.14s;white-space:nowrap;line-height:1.35}
.btn:hover{text-decoration:none;transform:translateY(-1px)}
.btn:active{transform:none}
.btn-primary{background:var(--pri);color:#fff;box-shadow:0 1px 3px rgba(37,99,235,.32)}
.btn-primary:hover{background:var(--pri-strong);color:#fff}
.btn-ghost{background:var(--surface);border-color:var(--line);color:var(--ink-2)}
.btn-ghost:hover{border-color:var(--line-2);background:var(--surface-2);color:var(--ink)}
.btn-ok{background:var(--teal);color:#fff}.btn-ok:hover{filter:brightness(1.07);color:#fff}
.btn-danger{background:var(--red);color:#fff}.btn-danger:hover{filter:brightness(1.07);color:#fff}
.btn-soft{background:var(--pri-soft);color:var(--pri);border-color:transparent}
.btn-sm{padding:7px 13px;font-size:14px;border-radius:8px}
.btn-block{display:flex;width:100%;margin-bottom:9px}
.btn[disabled]{opacity:.5;pointer-events:none}
input,select,textarea{width:100%;padding:11px 13px;border:1px solid var(--line);border-radius:9px;font:16px var(--font);
background:var(--surface);color:var(--ink);margin:5px 0 14px;transition:.13s}
input:hover,select:hover,textarea:hover{border-color:var(--line-2)}
input:focus,select:focus,textarea:focus{outline:none;border-color:var(--pri);box-shadow:0 0 0 3px color-mix(in srgb,var(--pri) 17%,transparent)}
input[type=checkbox],input[type=radio]{width:auto;margin:0 9px 0 0;accent-color:var(--pri);transform:scale(1.15)}
input[type=range]{padding:0;border:0;background:none;box-shadow:none;accent-color:var(--pri)}
input[type=file]{padding:9px;font-size:14.5px;background:var(--surface-2)}
label{display:block;font-size:14px;font-weight:620;color:var(--ink-2);margin-bottom:3px}
.field{margin-bottom:14px}
.field-hint{font-size:13.5px;color:var(--muted);margin-top:-9px;margin-bottom:12px}
.checkline{display:flex;align-items:center;font-weight:520;font-size:15.5px;color:var(--ink-2);margin:9px 0;cursor:pointer}
.form-grid{display:grid;grid-template-columns:1fr 1fr;gap:0 16px}
@media(max-width:640px){.form-grid{grid-template-columns:1fr}}
.pill{display:inline-flex;align-items:center;gap:7px;padding:4px 12px;border-radius:22px;font-size:13.5px;font-weight:640;
background:var(--surface-3);color:var(--ink-2);border:1px solid transparent;white-space:nowrap}
.pill .dot{width:7px;height:7px;border-radius:50%;background:currentColor;flex:none}
.pill.sm{font-size:12.5px;padding:3px 10px}
.st-bidding{background:var(--pri-soft);color:var(--pri)}
.st-assigned{background:var(--violet-soft);color:var(--violet)}
.st-in_progress{background:var(--amber-soft);color:var(--amber)}
.st-executor_review{background:var(--teal-soft);color:var(--teal)}
.st-admin_review{background:var(--violet-soft);color:var(--violet)}
.st-customer_review{background:var(--amber-soft);color:var(--amber)}
.st-revision{background:#fce7f3;color:var(--pink)}
[data-theme=dark] .st-revision{background:#3a1729}
.st-disputed{background:var(--red-soft);color:var(--red)}
.st-completed{background:var(--teal-soft);color:var(--teal)}
.st-cancelled{background:var(--surface-3);color:var(--muted)}
.st-pending{background:#e0e7ff;color:var(--violet)}
.chip{display:inline-block;background:var(--surface-3);color:var(--ink-2);border-radius:7px;padding:2px 9px;font-size:13.5px;margin:0 5px 5px 0;text-decoration:none}
.chip:hover{background:var(--pri-soft);color:var(--pri);text-decoration:none}
.flag{font-size:11.5px;font-weight:720;padding:3px 8px;border-radius:6px;text-transform:uppercase;letter-spacing:.04em}
.flag-boost{background:var(--amber-soft);color:var(--amber)}
.flag-inv{background:var(--violet-soft);color:var(--violet)}
.flag-urgent{background:var(--red-soft);color:var(--red)}
.flag-late{background:var(--red);color:#fff}
.verified{display:inline-grid;place-items:center;width:17px;height:17px;border-radius:50%;background:var(--teal);color:#fff;font-size:10px;font-weight:750;vertical-align:middle}
.alert{border-radius:11px;padding:13px 16px;font-size:15.5px;margin:0 0 16px;border:1px solid transparent;display:flex;gap:11px;align-items:flex-start}
.alert-info{background:var(--pri-soft);color:var(--pri);border-color:color-mix(in srgb,var(--pri) 22%,transparent)}
.alert-warn{background:var(--amber-soft);color:var(--amber);border-color:color-mix(in srgb,var(--amber) 26%,transparent)}
.alert-danger{background:var(--red-soft);color:var(--red);border-color:color-mix(in srgb,var(--red) 24%,transparent)}
.alert-ok{background:var(--teal-soft);color:var(--teal);border-color:color-mix(in srgb,var(--teal) 24%,transparent)}
.kpi-grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(200px,1fr));gap:14px;margin-bottom:22px}
.kpi{background:var(--surface);border:1px solid var(--line);border-radius:var(--radius);padding:18px 20px;box-shadow:var(--shadow);position:relative;overflow:hidden}
.kpi::before{content:"";position:absolute;inset:0 auto 0 0;width:4px;background:var(--pri)}
.kpi-teal::before{background:var(--teal)}.kpi-amber::before{background:var(--amber)}
.kpi-violet::before{background:var(--violet)}.kpi-red::before{background:var(--red)}
.kpi-label{font-size:13px;color:var(--muted);text-transform:uppercase;letter-spacing:.06em;font-weight:650}
.kpi-value{font-size:29px;font-weight:730;letter-spacing:-.025em;margin-top:7px;line-height:1.15}
.kpi-sub{font-size:13.5px;color:var(--muted);margin-top:4px}
.grid{display:grid;grid-template-columns:minmax(0,2fr) minmax(0,1fr);gap:18px;align-items:start}
.grid-eq{display:grid;grid-template-columns:1fr 1fr;gap:18px;align-items:start}
@media(max-width:1040px){.grid,.grid-eq{grid-template-columns:1fr}}
.sticky{position:sticky;top:calc(var(--topbar) + 22px)}
table{width:100%;border-collapse:collapse;font-size:15.5px}
thead th{text-align:left;font-size:12.5px;text-transform:uppercase;letter-spacing:.06em;color:var(--muted);font-weight:650;
padding:11px 12px;border-bottom:1px solid var(--line);background:var(--surface-2);position:sticky;top:0}
tbody td{padding:13px 12px;border-bottom:1px solid var(--line);vertical-align:middle}
tbody tr:last-child td{border-bottom:0}
tbody tr:hover{background:var(--surface-2)}
.table-wrap{overflow:auto;border:1px solid var(--line);border-radius:11px;max-height:72vh}
.table-wrap table{min-width:560px}
.row-link{display:flex;gap:16px;justify-content:space-between;align-items:center;background:var(--surface);border:1px solid var(--line);
border-radius:12px;padding:16px 18px;margin-bottom:10px;color:inherit;text-decoration:none;transition:.14s;box-shadow:var(--shadow)}
.row-link:hover{border-color:var(--pri);text-decoration:none;transform:translateY(-1px);box-shadow:0 6px 22px rgba(37,99,235,.11)}
.row-main{min-width:0;flex:1}
.row-title{font-weight:640;font-size:17px;display:flex;gap:9px;align-items:baseline;line-height:1.35}
.row-id{color:var(--muted);font-size:14px;font-weight:640}
.row-meta{font-size:14.5px;color:var(--muted);margin-top:4px}
.row-tags{margin-top:7px}
.row-side{text-align:right;display:flex;flex-direction:column;align-items:flex-end;gap:6px;flex:none}
.row-flags{display:flex;gap:5px;flex-wrap:wrap;justify-content:flex-end}
.row-money{font-weight:720;font-size:17px}
.row-date{font-size:13.5px;color:var(--muted)}
@media(max-width:640px){.row-link{flex-direction:column;align-items:flex-start}.row-side{align-items:flex-start;text-align:left}}
.orders-grid{display:grid;grid-template-columns:repeat(auto-fill,minmax(300px,1fr));gap:16px;margin-top:12px}
.order-card{display:flex;flex-direction:column;background:var(--surface);border:1px solid var(--line);border-radius:14px;overflow:hidden;transition:.14s;box-shadow:var(--shadow);text-decoration:none;color:inherit}
.order-card:hover{border-color:var(--pri);transform:translateY(-2px);box-shadow:0 8px 26px rgba(37,99,235,.14)}
.order-head{padding:14px 16px;border-bottom:1px solid var(--line);background:var(--surface-2)}
.order-id{color:var(--muted);font-weight:700;font-size:13.5px}
.order-title{font-weight:640;font-size:16px;margin-left:9px}
.order-meta{display:flex;flex-wrap:wrap;gap:8px;margin-top:8px;font-size:13.5px;color:var(--muted)}
.order-type,.order-executor{color:var(--ink-2);font-weight:600}
.order-header-info{display:flex;gap:8px;flex-wrap:wrap;margin-bottom:10px;font-size:14px}
.order-body{padding:12px 16px;flex:1}
.order-stats{display:grid;grid-template-columns:1fr 1fr;gap:8px;margin-bottom:10px}
.stat-item{display:flex;flex-direction:column;gap:3px;font-size:13px}
.stat-label{color:var(--muted)}
.stat-value{font-weight:640}
.order-desc{font-size:14px;color:var(--muted);line-height:1.5;margin-top:8px}
.order-footer{display:flex;justify-content:space-between;align-items:center;padding:10px 16px;background:var(--surface-2);border-top:1px solid var(--line)}
.order-status-bar,.order-actions{display:flex;gap:6px;align-items:center}
.order-state{margin-left:auto}
@media(max-width:480px){.order-card{max-width:100%}}
.filters{display:flex;gap:12px;flex-wrap:wrap;align-items:flex-end}
.filters>div{flex:1;min-width:150px}
.filters input,.filters select{margin-bottom:0}
.pager{display:flex;gap:12px;align-items:center;justify-content:center;margin:20px 0}
.pager-info{font-size:14.5px;color:var(--muted)}
.empty{text-align:center;padding:48px 18px;color:var(--muted);font-size:16px}
.empty-icon{font-size:38px;margin-bottom:12px;opacity:.6}
.avatar{display:inline-grid;place-items:center;border-radius:50%;color:#fff;font-weight:720;flex:none;letter-spacing:0}
.avatar-img{border:2px solid var(--line);display:inline-block;vertical-align:middle;}
.online-dot{width:9px;height:9px;border-radius:50%;background:var(--teal);display:inline-block;margin-left:7px;box-shadow:0 0 0 2px var(--surface)}
.stars{color:var(--amber);letter-spacing:2px;font-size:15px}
.kv{display:flex;justify-content:space-between;gap:14px;padding:9px 0;font-size:15.5px;border-bottom:1px solid var(--line)}
.kv:last-child{border-bottom:0}
.kv span:first-child{color:var(--muted)}
.kv b{font-weight:640}
.plus{color:var(--teal);font-weight:640}.minus{color:var(--red);font-weight:640}
.timeline{display:flex;list-style:none;margin:0 0 20px;padding:0;overflow-x:auto}
.tl-step{flex:1;min-width:110px;text-align:center;position:relative;padding-top:32px}
.tl-step::before{content:"";position:absolute;top:13px;left:0;right:0;height:2px;background:var(--line)}
.tl-step:first-child::before{left:50%}.tl-step:last-child::before{right:50%}
.tl-step.done::before,.tl-step.active::before{background:var(--teal)}
.tl-dot{position:absolute;top:0;left:50%;transform:translateX(-50%);width:28px;height:28px;border-radius:50%;
background:var(--surface);border:2px solid var(--line);display:grid;place-items:center;font-size:13px;font-weight:720;color:var(--muted);z-index:1}
.tl-step.done .tl-dot{background:var(--teal);border-color:var(--teal);color:#fff}
.tl-step.active .tl-dot{background:var(--pri);border-color:var(--pri);color:#fff;box-shadow:0 0 0 5px color-mix(in srgb,var(--pri) 18%,transparent)}
.tl-label{font-size:13.5px;color:var(--muted);font-weight:520}
.tl-step.active .tl-label{color:var(--pri);font-weight:640}
.tl-step.done .tl-label{color:var(--ink-2)}
.tabs{display:flex;gap:3px;border-bottom:1px solid var(--line);margin-bottom:20px;overflow-x:auto}
.tabs button{background:none;border:0;padding:12px 16px;font:620 15.5px var(--font);color:var(--muted);cursor:pointer;
border-bottom:2px solid transparent;margin-bottom:-1px;white-space:nowrap;transition:.13s}
.tabs button:hover{color:var(--ink)}
.tabs button.active{color:var(--pri);border-color:var(--pri)}
.tabpane{display:none;animation:rise .22s ease both}.tabpane.active{display:block}
.msg{border:1px solid var(--line);border-radius:11px;padding:11px 14px;margin-bottom:10px;background:var(--surface-2);max-width:84%}
.msg.mine{margin-left:auto;background:var(--pri-soft);border-color:color-mix(in srgb,var(--pri) 24%,transparent)}
.msg .who{font-size:13.5px;font-weight:720;color:var(--ink-2)}
.msg .when{font-size:12.5px;color:var(--muted)}
.msg div:last-child{margin-top:4px;font-size:15.5px}
.review{border:1px solid var(--line);border-radius:11px;padding:14px;margin-bottom:12px;background:var(--surface-2)}
.review-head{display:flex;gap:10px;align-items:center;flex-wrap:wrap;margin-bottom:7px;font-size:15px}
.review p{margin:0;font-size:15.5px}
.review-reply{margin-top:10px;padding:10px 13px;border-left:3px solid var(--pri);background:var(--surface);border-radius:0 9px 9px 0;font-size:15px}
.inline-form{display:flex;gap:9px;margin-top:10px}.inline-form input{margin:0}
.event{display:flex;gap:14px;padding:11px 0;border-bottom:1px solid var(--line);font-size:15.5px}
.event:last-child{border-bottom:0}
.event .when{color:var(--muted);font-size:13.5px;white-space:nowrap;min-width:110px}
.file{display:flex;justify-content:space-between;gap:14px;padding:11px 0;border-bottom:1px solid var(--line);font-size:15.5px;flex-wrap:wrap;align-items:center}
.file:last-of-type{border-bottom:0}
.thumb{max-width:130px;max-height:94px;border-radius:8px;border:1px solid var(--line);display:block;margin-top:6px}
.actions form{margin-bottom:14px;padding-bottom:14px;border-bottom:1px solid var(--line)}
.actions form:last-child{border-bottom:0;margin-bottom:0;padding-bottom:0}
.details.mini{margin:10px 0}
.details.mini summary{cursor:pointer;color:var(--pri);font-size:14.5px;font-weight:620;list-style:none}
.details.mini summary::-webkit-details-marker{display:none}
.details.mini summary::before{content:"▸ ";font-size:12px}
.details.mini[open] summary::before{content:"▾ "}
.report-form{display:flex;gap:8px;align-items:center;margin-top:10px}
.report-form input{margin:0;max-width:240px;font-size:14.5px;padding:8px 11px}
.chart{width:100%;height:150px;color:var(--muted)}
.donut-wrap{display:flex;gap:24px;align-items:center;flex-wrap:wrap}
.donut{width:150px;height:150px;border-radius:50%;flex:none;
mask:radial-gradient(circle,transparent 46%,#000 47%);-webkit-mask:radial-gradient(circle,transparent 46%,#000 47%)}
.donut-legend{flex:1;min-width:190px}
.legend-row{display:flex;justify-content:space-between;gap:12px;padding:7px 0;font-size:15px;border-bottom:1px solid var(--line)}
.legend-row:last-child{border-bottom:0}
.legend-dot{display:inline-block;width:11px;height:11px;border-radius:3px;margin-right:9px}
.kanban{display:flex;gap:14px;overflow-x:auto;padding-bottom:16px;align-items:flex-start}
.kcol{min-width:284px;max-width:284px;background:var(--surface-2);border:1px solid var(--line);border-radius:13px;padding:12px;flex:none}
.kcol.over{outline:2px dashed var(--pri);outline-offset:2px}
.kcol h3{font-size:13px;text-transform:uppercase;letter-spacing:.05em;color:var(--muted);margin:2px 5px 12px;display:flex;justify-content:space-between}
.kcard{background:var(--surface);border:1px solid var(--line);border-radius:10px;padding:12px;margin-bottom:10px;font-size:14.5px;box-shadow:var(--shadow)}
.kcard[draggable=true]{cursor:grab}.kcard.dragging{opacity:.45}
.kcard a{font-weight:640;font-size:15.5px;display:block;margin-bottom:4px;line-height:1.35}
.cal{display:grid;grid-template-columns:repeat(7,1fr);gap:7px}
.cal .hd{text-align:center;font-size:12.5px;text-transform:uppercase;letter-spacing:.06em;color:var(--muted);font-weight:650;padding:5px}
.cal .day{min-height:104px;background:var(--surface);border:1px solid var(--line);border-radius:10px;padding:9px;font-size:14px}
.cal .day.today{border-color:var(--pri);box-shadow:0 0 0 2px color-mix(in srgb,var(--pri) 17%,transparent)}
.cal .day.off{background:transparent;border-style:dashed;opacity:.5}
.cal .ev{display:block;background:var(--pri-soft);color:var(--pri);border-radius:6px;padding:3px 8px;margin-top:5px;
font-size:13.5px;white-space:nowrap;overflow:hidden;text-overflow:ellipsis;text-decoration:none}
.cal .ev:hover{background:var(--pri);color:#fff;text-decoration:none}
.ach{display:flex;gap:13px;align-items:center;padding:11px 13px;border:1px solid var(--line);border-radius:10px;margin-bottom:9px;background:var(--surface-2)}
.ach.off{opacity:.45}
.ach-icon{font-size:24px;width:34px;text-align:center;flex:none}
.ach b{font-size:15.5px;display:block}.ach span.muted{font-size:13.5px}
.ach-state{margin-left:auto;font-size:15px}
.check{display:flex;gap:11px;align-items:center;padding:9px 0;border-bottom:1px solid var(--line);font-size:15.5px}
.check:last-child{border-bottom:0}
.notif{display:block;padding:14px 16px;border:1px solid var(--line);border-radius:11px;margin-bottom:9px;color:inherit;background:var(--surface);text-decoration:none;transition:.13s}
.notif:hover{border-color:var(--line-2);text-decoration:none}
.notif.unread{background:var(--pri-soft);border-color:color-mix(in srgb,var(--pri) 24%,transparent)}
.notif div:first-child{font-size:15.5px}
.svc{background:var(--surface);border:1px solid var(--line);border-radius:13px;padding:18px;margin-bottom:12px;box-shadow:var(--shadow)}
.svc-head{display:flex;justify-content:space-between;gap:14px;align-items:flex-start;margin-bottom:8px}
.svc-title{font-weight:680;font-size:17.5px;line-height:1.3}
.svc-desc{font-size:15.5px;color:var(--muted);margin:0 0 11px}
.svc-meta{display:flex;gap:18px;font-size:15px;color:var(--ink-2);flex-wrap:wrap;margin-bottom:12px}
.svc-meta span:first-child{font-weight:720;font-size:17px}
.svc-actions{display:flex;gap:9px;flex-wrap:wrap}
.milestone{border:1px solid var(--line);border-radius:11px;padding:14px;margin-bottom:11px;background:var(--surface-2)}
.milestone-head{display:flex;justify-content:space-between;gap:12px;align-items:center;margin-bottom:6px}
.progress{height:8px;background:var(--surface-3);border-radius:5px;overflow:hidden;margin:10px 0 14px}
.progress i{display:block;height:100%;background:linear-gradient(90deg,var(--teal),var(--pri));border-radius:5px;transition:width .4s}
.countdown{font-variant-numeric:tabular-nums;font-weight:720;color:var(--amber)}
.md{font-size:16px;line-height:1.7}
.md ul{margin:10px 0;padding-left:22px}.md li{margin:4px 0}
.md code{background:var(--surface-3);border-radius:6px;padding:2px 7px;font-size:14.5px}
.md b{font-weight:680}
pre.desc{white-space:pre-wrap;font:14px/1.65 ui-monospace,SFMono-Regular,Menlo,monospace;margin:0;
background:var(--surface-2);border:1px solid var(--line);border-radius:9px;padding:14px;overflow:auto}
.receipt{max-width:700px;margin:0 auto}
.rrow{display:flex;justify-content:space-between;gap:16px;padding:12px 0;border-bottom:1px solid var(--line);font-size:16px}
.rrow:last-of-type{border-bottom:0}
.rrow span{color:var(--muted)}
.errpage{text-align:center;padding:80px 18px}
.errpage .e{font-size:62px;margin-bottom:14px}
.errpage h1{font-size:52px;margin-bottom:10px}
.toasts{position:fixed;right:22px;bottom:22px;z-index:200;display:flex;flex-direction:column;gap:11px;max-width:400px}
.toast{padding:14px 17px;border-radius:11px;color:#fff;font-size:15.5px;box-shadow:var(--shadow-lg);cursor:pointer;
animation:toastin .26s ease both;display:flex;gap:11px;align-items:flex-start;border-left:4px solid rgba(255,255,255,.55)}
.toast.success{background:#0f766e}.toast.error{background:#b91c1c}.toast.info{background:#1e40af}
@keyframes toastin{from{opacity:0;transform:translateX(18px)}to{opacity:1;transform:none}}
.cmdk{position:fixed;inset:0;background:rgba(8,15,28,.58);backdrop-filter:blur(4px);z-index:300;display:none;align-items:flex-start;justify-content:center;padding-top:11vh}
.cmdk.open{display:flex}
.cmdk-box{width:min(680px,93vw);background:var(--surface);border:1px solid var(--line);border-radius:15px;box-shadow:var(--shadow-lg);overflow:hidden}
.cmdk-box input{border:0;border-radius:0;margin:0;padding:18px 20px;font-size:17.5px;border-bottom:1px solid var(--line)}
.cmdk-box input:focus{box-shadow:none}
.cmdk-list{max-height:56vh;overflow:auto;padding:10px}
.cmdk-item{display:flex;align-items:center;gap:14px;padding:12px 15px;border-radius:10px;color:var(--ink);text-decoration:none;font-size:16px}
.cmdk-item:hover,.cmdk-item.sel{background:var(--pri-soft);color:var(--pri);text-decoration:none}
.cmdk-item .ico{width:26px;height:26px;border-radius:7px;background:var(--surface-3);display:grid;place-items:center;font-size:13px;flex:none}
.cmdk-item small{margin-left:auto;color:var(--muted);font-size:13px}
.fab{position:fixed;right:22px;bottom:22px;z-index:120;display:flex;flex-direction:column-reverse;gap:11px;align-items:flex-end}
.fab-main{width:58px;height:58px;border-radius:16px;border:0;background:var(--pri);color:#fff;font-size:26px;cursor:pointer;box-shadow:var(--shadow-lg);transition:.15s}
.fab-main:hover{background:var(--pri-strong);transform:translateY(-2px)}
.fab-actions{display:none;flex-direction:column;gap:9px}
.fab.open .fab-actions{display:flex;animation:rise .19s ease both}
.fab-actions a{background:var(--surface);border:1px solid var(--line);border-radius:10px;padding:10px 16px;color:var(--ink);
font-size:15px;font-weight:620;box-shadow:var(--shadow);white-space:nowrap;text-decoration:none}
.fab-actions a:hover{border-color:var(--pri);color:var(--pri);text-decoration:none}
.checklist label{display:flex;align-items:center;gap:11px;font-weight:520;font-size:15.5px;margin:9px 0;cursor:pointer;color:var(--ink-2)}
.checklist input{margin:0}
[data-tip]{position:relative}
[data-tip]:hover::after{content:attr(data-tip);position:absolute;bottom:calc(100% + 8px);left:50%;transform:translateX(-50%);
background:var(--ink);color:var(--surface);padding:5px 10px;border-radius:7px;font-size:13px;white-space:nowrap;z-index:150;font-weight:520}
.scrim{display:none;position:fixed;inset:0;background:rgba(8,15,28,.52);z-index:55}
@media(max-width:1120px){
.sidebar{transform:translateX(-100%);transition:transform .24s ease}
body.nav-open .sidebar{transform:none}
body.nav-open .scrim{display:block}
.main{margin-left:0}
.burger{display:grid;place-items:center}
.cmd-hint{min-width:0}.cmd-hint span{display:none}
}
/* === MOBILE PHONES (380-768px) === */
@media(max-width:768px){
.app{flex-direction:column}.main{margin-left:0;width:100%;overflow-x:hidden}
.sidebar{position:fixed;left:-100%;top:0;height:100vh;width:280px;transition:left .3s ease;z-index:100;overflow-y:auto}
.sidebar.active{left:0}.scrim.active{display:block}
.burger{display:grid;place-items:center}
.topbar{padding:0 12px}
.content{padding:12px;overflow-x:hidden}
.card{border-radius:10px;margin-bottom:10px;padding:14px}
.cmd-hint{min-width:0}.cmd-hint span{display:none}
.row-link{flex-direction:column;align-items:stretch}
.row-side{align-items:flex-start;text-align:left;margin-top:8px}
.kpi{padding:12px}.kpi-value{font-size:20px}
.grid,.grid-eq{grid-template-columns:1fr!important;gap:12px}
}
@media(max-width:480px){
.page-head{flex-direction:column;gap:8px}
.page-head h1{font-size:18px}
.page-actions{flex-direction:column;gap:6px}
.page-actions .btn{width:100%}
.tabs{overflow-x:auto;scroll-snap-type:x mandatory;-webkit-overflow-scrolling:touch}
.tabs button{scroll-snap-align:start;min-width:85px;font-size:12px}
.kpi-grid{grid-template-columns:1fr!important;gap:10px}
.card-head{flex-direction:column;gap:8px}
.card-head h2{font-size:15px}
.btn-sm{padding:6px 10px;font-size:12px}
.field input,.field textarea,.field select{font-size:16px}
.kanban{flex-direction:column;gap:8px}
.kcol{min-width:100%;width:100%}
.auth-wrap{grid-template-columns:1fr}.auth-side{display:none}
.auth-main{padding:20px 12px}
.auth-card h1{font-size:22px}
.mk-nav{height:56px}.mk-nav-in{padding:0 12px}
.mk-hero{padding:60px 12px 30px}
.mk-hero h1{font-size:24px}
.mk-hero p{font-size:14px}
.mk-features{grid-template-columns:1fr}
.mk-accounts{grid-template-columns:1fr}
.order-card{max-width:100%}
h1{font-size:19px}h2{font-size:16px}h3{font-size:14px}
.stepper ol{flex-wrap:wrap;gap:4px}
.stepper .tl-step{flex:1 1 45%;font-size:11px}
.stepper .tl-dot{width:20px;height:20px;font-size:10px}
}
@media(max-width:640px){.content{padding:12px}.topbar{padding:0 12px}}
@media print{.sidebar,.topbar,.toasts,.fab,.cmdk,.announce,.noprint,.scrim{display:none!important}
.main{margin:0}.content{padding:0;max-width:100%}body{background:#fff}.card{box-shadow:none;border-color:#ddd}}
.mk{--mk-max:1220px}
.mk-nav{position:fixed;top:0;left:0;right:0;height:72px;background:color-mix(in srgb,var(--nav) 93%,transparent);
backdrop-filter:blur(14px);z-index:80;border-bottom:1px solid rgba(255,255,255,.08)}
.mk-nav-in{max-width:var(--mk-max);margin:0 auto;height:100%;display:flex;align-items:center;gap:20px;padding:0 24px}
.mk-nav a{color:#ccd7e8;font-size:15.5px;font-weight:520;text-decoration:none}
.mk-nav a:hover{color:#fff}
.mk-nav .brand-name{color:#fff}
.mk-links{display:flex;gap:24px;margin-left:26px}
.mk-cta{margin-left:auto;display:flex;gap:11px;align-items:center}
.mk-hero{background:radial-gradient(1200px 560px at 16% -12%,rgba(37,99,235,.38),transparent 60%),
radial-gradient(980px 520px at 90% 6%,rgba(124,58,237,.3),transparent 62%),
linear-gradient(180deg,var(--nav) 0%,#0f1c31 100%);color:#e9eff8;padding:150px 24px 88px;position:relative;overflow:hidden}
.mk-hero::after{content:"";position:absolute;inset:0;background-image:radial-gradient(rgba(255,255,255,.06) 1px,transparent 1px);background-size:24px 24px;pointer-events:none}
.mk-hero-in{max-width:var(--mk-max);margin:0 auto;position:relative;z-index:1;display:grid;grid-template-columns:1.05fr .95fr;gap:52px;align-items:center}
@media(max-width:1000px){.mk-hero-in{grid-template-columns:1fr}.mk-links{display:none}}
.mk-eyebrow{display:inline-flex;align-items:center;gap:9px;background:rgba(255,255,255,.09);border:1px solid rgba(255,255,255,.14);
border-radius:22px;padding:6px 15px;font-size:14px;color:#adc0dc;margin-bottom:22px}
.mk-hero h1{font-size:clamp(34px,5vw,54px);line-height:1.08;color:#fff;letter-spacing:-.035em;margin-bottom:20px}
.mk-hero h1 em{font-style:normal;background:linear-gradient(90deg,#8ab0ff,#c9b8fd);-webkit-background-clip:text;background-clip:text;color:transparent}
.mk-hero p{font-size:18px;color:#adc0dc;max-width:560px;margin-bottom:30px;line-height:1.6}
.mk-actions{display:flex;gap:13px;flex-wrap:wrap}
.mk-btn{display:inline-flex;align-items:center;gap:9px;padding:13px 24px;border-radius:10px;font-weight:640;font-size:16px;text-decoration:none;transition:.15s}
.mk-btn-p{background:#fff;color:#0b1526}.mk-btn-p:hover{background:#e9eff8;text-decoration:none}
.mk-btn-s{border:1px solid rgba(255,255,255,.24);color:#e9eff8}.mk-btn-s:hover{background:rgba(255,255,255,.09);text-decoration:none}
.mk-stats{display:flex;gap:36px;margin-top:40px;flex-wrap:wrap}
.mk-stat b{display:block;font-size:30px;color:#fff;font-weight:740;letter-spacing:-.025em}
.mk-stat span{font-size:14px;color:#7e8ea8}
.mk-panel{background:rgba(255,255,255,.055);border:1px solid rgba(255,255,255,.11);border-radius:16px;padding:20px;backdrop-filter:blur(7px)}
.mk-panel-head{display:flex;justify-content:space-between;align-items:center;font-size:14px;color:#adc0dc;margin-bottom:14px}
.mk-row{display:flex;justify-content:space-between;gap:14px;align-items:center;background:rgba(255,255,255,.05);
border:1px solid rgba(255,255,255,.08);border-radius:10px;padding:12px 14px;margin-bottom:9px;font-size:15px}
.mk-row b{color:#fff;font-weight:640;font-size:15.5px}
.mk-row span{color:#7e8ea8;font-size:13.5px}
.mk-tag{font-size:12.5px;font-weight:720;padding:3px 10px;border-radius:6px;background:rgba(37,99,235,.28);color:#b3ccff}
.mk-sec{max-width:var(--mk-max);margin:0 auto;padding:76px 24px}
.mk-sec h2{font-size:32px;letter-spacing:-.025em;margin-bottom:10px}
.mk-sec>.muted{font-size:17px;margin-bottom:36px}
.mk-grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(270px,1fr));gap:18px}
.mk-card{background:var(--surface);border:1px solid var(--line);border-radius:15px;padding:24px;box-shadow:var(--shadow)}
.mk-card .ic{width:44px;height:44px;border-radius:11px;display:grid;place-items:center;font-size:19px;margin-bottom:14px;
background:var(--pri-soft);color:var(--pri)}
.mk-card h3{font-size:18px;margin-bottom:8px}
.mk-card p{font-size:15.5px;color:var(--muted);margin:0;line-height:1.6}
.mk-steps{display:grid;grid-template-columns:repeat(auto-fit,minmax(190px,1fr));gap:16px;counter-reset:s}
.mk-step{background:var(--surface);border:1px solid var(--line);border-radius:13px;padding:22px;position:relative}
.mk-step::before{counter-increment:s;content:counter(s,decimal-leading-zero);font-size:13.5px;font-weight:720;color:var(--pri);
background:var(--pri-soft);border-radius:7px;padding:3px 9px;display:inline-block;margin-bottom:12px}
.mk-step b{display:block;font-size:16.5px;margin-bottom:7px}
.mk-step p{font-size:15px;color:var(--muted);margin:0;line-height:1.55}
.mk-band{background:var(--surface-2);border-top:1px solid var(--line);border-bottom:1px solid var(--line)}
.mk-accounts{max-width:660px;margin:0 auto}
.mk-foot{background:var(--nav);color:#7e8ea8;padding:40px 24px;font-size:14.5px;text-align:center}
.auth-wrap{display:grid;grid-template-columns:1fr 1fr;min-height:100vh}
@media(max-width:940px){.auth-wrap{grid-template-columns:1fr}.auth-side{display:none}}
.auth-side{background:radial-gradient(860px 440px at 18% 8%,rgba(37,99,235,.38),transparent 60%),linear-gradient(160deg,var(--nav),#0f1c31);
color:#ccd7e8;padding:60px;display:flex;flex-direction:column;justify-content:center}
.auth-side h2{color:#fff;font-size:33px;letter-spacing:-.025em;margin-bottom:16px;line-height:1.2}
.auth-side p{font-size:17px;color:#adc0dc;max-width:430px;line-height:1.6}
.auth-list{list-style:none;padding:0;margin:30px 0 0}
.auth-list li{display:flex;gap:13px;align-items:flex-start;padding:11px 0;font-size:16px;color:#ccd7e8}
.auth-list .tick{width:22px;height:22px;border-radius:50%;background:rgba(45,212,191,.2);color:#5eead4;display:grid;place-items:center;font-size:11px;flex:none;margin-top:2px}
.auth-main{display:flex;align-items:center;justify-content:center;padding:48px 24px;background:var(--bg)}
.auth-card{width:min(460px,100%)}
.auth-card h1{font-size:30px;margin-bottom:8px}
.auth-card>.muted{margin-bottom:26px;font-size:16px}
/* === MOBILE ADAPTATION (phones 5-7 inches) === */
@media(max-width:480px){
html,body{overflow-x:hidden;max-width:100vw}
.app{flex-direction:column}.main{margin-left:0;width:100%;overflow-x:hidden}
.sidebar{position:fixed;left:-100%;top:0;height:100vh;width:280px;transition:left .3s ease;z-index:100;overflow-y:auto}
.sidebar.active{left:0}.scrim.active{display:block!important}
.burger{display:grid;place-items:center}
.topbar{padding:0 12px}.crumbs{font-size:13px;max-width:150px;overflow:hidden;text-overflow:ellipsis}
.content{padding:12px;overflow-x:hidden}
.card{border-radius:10px;margin-bottom:10px;padding:14px}
.page-head{flex-direction:column;gap:8px;align-items:stretch}
.page-head h1{font-size:18px;line-height:1.3}
.page-sub{font-size:12px}
.page-actions{flex-direction:column;gap:6px;width:100%}
.page-actions .btn{width:100%;justify-content:center}
.kpi-grid,.grid,.grid-eq{grid-template-columns:1fr!important;gap:10px}
.kpi{padding:12px}.kpi-value{font-size:20px}.kpi-label{font-size:11px}
.row-link{flex-direction:column;align-items:stretch;padding:12px}
.row-side{align-items:flex-start;text-align:left;margin-top:8px}
.row-title{font-size:15px}.row-money{font-size:15px}
.tabs{overflow-x:auto;scroll-snap-type:x mandatory;-webkit-overflow-scrolling:touch;gap:2px;padding-bottom:4px}
.tabs button{scroll-snap-align:start;min-width:85px;max-width:100px;font-size:12px;padding:8px 8px;white-space:nowrap}
.card-head{flex-direction:column;gap:8px;align-items:flex-start}
.card-head h2,.card-head h3{font-size:15px}
.btn{padding:9px 14px;font-size:14px}.btn-sm{padding:6px 10px;font-size:12px}
.field input,.field textarea,.field select{font-size:16px}
.form-grid{grid-template-columns:1fr}
.filters{flex-direction:column;gap:8px}
.filters>div{min-width:100%}
table{font-size:13px}.table-wrap{max-height:50vh}
.kanban{flex-direction:column;gap:8px}
.kcol{width:100%;min-width:100%}
.auth-wrap{grid-template-columns:1fr}.auth-side{display:none}
.auth-main{padding:20px 12px}
.auth-card h1{font-size:22px}
.mk-nav{height:60px}.mk-nav-in{padding:0 12px}
.mk-hero{padding:80px 12px 40px}
.mk-hero h1{font-size:24px;line-height:1.2}
.mk-hero p{font-size:14px}
.mk-actions{flex-direction:column;gap:8px}
.mk-stats{flex-direction:column;gap:16px}
.mk-features{grid-template-columns:1fr;padding:20px 12px}
.mk-accounts{grid-template-columns:1fr}
.order-card{max-width:100%}
.order-stats{grid-template-columns:1fr}
h1{font-size:20px}h2{font-size:17px}h3{font-size:15px}
.stepper ol{flex-wrap:wrap;gap:4px}
.stepper .tl-step{flex:1 1 45%;font-size:11px;padding:6px 4px}
.stepper .tl-dot{width:20px;height:20px;font-size:10px}
}
</style>
<!-- JSON-LD Structured Data -->
<script type="application/ld+json">
{
  "@context": "https://schema.org",
  "@type": "Organization",
  "name": "StudWorks",
  "description": "Платформа для заказа студенческих работ",
  "url": "{{ request.url_root }}",
  "logo": "{{ url_for('static', filename='logo.png', _external=True) }}",
  "contactPoint": {
    "@type": "ContactPoint",
    "contactType": "customer service",
    "availableLanguage": "Russian"
  },
  "sameAs": []
}
</script>
{% block structured_data %}{% endblock %}
</head>
<body data-role="{{ g.user.role if g.user else 'anon' }}">
<a class="skip" href="#main-content">Перейти к содержимому</a>
{% if g.user %}
<div class="scrim" id="scrim"></div>
<div class="app">
<aside class="sidebar" id="sidebar">
<a class="brand" href="{{ url_for('index') }}">
<span class="brand-mark">🎓</span>
<span><span class="brand-name">StudWorks</span><br><span class="brand-env">{{ ROLES[g.user.role] }}</span></span>
</a>
<nav class="nav" aria-label="Основная навигация">
<div class="nav-group">
<div class="nav-label">Рабочее пространство</div>
<a href="{{ url_for('index') }}" class="{{ 'active' if request.path == '/' }}"><span class="nav-ico">▤</span>Заявки{% if g.my_active %}<span class="nav-badge soft">{{ g.my_active }}</span>{% endif %}</a>
{% if g.user.role == 'customer' %}
<a href="{{ url_for('order_new') }}" class="{{ 'active' if request.path == '/order/new' }}"><span class="nav-ico">＋</span>Новая заявка</a>
<a href="{{ url_for('templates') }}" class="{{ 'active' if request.path == '/templates' }}"><span class="nav-ico">▧</span>Шаблоны</a>
{% endif %}
{% if g.user.role == 'executor' %}
<a href="{{ url_for('favorites') }}" class="{{ 'active' if request.path == '/favorites' }}"><span class="nav-ico">★</span>Избранное</a>
{% endif %}
</div>
<div class="nav-group">
<div class="nav-label">Маркетплейс</div>
<a href="{{ url_for('authors') }}" class="{{ 'active' if request.path == '/authors' }}"><span class="nav-ico">◉</span>Авторы</a>
</div>
<div class="nav-group">
<div class="nav-label">Финансы</div>
<a href="{{ url_for('finance') }}" class="{{ 'active' if request.path == '/finance' }}"><span class="nav-ico">◍</span>Счета и операции</a>
<a href="{{ url_for('topup') }}" class="{{ 'active' if request.path == '/topup' }}"><span class="nav-ico">＋</span>Пополнить</a>
</div>
<div class="nav-group">
<div class="nav-label">Коммуникации</div>
<a href="{{ url_for('notifications') }}" class="{{ 'active' if request.path.startswith('/notifications') }}"><span class="nav-ico">◌</span>Уведомления{% if g.unread %}<span class="nav-badge">{{ g.unread }}</span>{% endif %}</a>
<a href="{{ url_for('support') }}" class="{{ 'active' if request.path.startswith('/support') }}"><span class="nav-ico">◍</span>Поддержка</a>
</div>
{% if g.user.role == 'admin' %}
<div class="nav-group">
<div class="nav-label">Администрирование</div>
<a href="{{ url_for('admin_panel') }}" class="{{ 'active' if request.path == '/admin' }}"><span class="nav-ico">⛨</span>Панель{% if g.disputes %}<span class="nav-badge">{{ g.disputes }}</span>{% endif %}</a>
<a href="{{ url_for('admin_reports') }}" class="{{ 'active' if request.path == '/admin/reports' }}"><span class="nav-ico">⚑</span>Жалобы{% if g.open_reports %}<span class="nav-badge">{{ g.open_reports }}</span>{% endif %}</a>
<a href="{{ url_for('admin_tools') }}" class="{{ 'active' if request.path == '/admin/tools' }}"><span class="nav-ico">⚒</span>Инструменты</a>
<a href="{{ url_for('admin_bulk') }}" class="{{ 'active' if request.path == '/admin/bulk' }}"><span class="nav-ico">⚡</span>Массовые операции</a>
<a href="{{ url_for('admin_settings') }}" class="{{ 'active' if request.path == '/admin/settings' }}"><span class="nav-ico">⚙</span>Настройки</a>
<a href="{{ url_for('admin_system') }}" class="{{ 'active' if request.path == '/admin/system' }}"><span class="nav-ico">▩</span>Система</a>
<a href="{{ url_for('admin_audit') }}" class="{{ 'active' if request.path == '/admin/audit' }}"><span class="nav-ico">▤</span>Аудит</a>
</div>
{% endif %}
<div class="nav-group">
<div class="nav-label">Аккаунт</div>
<a href="{{ url_for('profile_own') }}"><span class="nav-ico">◉</span>Профиль</a>
<a href="{{ url_for('user_settings') }}" class="{{ 'active' if request.path == '/settings' }}"><span class="nav-ico">⚙</span>Настройки</a>
<a href="{{ url_for('logout') }}"><span class="nav-ico">⏻</span>Выход</a>
</div>
</nav>
<div class="side-foot">
<div style="padding:10px 12px">
<label style="display:block;font-size:12.5px;color:var(--nav-muted);margin-bottom:6px">{{ _("Язык") }}</label>
<select id="langSelect" style="width:100%;padding:8px;border-radius:8px;border:1px solid var(--line);background:var(--nav-2);color:var(--nav-ink);font-size:14px">
{% for code, name in LANGUAGES.items() %}
<option value="{{ code }}" {{ 'selected' if g.user.lang == code or (not g.user and session.get('lang') == code) }}>{{ name }}</option>
{% endfor %}
</select>
</div>
<a class="side-user" href="{{ url_for('profile_own') }}">
{{ m.avatar(g.user, 38) }}
<span><b>{{ g.user.name }}</b><span>{{ ROLES[g.user.role] }}</span></span>
</a>
<div class="side-bal"><span>Доступно</span><b class="num">{{ g.user.balance|money }}</b></div>
{% if g.user.held > 0 %}<div class="side-bal"><span>В Hold</span><b class="num">{{ g.user.held|money }}</b></div>{% endif %}
</div>
</aside>
<div class="main">
<header class="topbar">
<button class="burger" id="burger" aria-label="Открыть меню">☰</button>
<nav class="crumbs" id="crumbs" aria-label="Хлебные крошки"></nav>
<div class="topbar-right">
<button class="cmd-hint" id="cmdOpen"><span>Поиск по платформе</span><kbd>⌘K</kbd></button>
<a class="icon-btn" href="{{ url_for('notifications') }}" data-tip="Уведомления" id="bellLink" aria-label="Уведомления">◌<span class="dot-badge" id="bellBadge" style="{{ '' if g.unread else 'display:none' }}">{{ g.unread }}</span></a>
<button class="icon-btn" id="themeBtn" data-tip="Сменить тему" aria-label="Сменить тему">◐</button>
<a class="btn btn-sm btn-primary" href="{{ url_for('order_new') if g.user.role == 'customer' else (url_for('service_new_disabled') if g.user.role == 'executor' else url_for('admin_tools')) }}">＋ {{ _('Создать') }}</a>
</div>
</header>
{% if g.settings.announcement %}<div class="announce">{{ g.settings.announcement }}</div>{% endif %}
<main class="content" id="main-content">{% block content %}{% endblock %}</main>
</div>
</div>
<div class="fab" id="fab">
<button class="fab-main" data-tip="Быстрые действия" aria-label="Быстрые действия">＋</button>
<div class="fab-actions">
{% if g.user.role == 'customer' %}<a href="{{ url_for('order_new') }}">Новая заявка</a>{% endif %}
{% if g.user.role == 'executor' %}<a href="{{ url_for('service_new_disabled') }}">Новая услуга</a>{% endif %}
<a href="{{ url_for('support') }}">Обращение в поддержку</a>
<a href="{{ url_for('topup') }}">Пополнить баланс</a>
</div>
</div>
{% else %}
{% block public %}{% endblock %}
{% endif %}
<div class="toasts" id="toasts" aria-live="polite">{% with msgs = get_flashed_messages(with_categories=true) %}
{% for cat, m in msgs %}<div class="toast {{ cat }}"><span>{{ '✓' if cat == 'success' else ('!' if cat == 'error' else 'i') }}</span><span>{{ m }}</span></div>{% endfor %}{% endwith %}</div>
<div class="cmdk" id="cmdk" role="dialog" aria-label="Глобальный поиск"><div class="cmdk-box">
<input id="cmdkInput" placeholder="Поиск разделов, заявок, услуг и людей…" autocomplete="off" spellcheck="false">
<div class="cmdk-list" id="cmdkList"></div></div></div>
<script>
(function(){
"use strict";
var root=document.documentElement;
var tb=document.getElementById('themeBtn');
function syncTheme(){if(tb)tb.textContent=root.dataset.theme==='dark'?'☀':'◐';}
syncTheme();
if(tb)tb.addEventListener('click',function(){root.dataset.theme=root.dataset.theme==='dark'?'light':'dark';
try{localStorage.setItem('theme',root.dataset.theme)}catch(e){}syncTheme();});
var burger=document.getElementById('burger'),scrim=document.getElementById('scrim');
function closeNav(){document.body.classList.remove('nav-open');}
if(burger)burger.addEventListener('click',function(){document.body.classList.toggle('nav-open');});
if(scrim)scrim.addEventListener('click',closeNav);
document.querySelectorAll('.nav a').forEach(function(a){a.addEventListener('click',closeNav);});
var crumbs=document.getElementById('crumbs');
if(crumbs){var names={'order':'Заявка','finance':'Финансы','topup':'Пополнение','notifications':'Уведомления',
'digest':'Дайджест','support':'Поддержка','kb':'База знаний','news':'Новости','admin':'Администрирование','tools':'Инструменты',
'bulk':'Массовые операции','settings':'Настройки','system':'Система','audit':'Аудит','reports':'Жалобы','cleanup':'Очистка',
'templates':'Шаблоны','searches':'Фильтры','tests':'Тесты','test':'Тест','tokens':'API-токены','profile':'Профиль','user':'Профиль',
'help':'Справка','favorites':'Избранное','search':'Поиск','new':'Создание','edit':'Редактирование','receipt':'Чек','portfolio':'Портфолио'};
var parts=location.pathname.split('/').filter(Boolean),html='<a href="/">Главная</a>',path='';
parts.forEach(function(p){path+='/'+p;var label=names[p]||(/^\\d+$/.test(p)?'#'+p:decodeURIComponent(p));
html+=' <span>/</span> '+(/^\\d+$/.test(p)?'<span>'+label+'</span>':'<a href="'+path+'">'+label+'</a>');});
crumbs.innerHTML=html;}
var toasts=document.getElementById('toasts');
function toast(msg,cls){var d=document.createElement('div');d.className='toast '+(cls||'info');
d.innerHTML='<span>i</span><span></span>';d.lastChild.textContent=msg;
d.addEventListener('click',function(){d.remove()});toasts.appendChild(d);
setTimeout(function(){d.style.transition='.35s';d.style.opacity='0';setTimeout(function(){d.remove()},350)},6500);}
document.querySelectorAll('.toast').forEach(function(t){t.addEventListener('click',function(){t.remove()});
setTimeout(function(){t.style.transition='.35s';t.style.opacity='0';setTimeout(function(){t.remove()},350)},7000);});
document.querySelectorAll('[data-confirm]').forEach(function(f){f.addEventListener('submit',function(e){if(!confirm(f.dataset.confirm))e.preventDefault();});});
document.querySelectorAll('[data-copy]').forEach(function(b){b.addEventListener('click',function(){
if(navigator.clipboard)navigator.clipboard.writeText(b.dataset.copy).then(function(){toast('Ссылка скопирована','success')});});});
var tabBtns=document.querySelectorAll('.tabs button');
function openTab(n){tabBtns.forEach(function(b){b.classList.toggle('active',b.dataset.tab===n)});
document.querySelectorAll('.tabpane').forEach(function(p){p.classList.toggle('active',p.id==='tab-'+n)});}
tabBtns.forEach(function(b){b.addEventListener('click',function(){openTab(b.dataset.tab);history.replaceState(null,'','#'+b.dataset.tab);});});
if(tabBtns.length){var h=location.hash.replace('#','');openTab(document.getElementById('tab-'+h)?h:tabBtns[0].dataset.tab);}
function tick(){document.querySelectorAll('.countdown').forEach(function(el){
var d=new Date(el.dataset.deadline.replace(' ','T')),s=Math.floor((d-new Date())/1000);
if(isNaN(s)){el.textContent='';return;}
if(s<=0){el.textContent='ожидает авто-приёмки';return;}
var dd=Math.floor(s/86400);s%=86400;
var hh=String(Math.floor(s/3600)).padStart(2,'0');s%=3600;
var mm=String(Math.floor(s/60)).padStart(2,'0'),ss=String(s%60).padStart(2,'0');
el.textContent=(dd>0?dd+' дн ':'')+hh+':'+mm+':'+ss;});}
tick();setInterval(tick,1000);
var cmdk=document.getElementById('cmdk'),cmdkInput=document.getElementById('cmdkInput'),cmdkList=document.getElementById('cmdkList'),cmdOpen=document.getElementById('cmdOpen');
var cmdSel=0;
function renderCmd(list){cmdSel=0;
cmdkList.innerHTML=list.length?list.map(function(i,ix){return '<a class="cmdk-item'+(ix===0?' sel':'')+'" href="'+i.url+'"><span class="ico">'+i.icon+'</span><span>'+i.label+'</span><small>'+i.type+'</small></a>';}).join('')
:'<div class="muted" style="padding:18px">Ничего не найдено</div>';}
function loadCmd(q){fetch('/command?q='+encodeURIComponent(q)).then(function(r){return r.json()}).then(renderCmd).catch(function(){});}
function openCmd(){if(!cmdk)return;cmdk.classList.add('open');cmdkInput.value='';cmdkInput.focus();loadCmd('');}
function closeCmd(){if(cmdk)cmdk.classList.remove('open');}
if(cmdOpen)cmdOpen.addEventListener('click',openCmd);
if(cmdkInput)cmdkInput.addEventListener('input',function(){loadCmd(cmdkInput.value)});
if(cmdk)cmdk.addEventListener('click',function(e){if(e.target===cmdk)closeCmd();});
document.addEventListener('keydown',function(e){
if((e.ctrlKey||e.metaKey)&&e.key.toLowerCase()==='k'){e.preventDefault();openCmd();return;}
if(e.key==='Escape'){closeCmd();closeNav();var f=document.getElementById('fab');if(f)f.classList.remove('open');}
if(cmdk&&cmdk.classList.contains('open')&&(e.key==='ArrowDown'||e.key==='ArrowUp')){
e.preventDefault();var els=cmdkList.querySelectorAll('.cmdk-item');if(!els.length)return;
cmdSel=(cmdSel+(e.key==='ArrowDown'?1:-1)+els.length)%els.length;
els.forEach(function(el,ix){el.classList.toggle('sel',ix===cmdSel)});els[cmdSel].scrollIntoView({block:'nearest'});}
if(cmdk&&cmdk.classList.contains('open')&&e.key==='Enter'){var el=cmdkList.querySelectorAll('.cmdk-item')[cmdSel];if(el)el.click();}});
var fab=document.getElementById('fab');
if(fab)fab.querySelector('.fab-main').addEventListener('click',function(){fab.classList.toggle('open')});
if(document.body.dataset.role==='executor'){
document.querySelectorAll('.kcard[draggable=true]').forEach(function(c){
c.addEventListener('dragstart',function(e){e.dataTransfer.setData('text/plain',c.dataset.oid);c.classList.add('dragging')});
c.addEventListener('dragend',function(){c.classList.remove('dragging')});});
document.querySelectorAll('.kcol').forEach(function(col){
col.addEventListener('dragover',function(e){e.preventDefault();col.classList.add('over')});
col.addEventListener('dragleave',function(){col.classList.remove('over')});
col.addEventListener('drop',function(e){e.preventDefault();col.classList.remove('over');
fetch('/api/move',{method:'POST',headers:{'Content-Type':'application/json','X-CSRF-Token':document.querySelector('meta[name=csrf-token]').content},
body:JSON.stringify({order_id:+e.dataTransfer.getData('text/plain'),to:col.dataset.state})})
.then(function(r){return r.json()}).then(function(j){if(j.ok){toast('Статус обновлён','success');setTimeout(function(){location.reload()},450)}else toast(j.error||'Ошибка','error')})
.catch(function(){toast('Ошибка сети','error')});});});}
var lastNotif=0;
function pollBell(){fetch('/api/poll').then(function(r){return r.json()}).then(function(j){
var b=document.getElementById('bellBadge');
if(b){b.textContent=j.unread;b.style.display=j.unread?'':'none';}
if(j.latest&&j.latest.id>lastNotif){if(lastNotif>0)toast(j.latest.text,'info');lastNotif=j.latest.id;}}).catch(function(){});}
if(document.body.dataset.role!=='anon'){pollBell();setInterval(pollBell,15000);}
var chatPane=document.getElementById('tab-chat');
if(chatPane){var lastMsg=+chatPane.dataset.last||0;
setInterval(function(){if(!chatPane.classList.contains('active'))return;
fetch('/api/order/'+chatPane.dataset.oid+'/chat?after='+lastMsg).then(function(r){return r.json()}).then(function(j){
(j.msgs||[]).forEach(function(m){lastMsg=Math.max(lastMsg,m.id);
var d=document.createElement('div');d.className='msg'+(m.mine?' mine':'');
var head=document.createElement('div');
var w=document.createElement('span');w.className='who';w.textContent=m.name+' ';
var t=document.createElement('span');t.className='when';t.textContent=m.created_at.slice(0,16);
head.appendChild(w);head.appendChild(t);
var x=document.createElement('div');x.textContent=m.text;
d.appendChild(head);d.appendChild(x);chatPane.querySelector('.msg-list').appendChild(d);});}).catch(function(){});},5000);}
var om=location.pathname.match(/^\\/order\\/(\\d+)/);
if(om){var oid=om[1];var side=document.querySelector('[data-order-side]');
if(side){var card=document.createElement('div');card.className='card card-tight checklist';
card.innerHTML='<div class="card-head"><h2>Чек-лист исполнения</h2></div>'+
['Проверить техническое задание','Согласовать структуру','Проверить уникальность','Оформить по ГОСТ','Финальная вычитка']
.map(function(t,i){return '<label><input type="checkbox" data-i="'+i+'">'+t+'</label>'}).join('')+
'<div class="muted" style="margin-top:10px">Отметки хранятся локально в браузере</div>';
side.insertBefore(card,side.firstChild);
var key='sw-check-'+oid,saved=[];try{saved=JSON.parse(localStorage.getItem(key)||'[]')}catch(e){}
card.querySelectorAll('input').forEach(function(cb){cb.checked=saved.indexOf(+cb.dataset.i)>=0;
cb.addEventListener('change',function(){var arr=[].slice.call(card.querySelectorAll('input:checked')).map(function(x){return +x.dataset.i});
try{localStorage.setItem(key,JSON.stringify(arr))}catch(e){}});});
fetch('/order/'+oid+'/risk').then(function(r){return r.json()}).then(function(j){
var b=document.createElement('div');b.className='alert '+(j.risk>70?'alert-danger':j.risk>40?'alert-warn':'alert-ok');
b.innerHTML='<span>◈</span><span><b>Индекс риска: '+j.risk+'%</b> — '+j.level+
(j.reasons.length?'<div class="muted" style="margin-top:4px">'+j.reasons.join(' · ')+'</div>':'')+'</span>';
side.insertBefore(b,side.firstChild);}).catch(function(){});}}
if(location.pathname.indexOf('/support/')===0){var ta=document.querySelector('textarea[name="text"]');
if(ta){var bar=document.createElement('div');bar.className='svc-actions';bar.style.marginBottom='10px';
['Здравствуйте! Уточните, пожалуйста, детали запроса.','Принято в работу. Ответим в течение 24 часов.','Вопрос решён. Если останутся вопросы — напишите нам.']
.forEach(function(t){var b=document.createElement('button');b.type='button';b.className='btn btn-sm btn-ghost';b.textContent=t.slice(0,28)+'…';
b.addEventListener('click',function(){ta.value=t;ta.focus()});bar.appendChild(b);});
ta.parentNode.insertBefore(bar,ta);}}
if(location.pathname.indexOf('/kb/')===0){var aid=location.pathname.split('/').pop();
var h1=document.querySelector('h1');
if(h1){var btn=document.createElement('button');btn.className='btn btn-sm btn-ghost';btn.style.marginTop='10px';btn.textContent='В закладки';
btn.addEventListener('click',function(){var arr=[];try{arr=JSON.parse(localStorage.getItem('sw-kb')||'[]')}catch(e){}
if(arr.indexOf(aid)<0)arr.push(aid);try{localStorage.setItem('sw-kb',JSON.stringify(arr))}catch(e){}
btn.textContent='Добавлено ✓';toast('Статья сохранена в закладки','success');});
h1.parentNode.insertBefore(btn,h1.nextSibling);}}
if(location.pathname==='/kb'){var arr=[];try{arr=JSON.parse(localStorage.getItem('sw-kb')||'[]')}catch(e){}
if(arr.length){var d=document.createElement('div');d.className='card card-tight';
d.innerHTML='<div class="card-head"><h2>Мои закладки</h2></div>'+arr.map(function(id){return '<a class="chip" href="/kb/'+id+'">Статья #'+id+'</a>'}).join('');
var main=document.querySelector('.content');if(main)main.insertBefore(d,main.firstChild.nextSibling);}}
// Language switcher
var langSelect=document.getElementById('langSelect');
if(langSelect){langSelect.addEventListener('change',function(){window.location.href='/set-lang/'+this.value;});}
})();
</script>
</body></html>
"""
T["landing.html"] = """
{% extends "base.html" %}{% import "macros.html" as m with context %}
{% block title %}StudWorks — Студенческие работы на заказ: курсовые, дипломы, рефераты{% endblock %}
{% block meta_description %}Закажите курсовую, диплом, реферат или другую студенческую работу. Безопасная сделка, Hold-платежи, проверенные авторы, гарантия качества.{% endblock %}
{% block meta_keywords %}курсовая работа на заказ, диплом на заказ, реферат на заказ, студенческие работы, помощь студентам, заказать курсовую, автор курсовых, дипломная работа на заказ{% endblock %}
{% block og_title %}StudWorks — Студенческие работы на заказ{% endblock %}
{% block og_description %}Безопасная сделка, проверенные авторы, гарантия качества. Курсовые, дипломы, рефераты.{% endblock %}
{% block structured_data %}
<script type="application/ld+json">
{
  "@context": "https://schema.org",
  "@type": "WebSite",
  "name": "StudWorks",
  "description": "Платформа для заказа студенческих работ",
  "url": "{{ request.url_root }}",
  "potentialAction": {
    "@type": "SearchAction",
    "target": "{{ request.url_root }}search?q={search_term_string}",
    "query-input": "required name=search_term_string"
  }
}
</script>
{% endblock %}
{% block public %}
<div class="mk">
<nav class="mk-nav"><div class="mk-nav-in">
<a class="brand" href="{{ url_for('index') }}" style="padding:0;height:auto;border:0">
<span class="brand-mark">🎓</span><span class="brand-name">StudWorks</span></a>
<div class="mk-links">
<a href="#features">Возможности</a><a href="#flow">Как это работает</a>

</div>
<div class="mk-cta">
<a href="{{ url_for('login') }}">Войти</a>
<a class="mk-btn mk-btn-p" style="padding:10px 18px;font-size:15px; color: black" href="{{ url_for('register') }}">Регистрация</a>
</div>
</div></nav>
<header class="mk-hero"><div class="mk-hero-in">
<div>
<span class="mk-eyebrow">◈ Безопасная сделка · Hold-платежи · Арбитраж</span>
<h1>Академические работы<br>с <em>прозрачной оплатой</em> и контролем сроков</h1>
<p>Платформа связывает заказчиков и проверенных авторов. Средства резервируются при выборе исполнителя и выплачиваются только после приёмки — полностью или по этапам.</p>
<div class="mk-actions">
<a class="mk-btn mk-btn-p" href="{{ url_for('register') }}">Создать аккаунт</a>
</div>
<div class="mk-stats">
<div class="mk-stat"><b class="num">{{ counters.users }}</b><span>участников</span></div>
<div class="mk-stat"><b class="num">{{ counters.authors }}</b><span>авторов</span></div>
<div class="mk-stat"><b class="num">{{ counters.done }}</b><span>работ выполнено</span></div>
<div class="mk-stat"><b class="num">{{ counters.services }}</b><span>услуг в каталоге</span></div>
</div>
</div>
<div class="mk-panel">
<div class="mk-panel-head"><span>Открытые заявки</span><span>обновляется в реальном времени</span></div>
{% for o in latest %}
<div class="mk-row"><div><b>{{ o.title[:46] }}</b><br><span>{{ o.work_type }} · {{ o.customer_name }}</span></div>
<div style="text-align:right"><span class="mk-tag">{{ o.budget|money }}</span><br><span>{{ o.deadline or 'срок уточняется' }}</span></div></div>
{% else %}<div class="mk-row"><div><b>Заявок пока нет</b><br><span>Станьте первым заказчиком</span></div></div>{% endfor %}
<div class="mk-row" style="background:rgba(45,212,191,.13);border-color:rgba(45,212,191,.22)">
<div><b style="color:#5eead4">Средства защищены</b><br><span>Hold до приёмки работы</span></div>
<span class="mk-tag" style="background:rgba(45,212,191,.22);color:#5eead4">Escrow</span></div>
</div>
</div></header>
<section class="mk-sec" id="features">
<h2>Всё для управляемой сделки</h2>
<p class="muted">Финансовая защита, контроль качества и прозрачная коммуникация на каждом этапе.</p>
<div class="mk-grid">
<div class="mk-card"><div class="ic">◍</div><h3>Hold-платежи</h3><p>Бюджет резервируется при выборе автора. Выплата — только после приёмки или решения арбитра.</p></div>
<div class="mk-card"><div class="ic">▤</div><h3>Этапная оплата</h3><p>Разбейте работу на этапы с отдельными суммами и оплачивайте по мере готовности.</p></div>
<div class="mk-card"><div class="ic">◉</div><h3>Команды соавторов</h3><p>Ведущий автор приглашает специалистов и распределяет доли выплаты прозрачно.</p></div>
<div class="mk-card"><div class="ic">⚖</div><h3>Арбитраж споров</h3><p>Администратор изучает материалы и выносит решение: выплата, частичная выплата или возврат.</p></div>
<div class="mk-card"><div class="ic">✓</div><h3>Верификация и тесты</h3><p>Авторы подтверждают квалификацию тестами и получают статус проверенного специалиста.</p></div>
<div class="mk-card"><div class="ic">◔</div><h3>Аналитика и сроки</h3><p>Дашборды, календарь дедлайнов с экспортом ICS и индекс риска по каждому заказу.</p></div>
</div>
</section>
<div class="mk-band"><section class="mk-sec" id="flow" style="padding-top:60px;padding-bottom:60px">
<h2>Как проходит сделка</h2>
<p class="muted">Шесть этапов — от публикации заявки до выплаты исполнителю.</p>
<div class="mk-steps">
<div class="mk-step"><b>Заявка</b><p>Заказчик описывает требования, бюджет и срок.</p></div>
<div class="mk-step"><b>Ставки и торг</b><p>Авторы предлагают условия, возможен встречный оффер.</p></div>
<div class="mk-step"><b>Резерв средств</b><p>Бюджет замораживается, автор приступает к работе.</p></div>
<div class="mk-step"><b>Проверки</b><p>Самопроверка автора и опциональный контроль качества.</p></div>
<div class="mk-step"><b>Приёмка</b><p>Приём, правки в рамках лимита или открытие спора.</p></div>
<div class="mk-step"><b>Выплата</b><p>Средства поступают исполнителям, доступен вывод.</p></div>
</div>
</section></div>
<section class="mk-sec">
<div class="mk-grid" style="grid-template-columns:1.2fr .8fr">
<div>
<h2 style="margin-bottom:16px">Последние публикации</h2>
{% for n in news %}<div class="mk-card" style="margin-bottom:12px;padding:18px">
<h3 style="margin:0"><a href="/news/{{ n.id }}">{{ n.title }}</a></h3></div>
{% else %}<p class="muted">Публикаций пока нет.</p>{% endfor %}
</div>
</div>
</section>
<footer class="mk-foot" style="display:flex;justify-content:space-between;flex-wrap:wrap;gap:14px">
<div>StudWorks · Платформа академических работ с финансовой защитой сделки · {{ counters.users }} участников</div>
<div style="display:flex;gap:14px;font-size:14px">
<a href="/legal/privacy">Политика конфиденциальности</a>
<a href="/legal/terms">Пользовательское соглашение</a>
<a href="/legal/offer">Публичная оферта</a>
<a href="/legal/cookies">Политика cookies</a>
</div>
</footer>
</div>
{% endblock %}
"""
T["auth.html"] = """
{% extends "base.html" %}
{% block public %}
<div class="auth-wrap">
<div class="auth-side">
<a class="brand" href="{{ url_for('index') }}" style="padding:0;height:auto;border:0;margin-bottom:38px">
<span class="brand-mark">🎓</span><span class="brand-name">StudWorks</span></a>
<h2>Профессиональная платформа академических работ</h2>
<p>Финансовая защита сделки, контроль сроков и прозрачная коммуникация между заказчиком и исполнителем.</p>
<ul class="auth-list">
<li><span class="tick">✓</span><span>Резервирование средств до приёмки работы</span></li>
<li><span class="tick">✓</span><span>Поэтапная оплата и команды соавторов</span></li>
<li><span class="tick">✓</span><span>Арбитраж споров с частичным решением</span></li>
<li><span class="tick">✓</span><span>Верификация авторов и тесты квалификации</span></li>
<li><span class="tick">✓</span><span>Аналитика, календарь сроков и экспорт данных</span></li>
</ul>
</div>
<div class="auth-main"><div class="auth-card">
<h1>{{ _('Вход в систему') if mode == 'login' else _('Создание аккаунта') }}</h1>
<p class="muted">{{ _('Введите учётные данные для продолжения') if mode == 'login' else _('Заполните данные для регистрации заказчика') }}</p>
{% if ref and mode == 'register' %}<div class="alert alert-info"><span>◈</span><span>{{ _('Реферальный код') }} <b>{{ ref }}</b>: {{ _('бонус') }} 100 ₽ {{ _('после регистрации') }}</span></div>{% endif %}
<form method="post">{{ csrf() }}<input type="hidden" name="ref" value="{{ ref }}">
<div class="field"><label>{{ _('Логин') }}</label><input name="login" required minlength="3" autofocus autocomplete="username"></div>
{% if mode == 'register' %}
<div class="field"><label>{{ _('Отображаемое имя') }}</label><input name="name" required autocomplete="name"></div>
<!-- Роль скрыта, всегда создается customer -->
{% endif %}
<div class="field"><label>{{ _('Пароль') }}</label><input type="password" name="password" required minlength="6"
autocomplete="{{ 'new-password' if mode == 'register' else 'current-password' }}"></div>
{% if mode == 'register' %}
<div class="field checkline" style="margin:16px 0 20px">
<input type="checkbox" name="consent" id="consent" required>
<label for="consent">{{ _('Я согласен на обработку персональных данных в соответствии с') }} <a href="{{ url_for('privacy') }}" target="_blank">{{ _('Политикой конфиденциальности') }}</a></label>
</div>
{% endif %}
<button class="btn btn-primary btn-block">{{ _('Создать аккаунт') if mode == 'register' else _('Войти') }}</button>
</form>
<p class="muted" style="margin-top:16px">
{% if mode == 'register' %}{{ _('Уже зарегистрированы?') }} <a href="{{ url_for('login') }}">{{ _('Войти') }}</a>
{% else %}{{ _('Нет аккаунта?') }} <a href="{{ url_for('register') }}">{{ _('Создать') }}</a>{% endif %}
· <a href="{{ url_for('index') }}">{{ _('На главную') }}</a></p>
</div></div>
</div>
{% endblock %}
"""
T["dashboard.html"] = """
{% extends "base.html" %}{% import "macros.html" as m with context %}{% block content %}
{% set ob = onboarding(g.user) %}
{% if ob %}<div class="card card-tight"><div class="card-head"><h2>{{ _('Начало работы') }}</h2><span class="muted">{{ ob|length }} {{ _('шага осталось') }}</span></div>
{% for ok, label, url in ob %}<div class="check"><span class="muted">○</span><a href="{{ url }}">{{ label }}</a></div>{% endfor %}</div>{% endif %}
{% if mode == 'customer' %}
<header class="page-head"><div><h1>{{ _('Мои заявки') }}</h1><p class="page-sub">{{ _('Управление заказами, ставками и приёмкой работ') }}</p></div>
<div class="page-actions"><a class="btn btn-ghost" href="{{ url_for('templates') }}">{{ _('Шаблоны') }}</a>
<a class="btn btn-ghost" href="{{ url_for('board_disabled') }}">{{ _('Доска') }}</a>
<a class="btn btn-primary" href="{{ url_for('order_new') }}">＋ {{ _('Новая заявка') }}</a></div></header>
<!-- Расширенные KPI -->
<div class="kpi-grid">
{{ m.kpi(_('В работе'), stats_ext.active, _('активных заказов'), 'pri') }}
{{ m.kpi(_('На проверке'), stats_ext.review, _('ожидают приёмки'), 'amber') }}
{{ m.kpi(_('Завершено'), stats_ext.done, _('успешных сделок'), 'teal') }}
{{ m.kpi(_('Израсходовано'), stats.spent|money, _('за всё время'), 'violet') }}
</div>
<!-- Аналитика: График и Диаграмма -->
<div class="grid-eq" style="margin-bottom:22px">
<div class="card"><div class="card-head"><h2>{{ _('Расходы за 14 дней') }}</h2></div>
{{ m.bars(money_series, '#7c3aed') }}
</div>
<div class="card"><div class="card-head"><h2>{{ _('Статусы заявок') }}</h2></div>
{{ m.donut(parts, grad) }}
</div>
</div>
<!-- Фильтры -->
<div class="card card-tight"><form class="filters" method="get">
<div><label>{{ _('Статус заявки') }}</label><select name="state"><option value="">{{ _('Все статусы') }}</option>
{% for k, s in STATES.items() %}<option value="{{ k }}" {{ 'selected' if request.args.get('state') == k }}>{{ s.label }}</option>{% endfor %}</select></div>
<div style="flex:0"><button class="btn btn-ghost">{{ _('Применить') }}</button></div></form></div>
<!-- Статистика по статусам -->
<div class="card card-tight" style="display:flex;gap:10px;flex-wrap:wrap">
{% for k, s in STATES.items() %}
{% set cnt = items|selectattr('state','equalto',k)|list|length %}
{% if cnt > 0 %}<div class="kv"><span>{{ s.label }}</span><b class="num">{{ cnt }}</b></div>{% endif %}
{% endfor %}
</div>
<!-- Список заявок в стиле плиток -->
<div class="orders-grid">
{% for o in items %}
<a class="order-card" href="{{ url_for('order_detail', oid=o.id) }}">
<div class="order-head">
<div>
<span class="order-id">#{{ o.id }}</span>
<span class="order-title">{{ o.title }}</span>
</div>
<div class="order-meta">
<span class="order-type">{{ o.work_type }}</span>
<span class="order-customer">{{ o.customer_name }}</span>
{% if o.executor_name %}<span class="order-executor">→ {{ o.executor_name }}</span>{% endif %}
</div>
</div>
<div class="order-body">
<div class="order-header-info">
<span class="order-type">{{ o.work_type }}</span>
{% if o.urgent %}<span class="flag flag-urgent sm" title="Срочно">⚡</span>{% endif %}
{% if o.executor_name %}<span class="order-executor">→ {{ o.executor_name }}</span>{% endif %}
</div>
<div class="order-stats">
{% if o.price and o.budget %}
<div class="stat-item">
<span class="stat-label">Бюджет</span>
<span class="stat-value">{{ o.budget|money }}</span>
</div>
{% endif %}
{% if o.price %}
<div class="stat-item">
<span class="stat-label">Цена</span>
<span class="stat-value">{{ o.price|money }}</span>
</div>
{% endif %}
{% if o.paid_amount %}
<div class="stat-item">
<span class="stat-label">Выплачено</span>
<span class="stat-value">{{ o.paid_amount|money }}</span>
</div>
{% endif %}
<div class="stat-item">
<span class="stat-label">Срок</span>
<span class="stat-value">{{ o.deadline or o.promised_date or '—' }}</span>
</div>
{% if o.revisions_left < g.settings.max_revisions %}
<div class="stat-item">
<span class="stat-label">Правки</span>
<span class="stat-value">{{ o.revisions_left }}/{{ g.settings.max_revisions }}</span>
</div>
{% endif %}
</div>
{% if o.description %}
<div class="order-desc">
{{ o.description|md|truncate(200) }}
</div>
{% endif %}
</div>
<div class="order-footer">
<div class="order-status-bar">
<span class="order-state">{{ m.badge(o.state, True) }}</span>
{% if o.state == 'disputed' %}<span class="flag flag-late" title="Оспаривается">⚖</span>{% endif %}
{% if o.state == 'in_progress' %}<span class="flag flag-boost" title="В работе">⚙</span>{% endif %}
{% if o.state == 'executor_review' %}<span class="flag flag-boost" title="На проверке">🔍</span>{% endif %}
</div>
<div class="order-actions">
{% if is_boosted(o) %}<span class="flag flag-boost" title="Продвигается">▲</span>{% endif %}
{% if is_overdue(o) %}<span class="flag flag-late" title="Просрочка">⚠</span>{% endif %}
</div>
</div>
</a>
{% else %}{{ m.empty('▤', 'Заявок пока нет', 'Создать первую заявку', url_for('order_new')) }}{% endfor %}
</div>
{{ m.pager(page, pages) }}
{% elif mode == 'executor' %}
<header class="page-head"><div><h1>Рабочее пространство</h1><p class="page-sub">Рынок заявок и ваши активные заказы</p></div>
<div class="page-actions">
<a class="btn btn-ghost" href="{{ url_for('board_disabled') }}">Доска</a>
<a class="btn btn-primary" href="{{ url_for('service_new_disabled') }}">＋ Новая услуга</a></div></header>
<div class="kpi-grid">
{{ m.kpi('В работе', stats.active, 'активных заказов', 'amber') }}
{{ m.kpi('Завершено', stats.done, 'выполнено работ', 'teal') }}
{{ m.kpi('Заработано', stats.earned|money, 'выплаты получены', 'pri') }}
{{ m.kpi('Рейтинг', stats.rating or '—', 'средняя оценка', 'violet') }}
</div>
<div class="grid"><div>
<div class="card card-tight"><div class="card-head"><h2>Рынок заявок</h2><span class="muted num">{{ total }} доступно</span></div>
<form class="filters" method="get">
<div style="flex:2"><label>Поиск</label><input name="q" value="{{ request.args.get('q','') }}" placeholder="Тема, предмет или тег"></div>
<div><label>Тип работы</label><select name="type"><option value="">Все типы</option>{% for t in WORK_TYPES %}
<option {{ 'selected' if request.args.get('type') == t }}>{{ t }}</option>{% endfor %}</select></div>
<div><label>Бюджет от</label><input name="min" type="number" value="{{ request.args.get('min','') }}"></div>
<div><label>до</label><input name="max" type="number" value="{{ request.args.get('max','') }}"></div>
<div><label>Сортировка</label><select name="sort"><option value="new">Сначала новые</option>
<option value="budget_desc" {{ 'selected' if request.args.get('sort') == 'budget_desc' }}>Дороже</option>
<option value="budget_asc" {{ 'selected' if request.args.get('sort') == 'budget_asc' }}>Дешевле</option>
<option value="deadline" {{ 'selected' if request.args.get('sort') == 'deadline' }}>По сроку</option></select></div>
<div style="flex:0"><button class="btn btn-ghost">Найти</button></div></form>
<form method="post" action="{{ url_for('search_save_disabled') }}" class="inline-form" style="margin-top:12px">{{ csrf() }}
{% for k in ['q','type','min','max','sort'] %}<input type="hidden" name="{{ k }}" value="{{ request.args.get(k,'') }}">{% endfor %}
<input name="name" placeholder="Сохранить этот фильтр как…"><button class="btn btn-sm btn-ghost">Сохранить</button></form></div>
{% for o in items %}{{ m.order_row(o, invited) }}{% else %}{{ m.empty('⌕', 'По заданным условиям заявок не найдено') }}{% endfor %}
{{ m.pager(page, pages) }}
<div class="card-head" style="margin-top:26px"><h2>Мои заказы</h2><a class="btn btn-sm btn-ghost" href="{{ url_for('board_disabled') }}">Открыть доску</a></div>
{% for o in my %}{{ m.order_row(o) }}{% else %}{{ m.empty('▥', 'Назначенных заказов пока нет') }}{% endfor %}
</div><div class="sticky">
<div class="card card-tight"><div class="card-head"><h2>Ведущие авторы</h2></div>
{% for t in top %}<div class="kv"><span><a href="{{ url_for('profile', uid=t.id) }}">{{ t.name }}</a> {{ m.vbadge(t) }}</span>
<span class="stars">{{ t.rating|stars }}</span></div>{% else %}<p class="muted">Оценок пока нет.</p>{% endfor %}
<a class="btn btn-sm btn-ghost btn-block" style="margin-top:12px" href="{{ url_for('authors') }}">Весь каталог авторов</a></div>
<div class="card card-tight"><div class="card-head"><h2>Витрина услуг</h2></div>
<p class="muted">Публикуйте предложения с фиксированной ценой — заказчики оформляют их в один клик.</p>
<a class="btn btn-primary btn-block" href="{{ url_for('service_new_disabled') }}">Создать услугу</a>
<div class="card card-tight"><div class="card-head"><h2>Квалификация</h2></div>
<p class="muted">Пройдите тесты, чтобы получить отметку в профиле и повысить доверие заказчиков.</p>
</div>
</div></div>
{% else %}
<header class="page-head"><div><h1>Все заявки платформы</h1><p class="page-sub">Мониторинг сделок и состояний</p></div>
<div class="page-actions"><a class="btn btn-ghost" href="{{ url_for('admin_panel') }}">Панель администратора</a>
<a class="btn btn-ghost" href="{{ url_for('stats_disabled') }}">Аналитика</a></div></header>
<div class="card card-tight"><form class="filters" method="get">
<div style="flex:2"><label>Поиск</label><input name="q" value="{{ request.args.get('q','') }}" placeholder="Тема, предмет, тег"></div>
<div><label>Статус</label><select name="state"><option value="">Все статусы</option>{% for k, s in STATES.items() %}
<option value="{{ k }}" {{ 'selected' if request.args.get('state') == k }}>{{ s.label }}</option>{% endfor %}</select></div>
<div style="flex:0"><button class="btn btn-ghost">Применить</button></div></form></div>
{% for o in items %}{{ m.order_row(o) }}{% else %}{{ m.empty('▤', 'Заявок нет') }}{% endfor %}
{{ m.pager(page, pages) }}
{% endif %}
{% endblock %}
"""
T["overview.html"] = """
{% extends "base.html" %}{% import "macros.html" as m with context %}{% block content %}
<header class="page-head"><div><h1>Обзор</h1><p class="page-sub">Ключевые показатели, дедлайны и активность</p></div>
<div class="page-actions">
{% if g.user.role == 'customer' %}<a class="btn btn-primary" href="{{ url_for('order_new') }}">＋ Новая заявка</a>{% endif %}
{% if g.user.role == 'executor' %}<a class="btn btn-primary" href="{{ url_for('service_new_disabled') }}">＋ Новая услуга</a>{% endif %}
<a class="btn btn-ghost" href="{{ url_for('board_disabled') }}">Доска</a>
<a class="btn btn-ghost" href="{{ url_for('calendar_view_disabled') }}">Календарь</a>
<a class="btn btn-ghost" href="{{ url_for('notifications_digest') }}">Дайджест</a></div></header>
<div class="kpi-grid">
{{ m.kpi('Активные заказы', active, 'в работе', 'pri') }}
{{ m.kpi('Завершено', done, 'успешно', 'teal') }}
{{ m.kpi(money_label, money|money, 'за всё время', 'violet') }}
{{ m.kpi('Резерв Hold', g.user.held|money, 'заморожено', 'amber') }}
{% if g.user.role != 'admin' %}{{ m.kpi('Рейтинг', rating or '—', cnt ~ ' отзывов', 'teal') }}{% endif %}
</div>
<div class="grid"><div>
<div class="card"><div class="card-head"><h2>Последние заказы</h2><a class="btn btn-sm btn-ghost" href="{{ url_for('index') }}">Все заявки</a></div>
{% for o in orders %}{{ m.order_row(o) }}{% else %}<p class="muted">Заказов нет.</p>{% endfor %}</div>
<div class="card"><div class="card-head"><h2>Лента активности</h2></div>
{% for e in events %}<div class="event"><span class="when num">{{ e.created_at|dt }}</span>
<span><b>{{ e.actor or 'Система' }}</b> — {{ e.text }}
<div class="muted">Заказ #{{ e.order_id }} · {{ e.order_title }}</div></span></div>
{% else %}<p class="muted">Событий нет.</p>{% endfor %}</div>
</div><div class="sticky">
<div class="card card-tight"><div class="card-head"><h2>Ближайшие дедлайны</h2><span class="muted">7 дней</span></div>
{% for o in deadlines %}<div class="kv"><span><a href="{{ url_for('order_detail', oid=o.id) }}">#{{ o.id }} {{ o.title[:26] }}</a></span>
<b class="num">{{ o.promised_date }}{% if is_overdue(o) %} ⚠{% endif %}</b></div>
{% else %}<p class="muted">Ближайших дедлайнов нет.</p>{% endfor %}</div>
<div class="card card-tight"><div class="card-head"><h2>Уведомления</h2></div>
{% for n in notifs %}<div class="kv"><span>{{ n.text[:52] }}</span><span class="muted num">{{ n.created_at|dt }}</span></div>
{% else %}<p class="muted">Уведомлений нет.</p>{% endfor %}
<a class="btn btn-sm btn-ghost btn-block" style="margin-top:12px" href="{{ url_for('notifications') }}">Все уведомления</a></div>
<div class="card card-tight"><div class="card-head"><h2>Ведущие авторы</h2></div>
{% for t in top %}<div class="kv"><span><a href="{{ url_for('profile', uid=t.id) }}">{{ t.name }}</a> {{ m.vbadge(t) }}</span>
<span class="stars">{{ t.rating|stars }}</span></div>{% else %}<p class="muted">Оценок нет.</p>{% endfor %}</div>
{% if g.user.role == 'admin' %}<div class="card card-tight"><div class="card-head"><h2>Объём данных</h2></div>
{% for t, c in counts.items() %}<div class="kv"><span>{{ t }}</span><b class="num">{{ c }}</b></div>{% endfor %}</div>{% endif %}
</div></div>
{% endblock %}
"""
T["order.html"] = """
{% extends "base.html" %}{% import "macros.html" as m with context %}
{% block title %}#{{ o.id }} {{ o.title }} — StudWorks{% endblock %}
{% block meta_description %}Заказ #{{ o.id }}: {{ o.title }}. {{ o.work_type }}{% if o.subject %}, {{ o.subject }}{% endif %}. Бюджет {{ o.price|money if o.price else o.budget|money }}.{% endblock %}
{% block meta_keywords %}{{ o.work_type }}, студенческая работа, заказ {{ o.work_type }}{% if o.subject %}, {{ o.subject }}{% endif %}{% endblock %}
{% block og_title %}#{{ o.id }} {{ o.title }}{% endblock %}
{% block og_description %}{{ o.work_type }}{% if o.subject %} · {{ o.subject }}{% endif %} · {{ o.price|money if o.price else o.budget|money }}{% endblock %}
{% block structured_data %}
<script type="application/ld+json">
{
  "@context": "https://schema.org",
  "@type": "Service",
  "name": "{{ o.title }}",
  "description": "{{ o.description[:200] }}",
  "serviceType": "{{ o.work_type }}",
  "offers": {
    "@type": "Offer",
    "price": "{{ o.price if o.price else o.budget }}",
    "priceCurrency": "RUB",
    "availability": "https://schema.org/InStock"
  }
}
</script>
{% endblock %}
{% block content %}
{% set u = g.user %}{% set is_customer = u.id == o.customer_id %}
{% set is_exec = o.executor_id and u.id == o.executor_id %}{% set is_admin = u.role == 'admin' %}
<header class="page-head">
<div><h1><span class="muted num">#{{ o.id }}</span> {{ o.title }}</h1>
<p class="page-sub">{{ o.work_type }}{% if o.subject %} · {{ o.subject }}{% endif %} ·
заказчик <a href="{{ url_for('profile', uid=o.customer_id) }}">{{ o.customer_name }}</a>
{% if o.executor_name %} · исполнитель <a href="{{ url_for('profile', uid=o.executor_id) }}">{{ o.executor_name }}</a>{% endif %}
· создана {{ o.created_at|dt }}</p>
<div style="margin-top:10px">{{ m.tagchips(o) }}</div></div>
<div class="page-actions">
{% if is_boosted(o) %}<span class="flag flag-boost">Продвигается</span>{% endif %}
{% if o.urgent %}<span class="flag flag-urgent">Срочно</span>{% endif %}
{% if is_overdue(o) %}<span class="flag flag-late">Просрочка</span>{% endif %}
{{ m.badge(o.state) }}</div>
</header>
{{ m.stepper(o) }}
<div class="card card-tight" style="display:flex;gap:10px;flex-wrap:wrap;align-items:center">
<button class="btn btn-sm btn-ghost" data-copy="{{ url_for('order_detail', oid=o.id, _external=True) }}">Копировать ссылку</button>
{% if o.state == 'completed' %}<a class="btn btn-sm btn-ghost" href="{{ url_for('receipt', oid=o.id) }}">Чек сделки</a>{% endif %}
<form method="post" action="{{ url_for('fav_toggle', oid=o.id) }}">{{ csrf() }}
<button class="btn btn-sm btn-ghost">{{ '★ В избранном' if is_fav else '☆ В избранное' }}</button></form>
{% if is_customer and o.state == 'bidding' %}
<a class="btn btn-sm btn-ghost" href="{{ url_for('order_edit', oid=o.id) }}">Редактировать</a>
<form method="post" action="{{ url_for('order_boost', oid=o.id) }}" data-confirm="Продвинуть заявку за {{ g.settings.boost_price|money }} на {{ g.settings.boost_days }} дн.?">{{ csrf() }}
</form>{% endif %}
{% if is_customer and o.state in ['completed','cancelled'] %}
<form method="post" action="{{ url_for('order_clone', oid=o.id) }}">{{ csrf() }}
<button class="btn btn-sm btn-ghost">Повторить заявку</button></form>{% endif %}
<div style="margin-left:auto">{{ m.report_btn('order', o.id) }}</div>
</div>
<div class="grid"><div>
<div class="card">
<h3 style="margin:10px 0 14px">{{ o.state }}</h3>
<div class="kpi-grid" style="margin-bottom:18px">
<div class="card">
<h4 style="margin:0 0 6px">Бюджет</h4>
<b class="num" style="font-size:24px">{{ o.budget|money }}</b>
<div class="muted">Максимальная сумма заказа</div>
</div>
<div class="card">
<h4 style="margin:0 0 6px">Цена</h4>
{% if o.price %}<b class="num" style="font-size:24px">{{ o.price|money }}</b>{% else %}<span class="muted">-</span>{% endif %}
<div class="muted">Финальная цена</div>
</div>
<div class="card">
<h4 style="margin:0 0 6px">Выплачено</h4>
<b class="num" style="font-size:24px">{{ o.paid_amount|money }}</b>
<div class="muted">Из них {{ '%.0f'|format((o.paid_amount/o.price*100) if o.price else 0) }}% выплачено</div>
</div>
</div>
<div class="tabs">
<button data-tab="overview" class="active">Задание</button>
<button data-tab="milestones">Этапы <span class="muted num">{{ milestones|length }}</span></button>
<button data-tab="team">Команда <span class="muted num">{{ team|length }}</span></button>
<button data-tab="bids">Ставки <span class="muted num">{{ bids|length }}</span></button>
<button data-tab="files">Файлы <span class="muted num">{{ files|length }}</span></button>
<button data-tab="chat">Обсуждение <span class="muted num">{{ msgs|length }}</span></button>
<button data-tab="history">История</button>
</div>
<div class="tabpane active" id="tab-overview">
<h2 style="margin-bottom:12px">Техническое задание</h2>
<div class="md">{{ o.description|md }}</div>
{% if o.result_link or o.result_note or o.antiplagiat is not none %}
<hr style="border:0;border-top:1px solid var(--line);margin:20px 0">
<h2 style="margin-bottom:12px">Результат работы</h2>
{% if o.antiplagiat is not none %}<div class="kv"><span>Уникальность текста</span><b class="num">{{ '%.0f'|format(o.antiplagiat) }}%</b></div>{% endif %}
{% if o.result_link %}<p style="margin-top:10px"><a href="{{ o.result_link }}" target="_blank" rel="noopener">{{ o.result_link }}</a></p>{% endif %}
{% if o.result_note %}<div class="md">{{ o.result_note|md }}</div>{% endif %}{% endif %}
{% if pending_ext %}<div class="alert alert-warn" style="margin-top:18px"><span>⏱</span><div>
<b>Запрос продления на {{ pending_ext.days }} дн.</b><div>{{ pending_ext.reason }}</div>
{% if is_customer %}<form method="post" action="{{ url_for('extension_decide', eid=pending_ext.id) }}" style="margin-top:11px;display:flex;gap:9px">{{ csrf() }}
<button class="btn btn-sm btn-ok" name="decision" value="approve">Одобрить</button>
<button class="btn btn-sm btn-danger" name="decision" value="reject">Отклонить</button></form>
{% else %}<div class="muted" style="margin-top:5px">Ожидает решения заказчика</div>{% endif %}</div></div>{% endif %}
{% if exts %}<details class="mini"><summary>История продлений ({{ exts|length }})</summary>
{% for e in exts %}<div class="kv"><span>+{{ e.days }} дн. — {{ e.reason }}</span>
<span class="muted">{{ e.status }}{% if e.decided_at %} · {{ e.decided_at|dt }}{% endif %}</span></div>{% endfor %}</details>{% endif %}
{% if o.state == 'completed' %}
<hr style="border:0;border-top:1px solid var(--line);margin:20px 0">
<h2 style="margin-bottom:12px">Отзывы по сделке</h2>
{% for r in reviews %}{{ m.review_block(r, can_reply=(r.target_id == u.id)) }}{% else %}<p class="muted">Отзывов пока нет.</p>{% endfor %}
{% if (is_customer or is_exec) and not my_review %}
<form method="post" action="{{ url_for('leave_review', oid=o.id) }}" style="margin-top:14px">{{ csrf() }}
<label>Оценка {{ 'исполнителя' if is_customer else 'заказчика' }}</label>
<select name="stars">{% for i in [5,4,3,2,1] %}<option value="{{ i }}">{{ '★' * i }} — {{ i }}</option>{% endfor %}</select>
<label>Комментарий</label><textarea name="comment" rows="3" placeholder="Опишите опыт сотрудничества"></textarea>
<button class="btn btn-primary">Опубликовать отзыв</button></form>{% endif %}{% endif %}
{% if similar %}<hr style="border:0;border-top:1px solid var(--line);margin:20px 0">
<h2 style="margin-bottom:12px">Похожие заявки</h2>
{% for s in similar %}<div class="kv"><span><a href="{{ url_for('order_detail', oid=s.id) }}">#{{ s.id }} {{ s.title }}</a></span>
<b class="num">{{ s.budget|money }}</b></div>{% endfor %}{% endif %}
</div>
<div class="tabpane" id="tab-milestones">
{% if o.price %}
<div class="kv"><span>Выплачено по этапам</span><b class="num">{{ o.paid_amount|money }} из {{ o.price|money }}</b></div>
<div class="progress"><i style="width:{{ (100 * (o.paid_amount or 0) / o.price)|round(1) }}%"></i></div>{% endif %}
{% for ms in milestones %}<div class="milestone">
<div class="milestone-head"><b>{{ ms.title }}</b>
<span class="pill sm {{ 'st-completed' if ms.status == 'paid' else 'st-customer_review' if ms.status == 'submitted' else 'st-bidding' }}">
<i class="dot"></i>{{ {'pending':'ожидает','submitted':'сдан','paid':'оплачен'}[ms.status] }}</span></div>
<div class="muted num">{{ ms.amount|money }}{% if ms.due_date %} · срок {{ ms.due_date }}{% endif %}</div>
{% if ms.result_link %}<p style="margin:9px 0 0"><a href="{{ ms.result_link }}" target="_blank" rel="noopener">{{ ms.result_link }}</a></p>{% endif %}
{% if ms.result_note %}<div class="md" style="margin-top:8px">{{ ms.result_note|md }}</div>{% endif %}
{% if is_exec and ms.status == 'pending' and o.state in ['in_progress','executor_review','customer_review','revision'] %}
<form method="post" action="{{ url_for('milestone_submit', mid=ms.id) }}" enctype="multipart/form-data" style="margin-top:12px">{{ csrf() }}
<label>Файл этапа</label><input type="file" name="file">
<label>Ссылка на результат</label><input name="result_link" placeholder="https://…">
<label>Комментарий</label><textarea name="result_note" rows="2"></textarea>
<button class="btn btn-sm btn-primary">Сдать этап</button></form>{% endif %}
{% if is_customer and ms.status == 'submitted' %}<div style="display:flex;gap:9px;margin-top:12px;flex-wrap:wrap">
<form method="post" action="{{ url_for('milestone_approve', mid=ms.id) }}" data-confirm="Принять и оплатить этап {{ ms.amount|money }}?">{{ csrf() }}
<button class="btn btn-sm btn-ok">Принять и оплатить</button></form>
<form method="post" action="{{ url_for('milestone_reject', mid=ms.id) }}" style="display:flex;gap:7px">{{ csrf() }}
<input name="note" placeholder="Причина возврата" style="margin:0;width:190px">
<button class="btn btn-sm btn-danger">Вернуть</button></form></div>{% endif %}
</div>{% else %}<p class="muted">Этапы не заданы. Разбейте работу на части для поэтапной оплаты.</p>{% endfor %}
{% if is_customer and o.state in ['assigned','in_progress'] %}
<form method="post" action="{{ url_for('milestone_add', oid=o.id) }}" style="margin-top:16px">{{ csrf() }}
<h2 style="margin-bottom:12px">Добавить этап</h2>
<div class="field"><label>Название этапа</label><input name="title" placeholder="Например: Теоретическая глава" required></div>
<div class="form-grid">
<div class="field"><label>Сумма, ₽</label><input type="number" name="amount" min="1" step="0.01" required></div>
<div class="field"><label>Срок этапа</label><input type="date" name="due_date"></div></div>
<button class="btn btn-primary">Добавить этап</button></form>{% endif %}
</div>
<div class="tabpane" id="tab-team">
<div class="table-wrap"><table><thead><tr><th>Участник</th><th>Роль</th><th>Статус</th><th>Доля</th><th></th></tr></thead><tbody>
{% for tm in team %}<tr>
<td><span style="display:flex;align-items:center;gap:11px">{{ m.avatar({'id': tm.user_id, 'name': tm.name}, 30) }}
<a href="{{ url_for('profile', uid=tm.user_id) }}">{{ tm.name }}</a></span></td>
<td>{{ 'Ведущий' if tm.role == 'lead' else 'Соавтор' }}</td>
<td><span class="pill sm {{ 'st-completed' if tm.status == 'accepted' else 'st-customer_review' }}">{{ tm.status }}</span></td>
<td class="num"><b>{{ tm.share_pct }}%</b></td>
<td>{% if is_exec and tm.role == 'co' %}<form method="post" action="{{ url_for('team_remove', mid=tm.id) }}">{{ csrf() }}
<button class="btn btn-sm btn-danger">Исключить</button></form>{% endif %}
{% if tm.user_id == u.id and tm.status == 'pending' %}
<form method="post" action="{{ url_for('team_respond', mid=tm.id) }}" style="display:flex;gap:7px">{{ csrf() }}
<button class="btn btn-sm btn-ok" name="decision" value="accept">Принять</button>
<button class="btn btn-sm btn-danger" name="decision" value="decline">Отклонить</button></form>{% endif %}</td>
</tr>{% else %}<tr><td colspan="5" class="muted">Команда не сформирована.</td></tr>{% endfor %}</tbody></table></div>
{% if is_exec and o.state in ['assigned','in_progress'] %}
<form method="post" action="{{ url_for('team_invite', oid=o.id) }}" style="margin-top:16px">{{ csrf() }}
<h2 style="margin-bottom:12px">Пригласить соавтора</h2>
<div class="form-grid">
<div class="field"><label>Логин исполнителя</label><input name="login" required></div>
<div class="field"><label>Доля выплаты, %</label><input type="number" name="share" min="1" max="95" required></div></div>
<div class="field-hint">Ведущему автору должно оставаться не менее 5% выплаты.</div>
<button class="btn btn-primary">Отправить приглашение</button></form>{% endif %}
</div>
<div class="tabpane" id="tab-bids">
{% if bids %}<div class="table-wrap"><table>
<thead><tr><th>Исполнитель</th><th>Цена</th><th>Срок</th><th>Комментарий</th><th>Статус</th><th></th></tr></thead><tbody>
{% for b in bids %}<tr>
<td><a href="{{ url_for('profile', uid=b.executor_id) }}">{{ b.executor_name }}</a> {{ m.vbadge(b) }}</td>
<td class="num"><b>{{ b.price|money }}</b>{% if b.status == 'countered' %}<div class="muted num">оффер: {{ b.counter_price|money }}</div>{% endif %}</td>
<td class="num">{{ b.days }} дн.{% if b.status == 'countered' %}<div class="muted num">оффер: {{ b.counter_days }}</div>{% endif %}</td>
<td class="muted">{{ b.comment }}</td>
<td><span class="pill sm {{ 'st-completed' if b.status == 'accepted' else 'st-cancelled' if b.status in ['rejected','withdrawn'] else 'st-customer_review' if b.status == 'countered' else 'st-pending' if b.status == 'payment_pending' else 'st-bidding' }}">{{ BID_STATUS[b.status] }}</span></td>
<td>{% if is_customer and o.state == 'bidding' and b.status == 'pending' %}
<form method="post" action="{{ url_for('accept_bid', oid=o.id, bid_id=b.id) }}" data-confirm="Принять ставку {{ b.price|money }}? Средства будут зарезервированы.">{{ csrf() }}
<button class="btn btn-sm btn-ok">Принять</button></form>
<details class="mini"><summary>Встречное предложение</summary>
<form method="post" action="{{ url_for('bid_counter', bid_id=b.id) }}">{{ csrf() }}
<input type="number" name="price" min="1" step="0.01" placeholder="Ваша цена, ₽" required>
<input type="number" name="days" min="1" placeholder="Срок, дней" required>
<button class="btn btn-sm btn-ghost">Отправить оффер</button></form></details>{% elif is_customer and o.state == 'bidding' and b.status == 'payment_pending' %}
<div class="alert alert-info" style="margin:0 10px 0 0"><span>⏳</span><div>
Ожидание оплаты...
<form method="post" action="{{ url_for('pay_bid', oid=o.id, bid_id=b.id) }}" style="display:inline-block;margin-top:8px">{{ csrf() }}
<button class="btn btn-sm btn-primary">Перейти к оплате</button></form>
</div></div>{% endif %}
{% if u.id == b.executor_id and b.status == 'countered' and o.state == 'bidding' %}
<form method="post" action="{{ url_for('bid_counter_respond', bid_id=b.id) }}" style="display:flex;gap:7px">{{ csrf() }}
<button class="btn btn-sm btn-ok" name="decision" value="accept">Принять</button>
<button class="btn btn-sm btn-danger" name="decision" value="decline">Отклонить</button></form>{% endif %}
{% if u.id == b.executor_id and o.state == 'bidding' and b.status in ['pending','countered'] %}
<form method="post" action="{{ url_for('bid_withdraw', bid_id=b.id) }}">{{ csrf() }}
<button class="btn btn-sm btn-ghost">Отозвать</button></form>{% endif %}</td>
</tr>{% endfor %}</tbody></table></div>
{% else %}<p class="muted">Ставок пока нет.</p>{% endif %}
{% if u.role == 'executor' and o.state == 'bidding' %}
{% if my_bid %}<div class="alert alert-info" style="margin-top:16px"><span>◈</span><div>
Ваша ставка: <b class="num">{{ my_bid.price|money }}</b>, {{ my_bid.days }} дн.
{% if my_bid.status == 'countered' %} Заказчик предложил {{ my_bid.counter_price|money }} / {{ my_bid.counter_days }} дн. — ответьте в таблице.{% endif %}</div></div>
{% else %}<form method="post" action="{{ url_for('place_bid', oid=o.id) }}" style="margin-top:16px">{{ csrf() }}
<h2 style="margin-bottom:12px">Сделать ставку</h2>
<div class="form-grid">
<div class="field"><label>Цена, ₽</label><input type="number" name="price" min="1" step="0.01" required></div>
<div class="field"><label>Срок, дней</label><input type="number" name="days" min="1" required></div></div>
<div class="field"><label>Комментарий</label><input name="comment" placeholder="Опыт, гарантии, что входит в стоимость"></div>
<button class="btn btn-primary">Отправить ставку</button></form>{% endif %}{% endif %}
</div>
<div class="tabpane" id="tab-files">
{% for f in files %}<div class="file">
<span><span class="pill sm st-assigned">{{ KINDS[f.kind] }}</span>
<a href="{{ url_for('download_file', fid=f.id) }}" style="margin-left:10px">{{ f.orig_name }}</a>
{% if f.orig_name|ext in IMG_EXT %}<a href="{{ url_for('preview_file', fid=f.id) }}" target="_blank">
<img class="thumb" src="{{ url_for('preview_file', fid=f.id) }}" alt="Предпросмотр"></a>{% endif %}</span>
<span class="muted num">{{ f.uploader }} · {{ f.created_at|dt }}</span></div>
{% else %}<p class="muted">Файлы не прикреплены.</p>{% endfor %}
<form method="post" action="{{ url_for('attach_file', oid=o.id) }}" enctype="multipart/form-data" style="margin-top:16px">{{ csrf() }}
<label>Прикрепить файл</label>
<div style="display:flex;gap:10px"><input type="file" name="file" required style="margin:0">
<button class="btn btn-ghost">Загрузить</button></div></form>
</div>
<div class="tabpane" id="tab-chat" data-last="{{ msgs[-1].id if msgs else 0 }}" data-oid="{{ o.id }}">
<div class="msg-list">{% for m2 in msgs %}
<div class="msg {{ 'mine' if m2.user_id == u.id }}">
<div><span class="who">{{ m2.name }}</span> <span class="when num">{{ m2.created_at|dt }}</span></div>
<div>{{ m2.text }}</div></div>
{% else %}<p class="muted">Сообщений пока нет.</p>{% endfor %}</div>
<form method="post" action="{{ url_for('post_message', oid=o.id) }}" style="margin-top:14px">{{ csrf() }}
<textarea name="text" rows="3" required placeholder="Сообщение участникам сделки"></textarea>
<button class="btn btn-primary">Отправить</button></form>
</div>
<div class="tabpane" id="tab-history">
{% for e in events %}<div class="event"><span class="when num">{{ e.created_at|dt }}</span>
<span><b>{{ e.actor or 'Система' }}</b> — {{ e.text }}
{% if e.to_state %}{{ m.badge(e.to_state, True) }}{% endif %}</span></div>
{% else %}<p class="muted">История пуста.</p>{% endfor %}
</div>
</div>
</div>
<div class="sticky" data-order-side>
<div class="card card-tight">
<div class="card-head"><h2>Параметры сделки</h2>{{ m.badge(o.state, True) }}</div>
<p class="muted" style="margin-bottom:14px">{{ STATES[o.state].hint }}</p>
<div class="kv"><span>Бюджет заказчика</span><b class="num">{{ o.budget|money }}</b></div>
{% if o.price %}<div class="kv"><span>Цена сделки</span><b class="num">{{ o.price|money }}</b></div>
<div class="kv"><span>Выплачено</span><b class="num">{{ o.paid_amount|money }}</b></div>
<div class="kv"><span>Остаток резерва</span><b class="num">{{ (o.price - o.paid_amount)|money }}</b></div>{% endif %}
<div class="kv"><span>Желаемый срок</span><b class="num">{{ o.deadline or '—' }}</b></div>
{% if o.promised_date %}<div class="kv"><span>Обещанный срок</span><b class="num">{{ o.promised_date }}{% if is_overdue(o) %} ⚠{% endif %}</b></div>{% endif %}
<div class="kv"><span>Лимит правок</span><b class="num">{{ o.revisions_left }} / {{ g.settings.max_revisions }}</b></div>
{% if o.state == 'customer_review' and o.review_deadline %}
<div class="alert alert-warn" style="margin-top:14px"><span>⏱</span><div>
<b>Авто-приёмка через <span class="countdown" data-deadline="{{ o.review_deadline }}"></span></b>
<div class="muted num">{{ o.review_deadline|dt }}</div></div></div>{% endif %}
</div>
<div class="card card-tight actions">
<div class="card-head"><h2>Доступные действия</h2></div>
{% if is_customer and o.state == 'bidding' %}
<form method="post" action="{{ url_for('cancel_order', oid=o.id) }}" data-confirm="Отменить заявку?">{{ csrf() }}
<button class="btn btn-danger btn-block">Отменить заявку</button></form>
<p class="muted">Примите ставку во вкладке «Ставки» — средства будут зарезервированы.</p>{% endif %}
{% if is_customer and o.state == 'customer_review' %}
<form method="post" action="{{ url_for('accept_work', oid=o.id) }}" data-confirm="Принять работу? Остаток резерва будет выплачен исполнителям.">{{ csrf() }}
<button class="btn btn-ok btn-block">Принять работу и выплатить</button></form>
{% if o.revisions_left > 0 %}<form method="post" action="{{ url_for('request_revision', oid=o.id) }}">{{ csrf() }}
<label>Запросить правки (осталось {{ o.revisions_left }})</label>
<textarea name="comment" rows="3" required placeholder="Что необходимо исправить"></textarea>
<button class="btn btn-ghost btn-block">Отправить на доработку</button></form>
{% else %}<div class="alert alert-warn"><span>!</span><span>Лимит правок исчерпан</span></div>{% endif %}
<form method="post" action="{{ url_for('open_dispute', oid=o.id) }}" enctype="multipart/form-data">{{ csrf() }}
<label>Открыть спор</label><textarea name="reason" rows="3" required placeholder="Опишите суть претензии"></textarea>
<label>Материалы (необязательно)</label><input type="file" name="file">
<button class="btn btn-danger btn-block">Передать арбитру</button></form>{% endif %}
{% if is_customer and o.state in ['assigned','in_progress','executor_review','admin_review','revision','disputed'] %}
<p class="muted">Отмена после принятия ставки недоступна. Дождитесь сдачи и при необходимости откройте спор.</p>{% endif %}
{% if is_exec and o.state == 'assigned' %}<form method="post" action="{{ url_for('start_work', oid=o.id) }}">{{ csrf() }}
<button class="btn btn-primary btn-block">Приступить к работе</button></form>{% endif %}
{% if is_exec and o.state == 'in_progress' %}
<form method="post" action="{{ url_for('submit_draft', oid=o.id) }}" enctype="multipart/form-data">{{ csrf() }}
<label>Сдать черновик на самопроверку</label>
<input type="file" name="file"><input name="result_link" placeholder="Ссылка на результат">
<input name="antiplagiat" type="number" min="0" max="100" placeholder="Уникальность, %">
<textarea name="result_note" rows="2" placeholder="Комментарий к результату"></textarea>
<button class="btn btn-primary btn-block">Загрузить черновик</button></form>{% endif %}
{% if is_exec and o.state == 'executor_review' %}
<form method="post" action="{{ url_for('ready', oid=o.id) }}">{{ csrf() }}
<button class="btn btn-ok btn-block">Передать заказчику</button></form>
<form method="post" action="{{ url_for('to_admin', oid=o.id) }}">{{ csrf() }}
<button class="btn btn-ghost btn-block">На контроль качества</button></form>
<form method="post" action="{{ url_for('rework', oid=o.id) }}">{{ csrf() }}
<button class="btn btn-ghost btn-block">Вернуть в работу</button></form>{% endif %}
{% if is_exec and o.state == 'revision' %}
<form method="post" action="{{ url_for('send_fix', oid=o.id) }}" enctype="multipart/form-data">{{ csrf() }}
<label>Исправленная версия</label><input type="file" name="file">
<input name="result_link" placeholder="Ссылка">
<input name="antiplagiat" type="number" min="0" max="100" placeholder="Уникальность, %">
<textarea name="result_note" rows="2" placeholder="Что исправлено"></textarea>
<button class="btn btn-primary btn-block">Отправить исправленное</button></form>{% endif %}
{% if is_exec and o.state in WORK_STATES and not pending_ext %}
<form method="post" action="{{ url_for('extension_request', oid=o.id) }}">{{ csrf() }}
<label>Запросить продление срока</label>
<div class="form-grid"><div class="field"><input type="number" name="days" min="1" placeholder="Дней" required></div>
<div class="field"><input name="reason" placeholder="Причина" required></div></div>
<button class="btn btn-ghost btn-block">Отправить запрос</button></form>{% endif %}
{% if is_admin and o.state == 'admin_review' %}
<form method="post" action="{{ url_for('admin_approve', oid=o.id) }}">{{ csrf() }}
<button class="btn btn-ok btn-block">Одобрить и передать заказчику</button></form>
<form method="post" action="{{ url_for('admin_return', oid=o.id) }}">{{ csrf() }}
<label>Замечания по качеству</label><textarea name="comment" rows="3"></textarea>
<button class="btn btn-danger btn-block">Вернуть исполнителю</button></form>{% endif %}
{% if is_admin and o.state == 'disputed' %}
<form method="post" action="{{ url_for('resolve_dispute', oid=o.id) }}">{{ csrf() }}
<label>Решение арбитра</label>
<select name="decision" required><option value="">Выберите решение</option>
<option value="pay">Выплата исполнителям</option>
<option value="refund">Отмена и возврат заказчику</option>
<option value="revision">Вернуть на доработку</option></select>
<label>Доля выплаты: <b class="num"><span id="pctVal">100</span>%</b></label>
<input type="range" name="pct" min="0" max="100" value="100" oninput="document.getElementById('pctVal').textContent=this.value">
<label>Обоснование</label><textarea name="comment" rows="3"></textarea>
<button class="btn btn-primary btn-block">Вынести решение</button></form>{% endif %}
{% if o.state in ['completed','cancelled'] %}<p class="muted">Сделка закрыта. Действия недоступны.</p>{% endif %}
</div>
</div></div>
{% endblock %}
"""
T["order_form.html"] = """
{% extends "base.html" %}{% block content %}
<header class="page-head"><div><h1>{{ 'Редактирование заявки #' ~ o.id if o else 'Новая заявка' }}</h1>
<p class="page-sub">{{ 'Изменения доступны до принятия ставки' if o else 'Опишите требования — исполнители предложат условия' }}</p></div>
<div class="page-actions"><a class="btn btn-ghost" href="{{ url_for('index') }}">К списку заявок</a></div></header>
<div class="grid"><div class="card">
{% if not o %}<div style="margin-bottom:18px"><label>Быстрый старт по шаблону</label>
<div style="margin-top:8px">{% for k, p in PRESETS.items() %}<a class="chip" href="{{ url_for('order_new', preset=k) }}">{{ p[0] }}</a>{% endfor %}
<a class="chip" href="{{ url_for('templates') }}">Мои шаблоны</a></div></div>{% endif %}
<form method="post" enctype="multipart/form-data">{{ csrf() }}
<div class="field"><label>Тема работы</label>
<input name="title" required maxlength="200" value="{{ o.title if o else (tpl.title if tpl else '') }}" placeholder="Например: Анализ финансового состояния предприятия"></div>
<div class="form-grid">
<div class="field"><label>Тип работы</label><select name="work_type">{% for t in WORK_TYPES %}
<option {{ 'selected' if (o and o.work_type == t) or (tpl and tpl.work_type == t) or (preset and preset[0] == t) }}>{{ t }}</option>{% endfor %}</select></div>
<div class="field"><label>Дисциплина</label><input name="subject" value="{{ o.subject if o else (tpl.subject if tpl else '') }}" placeholder="Экономика предприятия"></div></div>
<div class="field"><label>Требования и описание</label>
<textarea name="description" rows="9" required placeholder="Объём, методические указания, оформление, требования к уникальности">{{ o.description if o else (tpl.description if tpl else (preset[1] if preset else '')) }}</textarea>
<div class="field-hint">Поддерживается разметка: **жирный**, *курсив*, `код`, списки через «- ».</div></div>
<div class="form-grid">
<div class="field"><label>Желаемый срок сдачи</label><input type="date" name="deadline" value="{{ o.deadline if o else '' }}"></div>
<div class="field"><label>Бюджет, ₽</label><input type="number" name="budget" min="1" step="0.01" required value="{{ o.budget if o else (tpl.budget if tpl else '') }}"></div></div>
<div class="field"><label>Теги</label><input name="tags" placeholder="экономика, гост, срочно" value="{{ o.tags if o else (tpl.tags if tpl else '') }}">
<div class="field-hint">Через запятую — помогают исполнителям находить заявку.</div></div>
<label class="checkline"><input type="checkbox" name="urgent" {{ 'checked' if o and o.urgent }}>Отметить как срочную</label>
{% if not o %}<div class="field" style="margin-top:14px"><label>Файл с заданием</label><input type="file" name="file"></div>
<details class="mini"><summary>Сохранить как шаблон</summary>
<label class="checkline" style="margin-top:10px"><input type="checkbox" name="save_template">Сохранить параметры заявки</label>
<input name="template_name" placeholder="Название шаблона"></details>{% endif %}
<button class="btn btn-primary btn-block" style="margin-top:16px">{{ 'Сохранить изменения' if o else 'Опубликовать заявку' }}</button>
</form>
</div><div class="sticky">
<div class="card card-tight"><div class="card-head"><h2>Как формируется сделка</h2></div>
<div class="kv"><span>Публикация</span><b>Бесплатно</b></div>
<div class="kv"><span>Резерв средств</span><b>При выборе автора</b></div>
<div class="kv"><span>Лимит правок</span><b class="num">{{ g.settings.max_revisions }}</b></div>
<div class="kv"><span>Авто-приёмка</span><b class="num">{{ g.settings.auto_accept_days }} дн.</b></div>
<div class="kv"><span>Комиссия при выплате</span><b class="num">{{ '%.0f'|format(g.settings.commission * 100) }}%</b></div>
<p class="muted" style="margin-top:14px">На этапе сбора ставок средства не блокируются. Резерв создаётся только при принятии конкретной ставки.</p></div>
<div class="card card-tight"><div class="card-head"><h2>Рекомендации</h2></div>
<p class="muted">Укажите объём, требования к оформлению и уникальности — это ускорит получение релевантных ставок и снизит число правок.</p>
</div></div>
{% endblock %}
"""
T["board.html"] = """
{% extends "base.html" %}{% block content %}
<header class="page-head"><div><h1>Доска заказов</h1>
<p class="page-sub">{% if g.user.role == 'executor' %}Перетаскивайте карточки между колонками — статус обновится автоматически{% else %}Визуализация сделок по стадиям{% endif %}</p></div>
<div class="page-actions"><a class="btn btn-ghost" href="{{ url_for('index') }}">Списком</a>
<a class="btn btn-ghost" href="{{ url_for('calendar_view_disabled') }}">Календарь</a></div></header>
<div class="kanban">{% for s in BOARD_COLS %}
<div class="kcol" data-state="{{ s }}">
<h3><span>{{ STATES[s].label }}</span><span class="num">{{ cols[s]|length }}</span></h3>
{% for o in cols[s] %}{% set movable = g.user.role == 'executor' and s in ['assigned','executor_review'] %}
<div class="kcard" data-oid="{{ o.id }}" {{ 'draggable=true' if movable }}>
<a href="{{ url_for('order_detail', oid=o.id) }}">#{{ o.id }} {{ o.title }}</a>
<div class="muted">{{ o.work_type }}</div>
<div class="num" style="font-weight:640;margin-top:5px">{{ o.price|money if o.price else o.budget|money }}</div>
{% if o.promised_date %}<div class="muted num">Срок: {{ o.promised_date }}{% if is_overdue(o) %} ⚠{% endif %}</div>{% endif %}
{% if movable %}<div class="muted" style="margin-top:6px;font-size:13px">Перетащите для смены статуса</div>{% endif %}
</div>{% else %}<div class="muted" style="padding:10px;font-size:14px">Нет заказов</div>{% endfor %}
</div>{% endfor %}</div>
{% endblock %}
"""
T["stats.html"] = """
{% extends "base.html" %}{% import "macros.html" as m with context %}{% block content %}
<header class="page-head"><div><h1>{{ title }}</h1><p class="page-sub">Динамика за 14 дней и распределение по статусам</p></div>
<div class="page-actions"><a class="btn btn-ghost" href="{{ url_for('overview') }}">Обзор</a>
<a class="btn btn-ghost" href="{{ url_for('finance') }}">Финансы</a></div></header>
<div class="kpi-grid">
{{ m.kpi('Баланс', g.user.balance|money, 'доступно', 'pri') }}
{{ m.kpi('Резерв Hold', g.user.held|money, 'в сделках', 'amber') }}
{% if g.user.role != 'admin' %}{{ m.kpi('Рейтинг', rating or '—', cnt ~ ' отзывов', 'teal') }}{% endif %}
</div>
<div class="grid"><div>
<div class="card"><div class="card-head"><h2>{{ money_label }}</h2><span class="muted">14 дней</span></div>{{ m.bars(money) }}</div>
<div class="card"><div class="card-head"><h2>Распределение по статусам</h2></div>{{ m.donut(parts, grad) }}</div>
</div><div class="sticky">
<div class="card"><div class="card-head"><h2>Типы работ</h2></div>{{ m.donut(tparts, tgrad) }}</div>
{% if g.user.role == 'admin' %}<div class="card card-tight"><div class="card-head"><h2>Топ исполнителей</h2></div>
<div class="table-wrap" style="max-height:none"><table><thead><tr><th>Автор</th><th>Заказов</th><th>Выплаты</th></tr></thead><tbody>
{% for t in top %}<tr><td><a href="{{ url_for('profile', uid=t.id) }}">{{ t.name }}</a></td>
<td class="num">{{ t.c }}</td><td class="num">{{ t.s|money }}</td></tr>{% endfor %}</tbody></table></div></div>{% endif %}
</div></div>
{% endblock %}
"""
T["calendar.html"] = """
{% extends "base.html" %}{% import "macros.html" as m with context %}{% block content %}
<header class="page-head"><div><h1>{{ month_name }} {{ y }}</h1><p class="page-sub">Дедлайны заявок: желаемые и обещанные сроки</p></div>
<div class="page-actions">
<a class="btn btn-sm btn-ghost" href="{{ url_for('calendar_view_disabled', y=pm[0], m=pm[1]) }}">← Предыдущий</a>
<a class="btn btn-sm btn-ghost" href="{{ url_for('calendar_view_disabled') }}">Текущий</a>
<a class="btn btn-sm btn-ghost" href="{{ url_for('calendar_view_disabled', y=nm[0], m=nm[1]) }}">Следующий →</a>
<a class="btn btn-sm btn-primary" href="{{ url_for('calendar_ics') }}">Экспорт ICS</a></div></header>
<div class="card"><div class="cal">
{% for d in ['Пн','Вт','Ср','Чт','Пт','Сб','Вс'] %}<div class="hd">{{ d }}</div>{% endfor %}
{% for week in weeks %}{% for day in week %}{% if day == 0 %}<div class="day off"></div>
{% else %}{% set ds = '%04d-%02d-%02d'|format(y, mo, day) %}
<div class="day {{ 'today' if ds == today }}"><b class="num">{{ day }}</b>
{% for o in events.get(ds, []) %}<a class="ev" href="{{ url_for('order_detail', oid=o.id) }}" title="{{ o.title }}">#{{ o.id }} {{ o.title[:14] }}</a>{% endfor %}
</div>{% endif %}{% endfor %}{% endfor %}</div></div>
{% endblock %}
"""
T["search.html"] = """
{% extends "base.html" %}{% import "macros.html" as m with context %}{% block content %}
<header class="page-head"><div><h1>Поиск</h1><p class="page-sub">Заявки, услуги и участники платформы</p></div></header>
<div class="card card-tight"><form class="filters" method="get">
<div style="flex:3"><label>Поисковый запрос</label><input name="q" value="{{ s }}" autofocus placeholder="Введите тему, услугу или имя"></div>
<div style="flex:0"><button class="btn btn-primary">Найти</button></div></form></div>
{% if s %}
<div class="card-head"><h2>Заявки</h2><span class="muted num">{{ orders|length }}</span></div>
{% for o in orders %}{{ m.order_row(o) }}{% else %}<p class="muted">Ничего не найдено.</p>{% endfor %}
<div class="card-head" style="margin-top:24px"><h2>Услуги</h2><span class="muted num">{{ services|length }}</span></div>
{% for s2 in services %}{{ m.svc_card(s2) }}{% else %}<p class="muted">Ничего не найдено.</p>{% endfor %}
<div class="card-head" style="margin-top:24px"><h2>Участники</h2><span class="muted num">{{ users|length }}</span></div>
<div class="card card-tight">{% for u in users %}<div class="kv">
<span style="display:flex;align-items:center;gap:11px">{{ m.avatar(u, 30) }}
<a href="{{ url_for('profile', uid=u.id) }}">{{ u.name }}</a> {{ m.vbadge(u) }}</span>
<span class="muted">{{ ROLES[u.role] }}</span></div>{% else %}<p class="muted">Ничего не найдено.</p>{% endfor %}</div>
{% endif %}
{% endblock %}
"""
T["searches.html"] = """
{% extends "base.html" %}{% import "macros.html" as m with context %}{% block content %}
<header class="page-head"><div><h1>Сохранённые фильтры</h1><p class="page-sub">Быстрый доступ к подборкам заявок и проверка новых поступлений</p></div>
<div class="page-actions"><a class="btn btn-ghost" href="{{ url_for('index') }}">К рынку заявок</a></div></header>
{% for s in items %}<div class="card card-tight">
<div class="card-head"><h2>{{ s.name }}</h2><span class="muted num">создан {{ s.created_at|dt }}</span></div>
<div class="muted" style="margin-bottom:12px">Последняя проверка: {{ s.last_checked|dt }}</div>
<div class="svc-actions"><a class="btn btn-sm btn-primary" href="{{ url_for('search_run', sid=s.id) }}">Открыть подборку</a>
<form method="post" action="{{ url_for('search_check', sid=s.id) }}">{{ csrf() }}
<button class="btn btn-sm btn-ghost">Проверить новые</button></form>
<form method="post" action="{{ url_for('search_delete', sid=s.id) }}" data-confirm="Удалить фильтр?">{{ csrf() }}
<button class="btn btn-sm btn-danger">Удалить</button></form></div></div>
{% else %}{{ m.empty('⌕', 'Сохранённых фильтров нет. Настройте поиск на рынке заявок и сохраните его.') }}{% endfor %}
{% endblock %}
"""
T["services.html"] = """
{% extends "base.html" %}{% import "macros.html" as m with context %}{% block content %}
<header class="page-head"><div><h1>Каталог услуг</h1><p class="page-sub num">{{ total }} предложений с фиксированной ценой и сроком</p></div>
<div class="page-actions">{% if g.user and g.user.role == 'executor' %}<a class="btn btn-primary" href="{{ url_for('service_new_disabled') }}">＋ Разместить услугу</a>{% endif %}</div></header>
<div class="card card-tight"><form class="filters" method="get">
<div style="flex:2"><label>Поиск</label><input name="q" value="{{ request.args.get('q','') }}" placeholder="Название или описание"></div>
<div><label>Тип работы</label><select name="type"><option value="">Все типы</option>{% for t in WORK_TYPES %}
<option {{ 'selected' if request.args.get('type') == t }}>{{ t }}</option>{% endfor %}</select></div>
<div style="flex:0"><button class="btn btn-ghost">Применить</button></div></form></div>
{% for s in items %}{{ m.svc_card(s) }}{% else %}{{ m.empty('◈', 'Услуг по заданным условиям не найдено') }}{% endfor %}
{{ m.pager(page, pages) }}
{% if my %}<div class="card-head" style="margin-top:26px"><h2>Мои услуги</h2>
<a class="btn btn-sm btn-ghost" href="{{ url_for('service_new_disabled') }}">Добавить</a></div>
{% for s in my %}{{ m.svc_card(s, own=True) }}{% endfor %}{% endif %}
{% endblock %}
"""
T["service_form.html"] = """
{% extends "base.html" %}{% block content %}
<header class="page-head"><div><h1>{{ 'Редактирование услуги' if s else 'Новая услуга' }}</h1>
<p class="page-sub">Фиксированные условия — заказчик оформляет заказ в один клик</p></div>
<div class="card" style="max-width:700px">
<form method="post">{{ csrf() }}
<div class="field"><label>Название услуги</label><input name="title" required value="{{ s.title if s else '' }}" placeholder="Курсовая по экономике под ключ"></div>
<div class="field"><label>Тип работы</label><select name="work_type">{% for t in WORK_TYPES %}
<option {{ 'selected' if s and s.work_type == t }}>{{ t }}</option>{% endfor %}</select></div>
<div class="field"><label>Что входит в услугу</label><textarea name="description" rows="6" placeholder="Объём, уникальность, оформление, количество правок">{{ s.description if s else '' }}</textarea></div>
<div class="form-grid">
<div class="field"><label>Цена, ₽</label><input type="number" name="price" min="1" step="0.01" required value="{{ s.price if s else '' }}"></div>
<div class="field"><label>Срок, дней</label><input type="number" name="days" min="1" required value="{{ s.days if s else '' }}"></div></div>
<button class="btn btn-primary btn-block">{{ 'Сохранить изменения' if s else 'Опубликовать услугу' }}</button>
<p class="muted">При заказе сумма сразу резервируется на счёте заказчика и выплачивается после приёмки.</p></form></div>
{% endblock %}
"""
T["service_detail.html"] = """
{% extends "base.html" %}{% import "macros.html" as m with context %}{% block content %}
<div class="grid"><div class="card">
<div class="card-head"><h1 style="font-size:24px">{{ s.title }}</h1><span class="pill st-bidding">{{ s.work_type }}</span></div>
<p class="muted">Исполнитель: <a href="{{ url_for('profile', uid=s.executor_id) }}"><b>{{ s.executor_name }}</b></a> {{ m.vbadge(s) }}
· <span class="stars">{{ rating|stars }}</span> <span class="num">({{ cnt }} отзывов)</span></p>
<div class="md" style="margin-top:16px">{{ s.description|md }}</div>
<div style="margin-top:20px">{{ m.report_btn('service', s.id) }}</div>
</div><div class="sticky">
<div class="card card-tight"><div class="card-head"><h2>Условия</h2></div>
<div class="kv"><span>Стоимость</span><b class="num" style="font-size:20px">{{ s.price|money }}</b></div>
<div class="kv"><span>Срок выполнения</span><b class="num">{{ s.days }} дн.</b></div>
<div class="kv"><span>Оплата</span><b>Резерв до приёмки</b></div>
{% if g.user and g.user.role == 'customer' %}
<div class="kv"><span>Ваш баланс</span><b class="num">{{ g.user.balance|money }}</b></div>
<form method="post" action="{{ url_for('service_order', sid=s.id) }}" style="margin-top:16px"
data-confirm="Оформить заказ за {{ s.price|money }}? Сумма будет зарезервирована.">{{ csrf() }}
<button class="btn btn-ok btn-block">Заказать услугу</button></form>
<a class="btn btn-ghost btn-block" href="{{ url_for('topup') }}">Пополнить баланс</a>
{% elif not g.user %}<a class="btn btn-primary btn-block" style="margin-top:16px" href="{{ url_for('login') }}">Войти для заказа</a>
{% else %}<p class="muted" style="margin-top:14px">Оформлять заказы могут аккаунты с ролью «Заказчик».</p>{% endif %}</div>
<div class="card card-tight"><div class="card-head"><h2>Гарантии платформы</h2></div>
<p class="muted">Средства резервируются и не поступают исполнителю до приёмки. При разногласиях спор рассматривает арбитраж.</p>
</div>
</div></div>
{% endblock %}
"""
T["authors.html"] = """
{% extends "base.html" %}{% import "macros.html" as m with context %}
{% block title %}Исполнители — StudWorks{% endblock %}
{% block meta_description %}Каталог проверенных исполнителей студенческих работ. Рейтинги, отзывы, портфолио. Выберите автора для курсовой, диплома или реферата.{% endblock %}
{% block meta_keywords %}исполнители курсовых, авторы дипломов, специалисты студенческих работ, рейтинг авторов{% endblock %}
{% block og_title %}Каталог исполнителей — StudWorks{% endblock %}
{% block og_description %}{{ total }} проверенных авторов с рейтингами и портфолио.{% endblock %}
{% block content %}
<header class="page-head"><div><h1>Каталог исполнителей</h1><p class="page-sub num">{{ total }} специалистов с рейтингами и подтверждённой квалификацией</p></div></header>
<div class="card card-tight"><form class="filters" method="get">
<div style="flex:2"><label>Поиск</label><input name="q" value="{{ request.args.get('q','') }}" placeholder="Имя или специализация"></div>
<div><label>Сортировка</label><select name="sort"><option value="rating">По рейтингу</option>
<option value="done" {{ 'selected' if request.args.get('sort') == 'done' }}>По числу заказов</option>
<option value="earned" {{ 'selected' if request.args.get('sort') == 'earned' }}>По объёму выплат</option></select></div>
<div><label class="checkline"><input type="checkbox" name="verified" value="1" {{ 'checked' if request.args.get('verified') }}>Только верифицированные</label>
<label class="checkline"><input type="checkbox" name="available" value="1" {{ 'checked' if request.args.get('available') }}>Принимают заказы</label></div>
<div style="flex:0"><button class="btn btn-ghost">Применить</button></div></form></div>
{% for u in items %}{% set lvl = level_of(u.done) %}
<div class="card card-tight">
<div class="card-head" style="margin-bottom:10px">
<div style="display:flex;gap:14px;align-items:center">{{ m.avatar(u, 50) }}
<div><h2 style="font-size:18px"><a href="{{ url_for('profile', uid=u.id) }}">{{ u.name }}</a> {{ m.vbadge(u) }}
{% if online_of(u) %}<span class="online-dot" title="Онлайн"></span>{% endif %}</h2>
<div class="muted">{{ lvl[1] }} {{ lvl[0] }} · {{ u.specialization or 'Специализация не указана' }}</div></div></div>
<div style="text-align:right"><div class="stars">{{ u.rating|stars }}</div><div class="muted num">{{ u.cnt }} отзывов</div></div>
</div>
<div class="svc-meta">
<span class="num">Выполнено: {{ u.done }}</span><span class="num">Выплаты: {{ u.earned|money }}</span>
<span class="num">Услуг: {{ u.svc }}</span><span class="num">Тестов сдано: {{ u.tests }}</span>
<span>{{ 'Принимает заказы' if u.is_available else 'Не принимает заказы' }}</span>
{% set rt = response_time(u.id) %}{% if rt is not none %}<span class="num">Отклик: {{ rt }} дн.</span>{% endif %}</div>
<div class="svc-actions"><a class="btn btn-sm btn-ghost" href="{{ url_for('profile', uid=u.id) }}">Профиль</a>
<a class="btn btn-sm btn-ghost" href="{{ url_for('services_disabled', q=u.name) }}">Услуги автора</a></div>
</div>{% else %}{{ m.empty('◉', 'Исполнители по заданным условиям не найдены') }}{% endfor %}
{{ m.pager(page, pages) }}
{% endblock %}
"""
T["profile.html"] = """
{% extends "base.html" %}{% import "macros.html" as m with context %}
{% block title %}{{ u.name }} — профиль исполнителя StudWorks{% endblock %}
{% block meta_description %}{{ u.name }} — исполнитель на StudWorks. Рейтинг {{ rating|round(1) if rating else 'нет отзывов' }}, выполнено {{ done }} работ. {{ u.specialization }}{% endblock %}
{% block meta_keywords %}{{ u.name }}, исполнитель курсовых, автор дипломов{% if u.specialization %}, {{ u.specialization }}{% endif %}{% endblock %}
{% block og_title %}{{ u.name }} — исполнитель StudWorks{% endblock %}
{% block og_description %}{{ rating|round(1) if rating else 'нет отзывов' }}, {{ done }} выполненных работ.{% endblock %}
{% block structured_data %}
{% if u.role == 'executor' and rating %}
<script type="application/ld+json">
{
  "@context": "https://schema.org",
  "@type": "Person",
  "name": "{{ u.name }}",
  "description": "{{ u.specialization }}",
  "jobTitle": "Исполнитель студенческих работ",
  "aggregateRating": {
    "@type": "AggregateRating",
    "ratingValue": "{{ rating|round(1) }}",
    "reviewCount": "{{ cnt }}"
  }
}
</script>
{% endif %}
{% endblock %}
{% block content %}
{% set lvl = level_of(done) %}
<div class="grid"><div>
<div class="card">
<div style="display:flex;gap:18px;align-items:flex-start">
{% if g.user.id == u.id %}
<form method="post" action="{{ url_for('profile_avatar') }}" enctype="multipart/form-data" style="position:relative;">
{{ csrf() }}
{{ m.avatar(u, 72) }}
<div style="position:absolute;bottom:0;right:0;background:var(--surface);border-radius:50%;padding:4px;border:1px solid var(--line);cursor:pointer;" onclick="document.getElementById('avatar-input').click()">
<span style="font-size:12px;">📷</span>
</div>
<input type="file" id="avatar-input" name="avatar" accept="image/*" style="display:none;" onchange="this.form.submit()">
</form>
{% else %}
{{ m.avatar(u, 72) }}
{% endif %}
<div style="flex:1"><h1 style="font-size:25px">{{ u.name }} {{ m.vbadge(u) }}
{% if online_of(u) %}<span class="online-dot" title="Онлайн"></span>{% endif %}
{% if u.is_blocked %}<span class="pill st-disputed sm">Заблокирован</span>{% endif %}</h1>
<p class="muted">{{ ROLES[u.role] }} · на платформе с {{ u.created_at|dt }}
{% if u.role == 'executor' %} · {{ lvl[1] }} {{ lvl[0] }} · {{ 'принимает заказы' if u.is_available else 'не принимает заказы' }}{% endif %}</p>
{% if u.specialization and not limited %}<p style="margin:8px 0 0"><b>Специализация:</b> {{ u.specialization }}</p>{% endif %}
{% if u.bio and not limited %}<div class="md" style="margin-top:12px">{{ u.bio|md }}</div>
{% elif not limited %}<p class="muted" style="margin-top:10px">Описание профиля не заполнено.</p>{% endif %}</div></div>
{% if limited %}<div class="alert alert-info" style="margin-top:16px"><span>◈</span><span>Профиль закрыт настройками приватности — показана только основная информация.</span></div>{% endif %}
<div class="kpi-grid" style="margin:18px 0 0">
{{ m.kpi('Рейтинг', rating or '—', cnt ~ ' отзывов', 'amber') }}
{{ m.kpi('Завершено', done, 'сделок', 'teal') }}
{% if u.role == 'executor' %}{{ m.kpi('Заработано', earned|money, 'выплаты', 'pri') }}
{% set rt = response_time(u.id) %}{% if rt is not none %}{{ m.kpi('Отклик', rt ~ ' дн.', 'среднее время', 'violet') }}{% endif %}{% endif %}</div>
{% if g.user.id == u.id and u.role == 'executor' %}
<form method="post" action="{{ url_for('availability') }}" style="margin-top:16px">{{ csrf() }}
<button class="btn btn-ghost">{{ 'Приостановить приём заказов' if u.is_available else 'Возобновить приём заказов' }}</button></form>{% endif %}
<div style="margin-top:14px">{{ m.report_btn('user', u.id) }}</div>
</div>
{% if not limited %}
<div class="card"><div class="card-head"><h2>Достижения</h2></div>
{% for icon, title, desc, ok in achievements_of(u) %}
<div class="ach {{ '' if ok else 'off' }}"><span class="ach-icon">{{ icon }}</span>
<span><b>{{ title }}</b><span class="muted">{{ desc }}</span></span>
<span class="ach-state">{{ '✓' if ok else '—' }}</span></div>{% endfor %}</div>
{% if portfolio %}<div class="card"><div class="card-head"><h2>Портфолио</h2>
{% if g.user.id == u.id %}<a class="btn btn-sm btn-ghost" href="{{ url_for('portfolio_new') }}">Добавить работу</a>{% endif %}</div>
{% for p in portfolio %}<div class="kv"><span><b>{{ p.title }}</b><div class="muted">{{ p.description }}</div></span>
<span style="display:flex;gap:10px;align-items:center">
{% if p.link %}<a href="{{ p.link }}" target="_blank" rel="noopener">Открыть</a>{% endif %}
{% if g.user.id == u.id %}<a href="{{ url_for('portfolio_edit', pid=p.id) }}">Изменить</a>
<form method="post" action="{{ url_for('portfolio_delete', pid=p.id) }}" data-confirm="Удалить работу?">{{ csrf() }}
<button class="btn btn-sm btn-danger">Удалить</button></form>{% endif %}</span></div>{% endfor %}</div>{% endif %}
{% if tests %}<div class="card"><div class="card-head"><h2>Квалификация</h2></div>
{% for t in tests %}<div class="kv"><span>{{ t.title }}</span>
<b class="num {{ 'plus' if t.passed else 'minus' }}">{{ t.score }}% {{ 'сдан' if t.passed else 'не сдан' }}</b></div>{% endfor %}</div>{% endif %}
{% if my_services %}<div class="card"><div class="card-head"><h2>Услуги исполнителя</h2></div>
{% for s in my_services %}{{ m.svc_card(s) }}{% endfor %}</div>{% endif %}
<div class="card"><div class="card-head"><h2>Отзывы</h2><span class="muted num">{{ reviews|length }}</span></div>
{% for r in reviews %}{{ m.review_block(r, can_reply=(r.target_id == g.user.id)) }}
{% else %}<p class="muted">Отзывов пока нет.</p>{% endfor %}</div>
{% endif %}
</div><div class="sticky">
{% if g.user.id == u.id %}
<div class="card card-tight"><div class="card-head"><h2>Реферальная программа</h2></div>
<p class="muted">+200 ₽ вам и +100 ₽ приглашённому участнику после регистрации.</p>
<input readonly value="{{ url_for('register', ref=u.ref_code, _external=True) }}" onclick="this.select()">
<button class="btn btn-ghost btn-block" data-copy="{{ url_for('register', ref=u.ref_code, _external=True) }}">Копировать ссылку</button>
<div class="kv"><span>Приглашено</span><b class="num">{{ refs }}</b></div>
<div class="kv"><span>Ваш код</span><b class="num">{{ u.ref_code }}</b></div></div>
<div class="card card-tight"><div class="card-head"><h2>Данные профиля</h2></div>
<form method="post" action="{{ url_for('profile_edit') }}">{{ csrf() }}
<div class="field"><label>Отображаемое имя</label><input name="name" value="{{ u.name }}" required></div>
{% if u.role == 'executor' %}<div class="field"><label>Специализация</label><input name="specialization" value="{{ u.specialization }}">{% endif %}
<div class="field"><label>О себе</label><textarea name="bio" rows="4">{{ u.bio }}</textarea></div>
<button class="btn btn-primary btn-block">Сохранить</button></form></div>
<div class="card card-tight"><div class="card-head"><h2>Безопасность</h2></div>
<form method="post" action="{{ url_for('profile_password') }}">{{ csrf() }}
<div class="field"><label>Текущий пароль</label><input type="password" name="current" required autocomplete="current-password"></div>
<div class="field"><label>Новый пароль</label><input type="password" name="new" required minlength="6" autocomplete="new-password"></div>
<button class="btn btn-ghost btn-block">Изменить пароль</button></form>
<a class="btn btn-sm btn-ghost btn-block" href="{{ url_for('profile_export') }}">Экспорт моих данных</a>
<a class="btn btn-sm btn-ghost btn-block" href="{{ url_for('tokens_disabled') }}">API-токены</a></div>
{% endif %}
{% if g.user.role == 'customer' and u.role == 'executor' and my_bidding and not u.is_blocked and u.is_available %}
<div class="card card-tight"><div class="card-head"><h2>Пригласить к заявке</h2></div>
<form method="post" action="{{ url_for('invite', exec_id=u.id) }}">{{ csrf() }}
<select name="order_id">{% for o in my_bidding %}<option value="{{ o.id }}">#{{ o.id }} {{ o.title }}</option>{% endfor %}</select>
<button class="btn btn-primary btn-block">Отправить приглашение</button></form></div>{% endif %}
</div></div>
{% endblock %}
"""
T["portfolio_form.html"] = """
{% extends "base.html" %}{% block content %}
<header class="page-head"><div><h1>{{ 'Редактирование работы' if p else 'Новая работа в портфолио' }}</h1>
<p class="page-sub">Публичные примеры повышают доверие заказчиков</p></div></header>
<div class="card" style="max-width:620px"><form method="post">{{ csrf() }}
<div class="field"><label>Название работы</label><input name="title" required value="{{ p.title if p else '' }}"></div>
<div class="field"><label>Описание</label><textarea name="description" rows="4">{{ p.description if p else '' }}</textarea></div>
<div class="field"><label>Ссылка на материал</label><input name="link" value="{{ p.link if p else '' }}" placeholder="https://…"></div>
<button class="btn btn-primary btn-block">Сохранить</button></form></div>
{% endblock %}
"""
T["tests.html"] = """
{% extends "base.html" %}{% import "macros.html" as m with context %}{% block content %}
<header class="page-head"><div><h1>Тесты квалификации</h1><p class="page-sub">Подтвердите знания — результат отображается в профиле</p></div></header>
{% for t in items %}<div class="card card-tight">
<div class="card-head"><h2>{{ t.title }}</h2>
{% if t.last_score is not none %}<span class="pill sm {{ 'st-completed' if t.last_passed else 'st-disputed' }}">
<i class="dot"></i>{{ t.last_score }}%</span>{% else %}<span class="pill sm">Не пройден</span>{% endif %}</div>
<p class="muted">{{ t.description }}</p>
<div class="kv"><span>Проходной балл</span><b class="num">{{ t.pass_score }}%</b></div>
<a class="btn btn-sm btn-primary" style="margin-top:14px" href="{{ url_for('test_take', tid=t.id) }}">{{ 'Пройти повторно' if t.last_score is not none else 'Начать тест' }}</a>
</div>{% else %}{{ m.empty('✓', 'Тесты пока не опубликованы') }}{% endfor %}
{% endblock %}
"""
T["test_take.html"] = """
{% extends "base.html" %}{% block content %}
<header class="page-head"><div><h1>{{ t.title }}</h1><p class="page-sub">{{ t.description }} · проходной балл {{ t.pass_score }}%</p></div>
<div class="page-actions"></div></header>
<form method="post"><div class="card">{{ csrf() }}
{% for qu in questions %}{% set qi = loop.index0 %}
<div style="padding:16px 0;border-bottom:1px solid var(--line)">
<h2 style="margin-bottom:12px">{{ loop.index }}. {{ qu.q }}</h2>
{% for opt in qu.options %}<label class="checkline"><input type="radio" name="q{{ qi }}" value="{{ loop.index0 }}" required>{{ opt }}</label>{% endfor %}
</div>{% endfor %}
<button class="btn btn-primary btn-block" style="margin-top:18px">Завершить тест</button></div></form>
{% endblock %}
"""
T["tokens.html"] = """
{% extends "base.html" %}{% import "macros.html" as m with context %}{% block content %}
<header class="page-head"><div><h1>API-токены</h1><p class="page-sub">Программный доступ к вашим данным через REST API</p></div></header>
{% if new_token %}<div class="alert alert-ok"><span>✓</span><div style="flex:1">
<b>Токен создан.</b> Скопируйте его сейчас — он показывается только один раз.
<pre class="desc" style="margin-top:10px">{{ new_token }}</pre>
<button class="btn btn-sm btn-ghost" style="margin-top:10px" data-copy="{{ new_token }}">Копировать токен</button></div></div>{% endif %}
<div class="grid"><div class="card"><div class="card-head"><h2>Активные токены</h2></div>
<div class="table-wrap" style="max-height:none"><table>
<thead><tr><th>Название</th><th>Создан</th><th>Последнее использование</th><th></th></tr></thead><tbody>
{% for t in items %}<tr><td><b>{{ t.name }}</b></td><td class="muted num">{{ t.created_at|dt }}</td>
<td class="muted num">{{ t.last_used|dt }}</td>
<td><form method="post" action="{{ url_for('token_delete', tid=t.id) }}" data-confirm="Отозвать токен?">{{ csrf() }}
<button class="btn btn-sm btn-danger">Отозвать</button></form></td></tr>
{% else %}<tr><td colspan="4" class="muted">Токенов нет.</td></tr>{% endfor %}</tbody></table></div></div>
<div class="sticky">
<div class="card card-tight"><div class="card-head"><h2>Создать токен</h2></div>
<form method="post">{{ csrf() }}
<div class="field"><label>Назначение</label><input name="name" placeholder="Интеграция с CRM"></div>
<button class="btn btn-primary btn-block">Сгенерировать</button></form></div>
<div class="card card-tight"><div class="card-head"><h2>Примеры запросов</h2></div>
<pre class="desc">curl -H "Authorization: Bearer ТОКЕН" \\
{{ url_for('api_v1_me', _external=True) }}
curl -H "Authorization: Bearer ТОКЕН" \\
{{ url_for('api_v1_orders', _external=True) }}</pre></div>
</div></div>
{% endblock %}
"""
T["notifications.html"] = """
{% extends "base.html" %}{% import "macros.html" as m with context %}{% block content %}
<header class="page-head"><div><h1>Уведомления</h1><p class="page-sub">События по вашим заявкам, выплатам и обращениям</p></div>
<div class="page-actions"><a class="btn btn-ghost" href="{{ url_for('notifications_digest') }}">Дайджест по дням</a>
<form method="post" action="{{ url_for('read_all') }}">{{ csrf() }}<button class="btn btn-ghost">Отметить все прочитанными</button></form></div></header>
{% for n in ns %}<a class="notif {{ 'unread' if not n.is_read }}" href="{{ url_for('read_notif', nid=n.id) }}">
<div>{{ n.text }}</div><div class="muted num" style="margin-top:4px">{{ n.created_at|dt }}</div></a>
{% else %}{{ m.empty('◌', 'Уведомлений нет') }}{% endfor %}
{% endblock %}
"""
T["notifications_digest.html"] = """
{% extends "base.html" %}{% import "macros.html" as m with context %}{% block content %}
<header class="page-head"><div><h1>Дайджест уведомлений</h1><p class="page-sub">Сводка событий по дням</p></div>
<div class="page-actions"><a class="btn btn-ghost" href="{{ url_for('notifications') }}">Обычный список</a></div></header>
{% for day, items in groups.items() %}<div class="card">
<div class="card-head"><h2 class="num">{{ day }}</h2><span class="muted num">{{ items|length }} событий</span></div>
{% for n in items %}<a class="notif {{ 'unread' if not n.is_read }}" href="{{ url_for('read_notif', nid=n.id) }}">
<div>{{ n.text }}</div><div class="muted num" style="margin-top:4px">{{ n.created_at|dt }}</div></a>{% endfor %}</div>
{% else %}{{ m.empty('◌', 'Уведомлений нет') }}{% endfor %}
{% endblock %}
"""
T["finance.html"] = """
{% extends "base.html" %}{% import "macros.html" as m with context %}{% block content %}
<header class="page-head"><div><h1>Финансы</h1><p class="page-sub">Баланс, резервы, операции и вывод средств</p></div>
<div class="page-actions"><a class="btn btn-primary" href="{{ url_for('topup') }}">Пополнить баланс</a></div></header>
<div class="kpi-grid">
{{ m.kpi('Доступно', g.user.balance|money, 'для новых сделок', 'teal') }}
{{ m.kpi('Резерв Hold', g.user.held|money, 'в активных сделках', 'amber') }}
</div>
<div class="grid"><div class="card"><div class="card-head"><h2>История операций</h2><span class="muted">последние 200</span></div>
<div class="table-wrap"><table>
<thead><tr><th>Дата</th><th>Операция</th><th style="text-align:right">Сумма</th><th>Заказ</th><th>Примечание</th></tr></thead><tbody>
{% for t in txs %}<tr><td class="muted num">{{ t.created_at|dt }}</td>
<td>{{ TX_KINDS.get(t.kind, t.kind) }}</td>
<td class="num {{ 'plus' if t.amount >= 0 else 'minus' }}" style="text-align:right">{{ '%+.2f'|format(t.amount) }} ₽</td>
<td>{% if t.order_id %}<a href="{{ url_for('order_detail', oid=t.order_id) }}">#{{ t.order_id }}</a>{% else %}—{% endif %}</td>
<td class="muted">{{ t.note }}</td></tr>
{% else %}<tr><td colspan="5" class="muted">Операций нет.</td></tr>{% endfor %}</tbody></table></div></div>
<div class="sticky">
{% if g.user.role != 'admin' %}<div class="card card-tight"><div class="card-head"><h2>Вывод средств</h2></div>
<form method="post" action="{{ url_for('withdraw') }}">{{ csrf() }}
<div class="field"><label>Сумма (минимум 100 ₽)</label><input type="number" name="amount" min="100" step="0.01" required></div>
<div class="field"><label>Реквизиты</label><input name="details" required placeholder="Карта или кошелёк"></div>
<button class="btn btn-primary btn-block">Создать заявку</button></form>
<p class="muted">Сумма резервируется сразу. Администратор подтверждает или отклоняет выплату.</p></div>{% endif %}
<div class="card card-tight"><div class="card-head"><h2>Заявки на вывод</h2></div>
<div class="table-wrap" style="max-height:none"><table><thead><tr><th>Дата</th><th>Сумма</th><th>Статус</th></tr></thead><tbody>
{% for w in wds %}<tr><td class="muted num">{{ w.created_at|dt }}</td><td class="num">{{ w.amount|money }}</td>
<td><span class="pill sm {{ 'st-completed' if w.status == 'approved' else 'st-disputed' if w.status == 'rejected' else 'st-customer_review' }}">
{{ {'pending':'ожидает','approved':'выплачен','rejected':'отклонён'}[w.status] }}</span></td></tr>
{% else %}<tr><td colspan="3" class="muted">Заявок нет.</td></tr>{% endfor %}</tbody></table></div></div>
</div></div>
{% endblock %}
"""
T["topup.html"] = """
{% extends "base.html" %}{% block content %}
<header class="page-head"><div><h1>Пополнение баланса</h1><p class="page-sub">Средства доступны для резервирования в сделках</p></div>
<div class="page-actions"><a class="btn btn-ghost" href="{{ url_for('finance') }}">К финансам</a></div></header>
<div class="grid"><div class="card" style="max-width:540px">
<div class="kv" style="margin-bottom:16px"><span>Текущий баланс</span><b class="num" style="font-size:20px">{{ g.user.balance|money }}</b></div>
<form method="post">{{ csrf() }}
<div class="field"><label>Сумма пополнения, ₽</label><input name="amount" type="number" min="1" step="0.01" value="5000" required></div>
<div class="field"><label>Промокод</label><input name="promo" placeholder="STUD10">
<div class="field-hint">Промокод начисляет бонусный процент к сумме пополнения.</div></div>
{% if YOOKASSA_AVAILABLE %}
<div class="alert alert-info"><span>💳</span><span>Оплата через <b>ЮKassa</b>. После нажатия кнопки вы будете перенаправлены на защищённую страницу оплаты.</span></div>
<button class="btn btn-ok btn-block">Оплатить через ЮKassa</button>
{% else %}
<div class="alert alert-warn"><span>⚠</span><span>ЮKassa не настроена. Используется демо-режим пополнения.</span></div>
<button class="btn btn-ok btn-block">Пополнить (демо)</button>
{% endif %}
</form>
</div><div class="sticky"><div class="card card-tight"><div class="card-head"><h2>Как работают средства</h2></div>
<div class="kv"><span>Пополнение</span><b>Мгновенно</b></div>
<div class="kv"><span>Резерв в сделке</span><b>При выборе автора</b></div>
<div class="kv"><span>Выплата автору</span><b>После приёмки</b></div>
<div class="kv"><span>Возврат при споре</span><b>По решению арбитра</b></div>
<p class="muted" style="margin-top:14px">Все движения фиксируются в истории операций и доступны для экспорта.</p></div></div></div>
{% endblock %}
"""
T["user_settings.html"] = """
{% extends "base.html" %}{% block content %}
<header class="page-head"><div><h1>Настройки аккаунта</h1><p class="page-sub">Уведомления, приватность и оформление интерфейса</p></div></header>
<div class="grid"><div class="card"><form method="post">{{ csrf() }}
<h2 style="margin-bottom:12px">Категории уведомлений</h2>
{% set p = prefs_of(g.user) %}
{% for cat, label in NOTIF_CATS.items() %}
<label class="checkline"><input type="checkbox" name="cat_{{ cat }}" {{ 'checked' if p.get(cat, True) }}>{{ label }}</label>{% endfor %}
<hr style="border:0;border-top:1px solid var(--line);margin:20px 0">
<h2 style="margin-bottom:12px">Приватность</h2>
<label class="checkline"><input type="checkbox" name="is_public" {{ 'checked' if g.user.is_public }}>Публичный профиль (виден в каталоге и поиске)</label>
<hr style="border:0;border-top:1px solid var(--line);margin:20px 0">
<h2 style="margin-bottom:12px">Оформление</h2>
<div class="field"><label>Тема интерфейса по умолчанию</label>
<select name="theme"><option value="">Как в браузере</option>
<option value="light" {{ 'selected' if g.user.theme == 'light' }}>Светлая</option>
<option value="dark" {{ 'selected' if g.user.theme == 'dark' }}>Тёмная</option></select></div>
<button class="btn btn-primary btn-block">Сохранить настройки</button></form>
</div><div class="sticky">
<div class="card card-tight"><div class="card-head"><h2>Данные и доступ</h2></div>
<a class="btn btn-ghost btn-block" href="{{ url_for('profile_export') }}">Экспорт данных (JSON)</a>
<a class="btn btn-ghost btn-block" href="{{ url_for('tokens_disabled') }}">Управление API-токенами</a>
<a class="btn btn-ghost btn-block" href="{{ url_for('profile_own') }}">Редактировать профиль</a></div>
<div class="card card-tight"><div class="card-head"><h2>Горячие клавиши</h2></div>
<div class="kv"><span>Глобальный поиск</span><b>Ctrl / ⌘ + K</b></div>
<div class="kv"><span>Закрыть окно</span><b>Esc</b></div>
<div class="kv"><span>Навигация в поиске</span><b>↑ ↓ Enter</b></div></div>
</div></div>
{% endblock %}
"""
T["templates.html"] = """
{% extends "base.html" %}{% import "macros.html" as m with context %}{% block content %}
<header class="page-head"><div><h1>Шаблоны заявок</h1><p class="page-sub">Повторное использование типовых требований</p></div>
<div class="page-actions"><a class="btn btn-primary" href="{{ url_for('order_new') }}">＋ Новая заявка</a></div></header>
{% for t in items %}<div class="card card-tight">
<div class="card-head"><h2>{{ t.name }}</h2><span class="pill sm">{{ t.work_type }}</span></div>
<div class="muted">{{ t.title }} · бюджет <b class="num">{{ t.budget|money }}</b></div>
<div class="svc-actions" style="margin-top:12px">
<a class="btn btn-sm btn-primary" href="{{ url_for('order_new', template=t.id) }}">Создать заявку</a>
<form method="post" action="{{ url_for('template_delete', tid=t.id) }}" data-confirm="Удалить шаблон?">{{ csrf() }}
<button class="btn btn-sm btn-danger">Удалить</button></form></div></div>
{% else %}{{ m.empty('▧', 'Шаблонов нет. Сохраните параметры при создании заявки.') }}{% endfor %}
{% endblock %}
"""
T["favorites.html"] = """
{% extends "base.html" %}{% import "macros.html" as m with context %}{% block content %}
<header class="page-head"><div><h1>Избранные заявки</h1><p class="page-sub">Отслеживайте интересующие вас заказы</p></div>
<div class="page-actions"><a class="btn btn-ghost" href="{{ url_for('index') }}">К рынку заявок</a></div></header>
{% for o in items %}{{ m.order_row(o) }}{% else %}{{ m.empty('★', 'Список пуст. Добавляйте заявки со страницы заказа.') }}{% endfor %}
{% endblock %}
"""
T["support.html"] = """
{% extends "base.html" %}{% block content %}
<header class="page-head"><div><h1>Поддержка</h1><p class="page-sub">{{ 'Очередь обращений пользователей' if g.user.role == 'admin' else 'Ваши обращения в службу поддержки' }}</p></div></header>
<div class="grid"><div class="card"><div class="card-head"><h2>{{ 'Все обращения' if g.user.role == 'admin' else 'Мои обращения' }}</h2></div>
<div class="table-wrap"><table>
<thead><tr><th>#</th><th>Тема</th>{% if g.user.role == 'admin' %}<th>Автор</th>{% endif %}<th>Статус</th><th>Создано</th></tr></thead><tbody>
{% for t in tickets %}<tr><td class="num"><a href="{{ url_for('support_thread', tid=t.id) }}">#{{ t.id }}</a></td>
<td><a href="{{ url_for('support_thread', tid=t.id) }}">{{ t.subject }}</a></td>
{% if g.user.role == 'admin' %}<td>{{ t.name }}</td>{% endif %}
<td><span class="pill sm {{ 'st-in_progress' if t.status == 'open' else 'st-cancelled' }}">{{ 'открыт' if t.status == 'open' else 'закрыт' }}</span></td>
<td class="muted num">{{ t.created_at|dt }}</td></tr>
{% else %}<tr><td colspan="5" class="muted">Обращений нет.</td></tr>{% endfor %}</tbody></table></div></div>
<div class="sticky">
{% if g.user.role != 'admin' %}<div class="card card-tight"><div class="card-head"><h2>Новое обращение</h2></div>
<form method="post">{{ csrf() }}
<div class="field"><label>Тема</label><input name="subject" required placeholder="Кратко опишите вопрос"></div>
<div class="field"><label>Сообщение</label><textarea name="text" rows="5" required></textarea></div>
<button class="btn btn-primary btn-block">Отправить</button></form></div>{% endif %}
<div class="card card-tight"><div class="card-head"><h2>Быстрые ответы</h2></div>
<a class="btn btn-ghost btn-block" href="{{ url_for('help_page_disabled') }}">Справка по платформе</a>
</div></div>
{% endblock %}
"""
T["support_thread.html"] = """
{% extends "base.html" %}{% block content %}
<header class="page-head"><div><h1><span class="muted num">#{{ t.id }}</span> {{ t.subject }}</h1>
<p class="page-sub">Автор: {{ t.name }} · создано {{ t.created_at|dt }}</p></div>
<div class="page-actions"><span class="pill {{ 'st-in_progress' if t.status == 'open' else 'st-cancelled' }}">
<i class="dot"></i>{{ 'открыт' if t.status == 'open' else 'закрыт' }}</span>
<a class="btn btn-ghost" href="{{ url_for('support') }}">Все обращения</a></div></header>
<div class="card" style="max-width:840px">
{% for m in msgs %}<div class="msg {{ 'mine' if m.user_id == g.user.id }}" style="max-width:100%">
<div><span class="who">{{ m.name }}</span> <span class="muted">{{ ROLES[m.role] }}</span>
<span class="when num"> · {{ m.created_at|dt }}</span></div><div>{{ m.text }}</div></div>
{% else %}<p class="muted">Сообщений нет.</p>{% endfor %}
{% if t.status == 'open' %}<form method="post" style="margin-top:16px">{{ csrf() }}
<label>Ответ</label><textarea name="text" rows="4" required></textarea>
<button class="btn btn-primary">Отправить</button></form>
{% else %}<div class="alert alert-info" style="margin-top:16px"><span>◈</span><span>Обращение закрыто.</span></div>{% endif %}
<form method="post" action="{{ url_for('support_status', tid=t.id) }}" style="margin-top:14px">{{ csrf() }}
<button class="btn btn-sm btn-ghost">{{ 'Закрыть обращение' if t.status == 'open' else 'Переоткрыть обращение' }}</button></form>
</div>
{% endblock %}
"""
T["news.html"] = """
{% extends "base.html" %}{% block content %}
<header class="page-head"><div><h1>Новости платформы</h1><p class="page-sub">Обновления, изменения правил и анонсы</p></div>
<div class="page-actions">{% if g.user and g.user.role == 'admin' %}<a class="btn btn-primary" href="{{ url_for('news_new') }}">＋ Публикация</a>{% endif %}</div></header>
{% for p in posts %}<div class="card card-tight">
<div class="card-head"><h2><a href="{{ url_for('news_detail_disabled', pid=p.id) }}">{{ p.title }}</a></h2>
<span class="muted num">{{ p.created_at|dt }}</span></div>
<p class="muted">{{ p.body[:200] }}{% if p.body|length > 200 %}…{% endif %}</p></div>
{% else %}<div class="card"><p class="muted">Публикаций пока нет.</p></div>{% endfor %}
{% endblock %}
"""
T["news_detail.html"] = """
{% extends "base.html" %}{% block content %}
<div class="card" style="max-width:820px">
<h1>{{ p.title }}</h1>
<p class="muted" style="margin:10px 0 20px">{{ p.author }} · {{ p.created_at|dt }}</p>
<div class="md">{{ p.body|md }}</div>
<div style="display:flex;gap:10px;margin-top:22px">

{% if g.user and g.user.role == 'admin' %}
<form method="post" action="{{ url_for('news_delete', pid=p.id) }}" data-confirm="Удалить публикацию?">{{ csrf() }}
<button class="btn btn-sm btn-danger">Удалить</button></form>{% endif %}</div>
</div>
{% endblock %}
"""
T["news_form.html"] = """
{% extends "base.html" %}{% block content %}
<header class="page-head"><div><h1>Новая публикация</h1><p class="page-sub">Поддерживается разметка **жирный**, *курсив*, `код`, списки</p></div></header>
<div class="card" style="max-width:780px"><form method="post">{{ csrf() }}
<div class="field"><label>Заголовок</label><input name="title" required></div>
<div class="field"><label>Текст публикации</label><textarea name="body" rows="12" required></textarea></div>
<button class="btn btn-primary btn-block">Опубликовать</button></form></div>
{% endblock %}
"""
T["kb.html"] = """
{% extends "base.html" %}{% block content %}
<header class="page-head"><div><h1>База знаний</h1><p class="page-sub">Регламенты сделок, оплаты и разрешения споров</p></div>
<div class="page-actions">{% if g.user and g.user.role == 'admin' %}<a class="btn btn-primary" href="{{ url_for('kb_new') }}">＋ Статья</a>{% endif %}</div></header>
{% for c in cats %}<a class="chip" href="{{ url_for('kb_disabled', cat=c.category) }}">{{ c.category }}</a>{% endfor %}</div>
{% for a in rows %}<div class="card card-tight">
<div class="card-head"><h2><a href="{{ url_for('kb_detail', aid=a.id) }}">{{ a.title }}</a></h2>
<span class="pill sm st-assigned">{{ a.category }}</span></div>
<p class="muted">{{ a.body[:200] }}{% if a.body|length > 200 %}…{% endif %}</p></div>
{% else %}<div class="card"><p class="muted">Статей в этом разделе нет.</p></div>{% endfor %}
{% endblock %}
"""
T["kb_detail.html"] = """
{% extends "base.html" %}{% block content %}
<div class="card" style="max-width:820px">
<span class="pill st-assigned sm">{{ a.category }}</span>
<h1 style="margin-top:12px">{{ a.title }}</h1>
<p class="muted" style="margin:10px 0 20px">Обновлено {{ a.updated_at|dt }}</p>
<div class="md">{{ a.body|md }}</div>
<div style="display:flex;gap:10px;margin-top:22px">

{% if g.user and g.user.role == 'admin' %}
<a class="btn btn-sm btn-ghost" href="{{ url_for('kb_edit', aid=a.id) }}">Редактировать</a>
<form method="post" action="{{ url_for('kb_delete', aid=a.id) }}" data-confirm="Удалить статью?">{{ csrf() }}
<button class="btn btn-sm btn-danger">Удалить</button></form>{% endif %}</div>
</div>
{% endblock %}
"""
T["kb_form.html"] = """
{% extends "base.html" %}{% block content %}
<header class="page-head"><div><h1>{{ 'Редактирование статьи' if a else 'Новая статья' }}</h1>
<p class="page-sub">Материалы базы знаний доступны всем участникам</p></div></header>
<div class="card" style="max-width:780px"><form method="post">{{ csrf() }}
<div class="field"><label>Раздел</label><input name="category" value="{{ a.category if a else 'Общее' }}"></div>
<div class="field"><label>Заголовок</label><input name="title" required value="{{ a.title if a else '' }}"></div>
<div class="field"><label>Текст статьи</label><textarea name="body" rows="12" required>{{ a.body if a else '' }}</textarea></div>
<button class="btn btn-primary btn-block">Сохранить</button></form></div>
{% endblock %}
"""
T["help.html"] = """
{% extends "base.html" %}{% block content %}
<header class="page-head"><div><h1>Справка по платформе</h1><p class="page-sub">Регламент сделки, роли и инструменты</p></div>
<a class="btn btn-primary" href="{{ url_for('support') }}">Обратиться в поддержку</a></div></header>
<div class="grid"><div class="card">
<h2 style="margin-bottom:14px">Жизненный цикл сделки</h2>
<details class="mini" open><summary>1. Заявка, ставки и торг</summary>
<p class="muted">Заказчик публикует заявку с бюджетом и сроком. Исполнители предлагают условия. Заказчик может направить встречное предложение по цене и сроку — автор принимает или отклоняет его.</p></details>
<details class="mini"><summary>2. Резервирование средств (Hold)</summary>
<p class="muted">При принятии ставки сумма списывается с доступного баланса в резерв. Исполнитель видит гарантию оплаты и приступает к работе.</p></details>
<details class="mini"><summary>3. Этапы и команды</summary>
<p class="muted">Работу можно разбить на этапы с отдельными суммами — приёмка этапа сразу выплачивает его стоимость. Ведущий автор приглашает соавторов с долями, выплата делится пропорционально.</p></details>
<details class="mini"><summary>4. Приёмка, правки и спор</summary>
<p class="muted">Заказчик принимает работу, запрашивает правки в рамках лимита или открывает спор. При отсутствии реакции срабатывает авто-приёмка по таймеру.</p></details>
<details class="mini"><summary>5. Арбитраж</summary>
<p class="muted">Администратор изучает материалы и переписку: полная или частичная выплата исполнителям, возврат заказчику либо возврат на доработку.</p></details>
<details class="mini"><summary>6. Выплаты и вывод</summary>
<p class="muted">После приёмки средства поступают исполнителям за вычетом комиссии площадки. Вывод оформляется заявкой в разделе «Финансы».</p></details>
</div><div class="sticky">
<div class="card card-tight"><div class="card-head"><h2>Роли</h2></div>
<div class="kv"><span>Заказчик</span><b>Заявки, приёмка, споры</b></div>
<div class="kv"><span>Исполнитель</span><b>Ставки, работа, услуги</b></div>
<div class="kv"><span>Администратор</span><b>Контроль и арбитраж</b></div></div>
<div class="card card-tight"><div class="card-head"><h2>Инструменты</h2></div>
<p class="muted">Доска заказов с перетаскиванием, календарь сроков и экспорт ICS, аналитика, сохранённые фильтры, шаблоны заявок, API-токены, тесты квалификации, портфолио и база знаний.</p>
<div class="kv"><span>Глобальный поиск</span><b>Ctrl / ⌘ + K</b></div></div>
</div></div>
{% endblock %}
"""
T["receipt.html"] = """
{% extends "base.html" %}{% block content %}
<div class="card receipt">
<div class="card-head"><h1 style="font-size:24px">Чек по сделке #{{ o.id }}</h1>
<button class="btn btn-sm btn-ghost noprint" onclick="window.print()">Печать</button></div>
<p class="muted">StudWorks · документ сформирован {{ o.updated_at|dt }}</p>
<div style="margin-top:16px">
<div class="rrow"><span>Работа</span><b>{{ o.title }}</b></div>
<div class="rrow"><span>Тип</span><b>{{ o.work_type }}</b></div>
<div class="rrow"><span>Заказчик</span><b>{{ o.customer_name }}</b></div>
<div class="rrow"><span>Исполнитель</span><b>{{ o.executor_name }}</b></div>
<div class="rrow"><span>Сумма сделки</span><b class="num">{{ o.price|money }}</b></div>
<div class="rrow"><span>Выплачено исполнителям</span><b class="num">{{ paid|money }}</b></div>
<div class="rrow"><span>Комиссия платформы</span><b class="num">{{ fee|money }}</b></div>
{% if o.price - paid - fee > 0.01 %}<div class="rrow"><span>Возвращено заказчику</span><b class="num">{{ (o.price - paid - fee)|money }}</b></div>{% endif %}
{% if o.antiplagiat is not none %}<div class="rrow"><span>Уникальность текста</span><b class="num">{{ '%.0f'|format(o.antiplagiat) }}%</b></div>{% endif %}
<div class="rrow"><span>Статус</span><b>Завершена, средства выплачены</b></div>
</div>
<p class="muted" style="margin-top:18px">Средства были зарезервированы при назначении исполнителя и переведены после приёмки работы.</p>
<p class="noprint" style="margin-top:14px"><a href="{{ url_for('order_detail', oid=o.id) }}">← Вернуться к заказу</a></p>
</div>
{% endblock %}
"""
T["admin.html"] = """
{% extends "base.html" %}{% import "macros.html" as m with context %}{% block content %}
<header class="page-head"><div><h1>Панель администратора</h1><p class="page-sub">Мониторинг платформы, споры, выплаты и пользователи</p></div>
<div class="page-actions">
<a class="btn btn-ghost" href="{{ url_for('admin_tools') }}">Инструменты</a>
<a class="btn btn-ghost" href="{{ url_for('admin_bulk') }}">Массовые операции</a>
<a class="btn btn-ghost" href="{{ url_for('admin_settings') }}">Настройки</a>
<a class="btn btn-ghost" href="{{ url_for('admin_system') }}">Система</a>
<a class="btn btn-ghost" href="{{ url_for('export_csv') }}">Экспорт CSV</a></div></header>
<div class="kpi-grid">
{{ m.kpi('Пользователи', stats.users, 'всего аккаунтов', 'pri') }}
{{ m.kpi('Заявки', stats.orders, 'в системе', 'violet') }}
{{ m.kpi('Завершено', stats.done, 'успешных сделок', 'teal') }}
{{ m.kpi('Споры', stats.disputes, 'требуют решения', 'red') }}
{{ m.kpi('Резерв Hold', stats.held|money, 'в сделках', 'amber') }}
{{ m.kpi('Оборот выплат', stats.turnover|money, 'исполнителям', 'teal') }}
{{ m.kpi('Комиссия', stats.revenue|money, 'доход платформы', 'pri') }}
</div>

<!-- Форма создания исполнителя -->
<div class="card card-tight">
<div class="card-head"><h2>Создать исполнителя</h2></div>
<form method="post" action="{{ url_for('admin_create_executor') }}">{{ csrf() }}
<div class="form-grid">
<div class="field"><label>Логин</label><input name="login" required minlength="3"></div>
<div class="field"><label>Имя</label><input name="name" required></div>
</div>
<div class="field"><label>Пароль</label><input type="password" name="password" required minlength="6"></div>
<button class="btn btn-primary btn-block">Создать аккаунт исполнителя</button>
</form>
</div>

<div class="card card-tight"><form method="post" action="{{ url_for('run_timeouts') }}" style="display:flex;gap:14px;align-items:center;flex-wrap:wrap">{{ csrf() }}
<button class="btn btn-ghost">Запустить проверку таймеров</button>
<span class="muted">Авто-приёмка {{ g.settings.auto_accept_days }} дн. · напоминания о сроках · авто-отмена заявок через {{ g.settings.bidding_ttl_days }} дн.</span></form></div>
<div class="card"><div class="card-head"><h2>Открытые споры</h2><span class="pill st-disputed sm">{{ disputes|length }}</span></div>
{% for o in disputes %}<div class="file"><span><a href="{{ url_for('order_detail', oid=o.id) }}"><b>#{{ o.id }} {{ o.title }}</b></a></span>
<span class="muted">{{ o.customer_name }} → {{ o.executor_name }} · <b class="num">{{ o.price|money }}</b></span></div>
{% else %}<p class="muted">Открытых споров нет.</p>{% endfor %}</div>
<div class="card"><div class="card-head"><h2>Заявки на вывод средств</h2></div>
<div class="table-wrap"><table>
<thead><tr><th>Пользователь</th><th>Сумма</th><th>Реквизиты</th><th>Создана</th><th>Решение</th></tr></thead><tbody>
{% for w in wds %}<tr><td><b>{{ w.name }}</b></td><td class="num">{{ w.amount|money }}</td>
<td class="muted">{{ w.details }}</td><td class="muted num">{{ w.created_at|dt }}</td>
<td><div style="display:flex;gap:7px">
<form method="post" action="{{ url_for('withdrawal_decide', wid=w.id, action='approve') }}">{{ csrf() }}
<button class="btn btn-sm btn-ok">Подтвердить</button></form>
<form method="post" action="{{ url_for('withdrawal_decide', wid=w.id, action='reject') }}">{{ csrf() }}
<button class="btn btn-sm btn-danger">Отклонить</button></form></div></td></tr>
{% else %}<tr><td colspan="5" class="muted">Заявок на вывод нет.</td></tr>{% endfor %}</tbody></table></div></div>
<div class="card"><div class="card-head"><h2>Пользователи</h2><span class="muted num">{{ users|length }}</span></div>
<div class="table-wrap"><table>
<thead><tr><th>ID</th><th>Логин</th><th>Имя</th><th>Роль</th><th>Баланс</th><th>Hold</th><th>Управление</th></tr></thead><tbody>
{% for u in users %}<tr><td class="num">{{ u.id }}</td><td class="num">{{ u.login }}</td>
<td><a href="{{ url_for('profile', uid=u.id) }}">{{ u.name }}</a> {{ m.vbadge(u) }}
{% if u.is_blocked %}<span class="pill st-disputed sm">блок</span>{% endif %}</td>
<td>{{ ROLES[u.role] }}</td><td class="num">{{ u.balance|money }}</td><td class="num">{{ u.held|money }}</td>
<td>{% if u.role != 'admin' %}<div style="display:flex;gap:6px;flex-wrap:wrap;align-items:center">
<form method="post" action="{{ url_for('user_block', uid=u.id) }}">{{ csrf() }}
<button class="btn btn-sm {{ 'btn-ok' if u.is_blocked else 'btn-danger' }}">{{ 'Разблокировать' if u.is_blocked else 'Блокировать' }}</button></form>
{% if u.role == 'executor' %}<form method="post" action="{{ url_for('user_verify', uid=u.id) }}">{{ csrf() }}
<button class="btn btn-sm btn-ghost">{{ 'Снять верификацию' if u.is_verified else 'Верифицировать' }}</button></form>{% endif %}
<form method="post" action="{{ url_for('user_adjust', uid=u.id) }}" style="display:flex;gap:5px">{{ csrf() }}
<input name="amount" type="number" step="0.01" placeholder="±₽" style="width:86px;margin:0;padding:7px 9px;font-size:14px">
<input name="note" placeholder="Основание" style="width:120px;margin:0;padding:7px 9px;font-size:14px">
<button class="btn btn-sm btn-ghost">OK</button></form></div>{% else %}<span class="muted">—</span>{% endif %}</td>
</tr>{% endfor %}</tbody></table></div></div>
<div class="card"><div class="card-head"><h2>Последние заявки</h2><a class="btn btn-sm btn-ghost" href="{{ url_for('index') }}">Все заявки</a></div>
<div class="table-wrap"><table>
<thead><tr><th>#</th><th>Тема</th><th>Заказчик</th><th>Исполнитель</th><th>Цена</th><th>Выплачено</th><th>Статус</th></tr></thead><tbody>
{% for o in orders %}<tr><td class="num"><a href="{{ url_for('order_detail', oid=o.id) }}">{{ o.id }}</a></td>
<td>{{ o.title }}</td><td>{{ o.customer_name }}</td><td>{{ o.executor_name or '—' }}</td>
<td class="num">{{ o.price|money }}</td><td class="num">{{ o.paid_amount|money }}</td>
<td>{{ m.badge(o.state, True) }}</td></tr>{% endfor %}</tbody></table></div></div>
{% endblock %}
"""
T["admin_tools.html"] = """
{% extends "base.html" %}{% import "macros.html" as m with context %}{% block content %}
<header class="page-head"><div><h1>Инструменты администратора</h1><p class="page-sub">Обслуживание данных, резервные копии и диагностика</p></div>
<div class="page-actions"><a class="btn btn-ghost" href="{{ url_for('admin_bulk') }}">Массовые операции</a>
<a class="btn btn-ghost" href="{{ url_for('admin_cleanup') }}">Очистка данных</a></div></header>
<div class="kpi-grid">
{{ m.kpi('Таблиц', tables|length, 'в схеме БД', 'pri') }}
{{ m.kpi('Записей', total_rows, 'суммарно', 'teal') }}
{{ m.kpi('Резервных копий', backups|length, 'доступно', 'violet') }}
</div>
<div class="grid"><div>
<div class="card"><div class="card-head"><h2>Наполнение таблиц</h2><span class="muted">минимум 20 записей</span></div>
<div class="table-wrap"><table><thead><tr><th>Таблица</th><th>Записей</th><th>Состояние</th></tr></thead><tbody>
{% for t, c in counts.items() %}<tr><td class="num">{{ t }}</td><td class="num">{{ c }}</td>
<td><span class="pill sm {{ 'st-completed' if c >= 20 else 'st-customer_review' }}">{{ 'норма' if c >= 20 else 'требует дозаполнения' }}</span></td></tr>
{% endfor %}</tbody></table></div>
<form method="post" action="{{ url_for('admin_tools_seed') }}" style="margin-top:16px">{{ csrf() }}
<button class="btn btn-primary btn-block">Дозаполнить все таблицы до 20 записей</button></form></div>
<div class="card"><div class="card-head"><h2>Поиск по всем таблицам</h2></div>
<form method="get" class="inline-form"><input name="q" value="{{ qstr }}" placeholder="Строка для поиска">
<button class="btn btn-ghost">Найти</button></form>
{% if results %}{% for table, rows in results.items() %}
<h3 style="margin:16px 0 8px">{{ table }}</h3>
<div class="table-wrap" style="max-height:280px"><table><tbody>
{% for r in rows %}<tr>{% for k, v in r.items() %}<td><span class="muted">{{ k }}:</span> {{ v }}</td>{% endfor %}</tr>{% endfor %}
</tbody></table></div>{% endfor %}{% endif %}</div>
<div class="card"><div class="card-head"><h2>Диагностика</h2></div>
<div class="svc-actions">
<a class="btn btn-ghost" href="{{ url_for('admin_tools', check=1) }}">Проверка целостности БД</a>
<a class="btn btn-ghost" href="{{ url_for('admin_tools', reconcile=1) }}">Сверка резервов и балансов</a>
<a class="btn btn-ghost" href="{{ url_for('admin_tools_export') }}">Экспорт всей БД (JSON)</a></div>
{% if integrity %}<h3 style="margin:16px 0 8px">Результат integrity_check</h3><pre class="desc">{{ integrity }}</pre>{% endif %}
{% if reconcile %}<h3 style="margin:16px 0 8px">Сверка Hold</h3><pre class="desc">{{ reconcile }}</pre>{% endif %}</div>
</div><div class="sticky">
<div class="card card-tight"><div class="card-head"><h2>Резервные копии</h2></div>
<form method="post" action="{{ url_for('admin_tools_backup') }}">{{ csrf() }}
<button class="btn btn-primary btn-block">Создать резервную копию</button></form>
<div class="table-wrap" style="max-height:320px;margin-top:12px"><table>
<thead><tr><th>Файл</th><th>Размер</th><th></th></tr></thead><tbody>
{% for b in backups %}<tr><td class="num" style="font-size:13.5px">{{ b.name }}</td><td class="num">{{ b.size }}</td>
<td><div style="display:flex;gap:5px">
<a class="btn btn-sm btn-ghost" href="{{ url_for('admin_tools_backup_download', name=b.name) }}">Скачать</a>
<form method="post" action="{{ url_for('admin_tools_backup_restore', name=b.name) }}"
data-confirm="Восстановить копию? Текущая БД будет перезаписана.">{{ csrf() }}
<button class="btn btn-sm btn-danger">Восстановить</button></form></div></td></tr>
{% else %}<tr><td colspan="3" class="muted">Копий нет.</td></tr>{% endfor %}</tbody></table></div></div>
<div class="card card-tight"><div class="card-head"><h2>Рассылка уведомлений</h2></div>
<form method="post" action="{{ url_for('admin_tools_broadcast') }}">{{ csrf() }}
<div class="field"><label>Аудитория</label><select name="role"><option value="">Все пользователи</option>
<option value="customer">Только заказчики</option><option value="executor">Только исполнители</option></select></div>
<div class="field"><label>Текст сообщения</label><textarea name="text" rows="4" required></textarea></div>
<button class="btn btn-primary btn-block">Отправить</button></form></div>
<div class="card card-tight"><div class="card-head"><h2>Быстрые операции</h2></div>
<form method="post" action="{{ url_for('admin_tools_verify_all') }}">{{ csrf() }}
<button class="btn btn-ghost btn-block">Верифицировать всех авторов</button></form>
<form method="post" action="{{ url_for('admin_tools_prune') }}">{{ csrf() }}
<button class="btn btn-ghost btn-block">Очистить прочитанные уведомления &gt; 30 дней</button></form></div>
</div></div>
{% endblock %}
"""
T["admin_bulk.html"] = """
{% extends "base.html" %}{% import "macros.html" as m with context %}{% block content %}
<header class="page-head"><div><h1>Массовые операции</h1><p class="page-sub">Пакетная обработка пользователей, обращений и данных</p></div>
<div class="page-actions"><a class="btn btn-ghost" href="{{ url_for('admin_tools') }}">Инструменты</a></div></header>
<div class="grid-eq">
<div class="card"><div class="card-head"><h2>Верификация исполнителей</h2></div>
<div class="kv"><span>Без верификации</span><b class="num">{{ stats.unverified }}</b></div>
<form method="post" style="margin-top:14px">{{ csrf() }}<input type="hidden" name="action" value="verify_all">
<button class="btn btn-primary btn-block">Верифицировать всех</button></form></div>
<div class="card"><div class="card-head"><h2>Устаревшие обращения</h2></div>
<div class="kv"><span>Открыты более 7 дней</span><b class="num">{{ stats.old_tickets }}</b></div>
<form method="post" style="margin-top:14px">{{ csrf() }}<input type="hidden" name="action" value="close_old_tickets">
<button class="btn btn-ghost btn-block">Закрыть автоматически</button></form></div>
<div class="card"><div class="card-head"><h2>Устаревшие жалобы</h2></div>
<div class="kv"><span>Открыты более 7 дней</span><b class="num">{{ stats.old_reports }}</b></div>
<form method="post" style="margin-top:14px">{{ csrf() }}<input type="hidden" name="action" value="resolve_old_reports">
<button class="btn btn-ghost btn-block">Закрыть по таймауту</button></form></div>
<div class="card"><div class="card-head"><h2>Очистка уведомлений</h2></div>
<div class="kv"><span>Прочитаны, старше 30 дней</span><b class="num">{{ stats.old_notifications }}</b></div>
<form method="post" style="margin-top:14px">{{ csrf() }}<input type="hidden" name="action" value="prune_notifications">
<button class="btn btn-ghost btn-block">Удалить записи</button></form></div>
<div class="card"><div class="card-head"><h2>Нормализация данных</h2></div>
<div class="kv"><span>Записей с legacy-маркером</span><b class="num">{{ stats.word_rows }}</b></div>
<form method="post" style="margin-top:14px">{{ csrf() }}<input type="hidden" name="action" value="cleanup_word">
<button class="btn btn-danger btn-block">Выполнить очистку</button></form></div>
<div class="card"><div class="card-head"><h2>Сброс паролей</h2></div>
<div class="kv"><span>Служебных аккаунтов</span><b class="num">{{ stats.generated_users }}</b></div>
<form method="post" style="margin-top:14px">{{ csrf() }}<input type="hidden" name="action" value="reset_generated_passwords">
<button class="btn btn-ghost btn-block">Установить пароль stud123</button></form></div>
</div>
{% endblock %}
"""
T["admin_cleanup.html"] = """
{% extends "base.html" %}{% import "macros.html" as m with context %}{% block content %}
<header class="page-head"><div><h1>Нормализация данных</h1><p class="page-sub">Удаление служебных маркеров из текстовых полей всех таблиц</p></div>
<div class="page-actions"><a class="btn btn-ghost" href="{{ url_for('admin_tools') }}">Инструменты</a></div></header>
<div class="card" style="max-width:780px">
<p class="muted">Операция удаляет служебные маркеры из всех текстовых полей. Логины служебных аккаунтов приводятся к формату <code>client_*</code> / <code>writer_*</code>, промокоды — к формату <code>PROMO*</code>. Пароль служебных аккаунтов устанавливается в <b>stud123</b>.</p>
{% if counts %}
<div class="table-wrap" style="margin-top:16px"><table><thead><tr><th>Таблица</th><th>Затронутых записей</th></tr></thead><tbody>
{% for t, c in counts.items() %}<tr><td class="num">{{ t }}</td><td class="num">{{ c }}</td></tr>{% endfor %}
</tbody></table></div>
<form method="post" style="margin-top:18px">{{ csrf() }}
<button class="btn btn-danger btn-block" data-confirm="Выполнить нормализацию всех данных?">Выполнить очистку</button></form>
{% else %}<div class="alert alert-ok" style="margin-top:16px"><span>✓</span><span>Служебных маркеров в данных не обнаружено.</span></div>{% endif %}
</div>
{% endblock %}
"""
T["admin_reports.html"] = """
{% extends "base.html" %}{% block content %}
<header class="page-head"><div><h1>Жалобы и модерация</h1><p class="page-sub">Обращения пользователей по объектам платформы</p></div>
<div class="page-actions"><a class="btn btn-ghost" href="{{ url_for('admin_panel') }}">Панель</a></div></header>
<div class="card"><div class="table-wrap"><table>
<thead><tr><th>#</th><th>Заявитель</th><th>Объект</th><th>Причина</th><th>Статус</th><th>Решение</th></tr></thead><tbody>
{% for r in rows %}<tr><td class="num">{{ r.id }}</td><td>{{ r.reporter }}</td>
<td class="num">{{ r.target_type }} #{{ r.target_id }}</td><td>{{ r.reason }}</td>
<td><span class="pill sm {{ 'st-disputed' if r.status == 'open' else 'st-completed' }}">{{ r.status }}</span></td>
<td>{% if r.status == 'open' %}
<form method="post" action="{{ url_for('report_resolve', rid=r.id) }}" style="display:flex;gap:7px">{{ csrf() }}
<input name="resolution" placeholder="Резолюция" style="width:170px;margin:0;padding:7px 10px;font-size:14px">
<button class="btn btn-sm btn-ok">Закрыть</button></form>
{% else %}<span class="muted">{{ r.resolution }}</span>{% endif %}</td></tr>
{% else %}<tr><td colspan="6" class="muted">Жалоб нет.</td></tr>{% endfor %}</tbody></table></div></div>
{% endblock %}
"""
T["system.html"] = """
{% extends "base.html" %}{% import "macros.html" as m with context %}{% block content %}
<header class="page-head"><div><h1>Состояние системы</h1><p class="page-sub">Объёмы данных и активная конфигурация</p></div>
<div class="page-actions"><a class="btn btn-ghost" href="{{ url_for('admin_tools') }}">Инструменты</a>
<a class="btn btn-ghost" href="{{ url_for('admin_settings') }}">Настройки</a></div></header>
<div class="kpi-grid">
{{ m.kpi('База данных', (info.db_size / 1024)|round(1) ~ ' KB', 'размер файла', 'violet') }}
{{ m.kpi('Файлов', info.uploads_count, (info.uploads_size / 1024 / 1024)|round(2) ~ ' MB', 'amber') }}
</div>
<div class="grid"><div class="card"><div class="card-head"><h2>Объём таблиц</h2></div>
<div class="table-wrap"><table><thead><tr><th>Таблица</th><th>Записей</th></tr></thead><tbody>
{% for t, c in info.counts.items() %}<tr><td class="num">{{ t }}</td><td class="num">{{ c }}</td></tr>{% endfor %}
</tbody></table></div></div>
<div class="sticky">
<div class="card card-tight"><div class="card-head"><h2>Активная конфигурация</h2></div>
{% for k, v in info.settings.items() %}<div class="kv"><span>{{ k }}</span><b class="num">{{ v }}</b></div>{% endfor %}</div>
<div class="card card-tight"><div class="card-head"><h2>Последнее админ-действие</h2></div>
{% if info.last_audit %}<p><b>{{ info.last_audit.action }}</b></p>
<p class="muted">{{ info.last_audit.detail }} · {{ info.last_audit.created_at|dt }}</p>
{% else %}<p class="muted">Записей нет.</p>{% endif %}
<a class="btn btn-sm btn-ghost btn-block" href="{{ url_for('admin_audit') }}">Открыть журнал аудита</a></div>
</div></div>
{% endblock %}
"""
T["audit.html"] = """
{% extends "base.html" %}{% block content %}
<header class="page-head"><div><h1>Журнал аудита</h1><p class="page-sub">Действия администраторов платформы</p></div>
<div class="page-actions"><a class="btn btn-ghost" href="{{ url_for('admin_panel') }}">Панель</a></div></header>
<div class="card"><div class="table-wrap"><table>
<thead><tr><th>Дата</th><th>Администратор</th><th>Действие</th><th>Детали</th></tr></thead><tbody>
{% for a in rows %}<tr><td class="muted num">{{ a.created_at|dt }}</td><td>{{ a.name }}</td>
<td><b>{{ a.action }}</b></td><td class="muted">{{ a.detail }}</td></tr>
{% else %}<tr><td colspan="4" class="muted">Записей нет.</td></tr>{% endfor %}</tbody></table></div></div>
{% endblock %}
"""
T["settings.html"] = """
{% extends "base.html" %}{% block content %}
<header class="page-head"><div><h1>Настройки платформы</h1><p class="page-sub">Регламенты сделок, комиссии и продвижение</p></div>
<div class="page-actions"><a class="btn btn-ghost" href="{{ url_for('admin_panel') }}">Панель</a></div></header>
<div class="grid"><div class="card"><form method="post">{{ csrf() }}
<div class="form-grid">
<div class="field"><label>Авто-приёмка, дней</label><input type="number" name="auto_accept_days" min="0" value="{{ g.settings.auto_accept_days }}" required>
<div class="field-hint">0 — мгновенная приёмка (тестовый режим).</div></div>
<div class="field"><label>Лимит правок заказчика</label><input type="number" name="max_revisions" min="0" value="{{ g.settings.max_revisions }}" required></div>
<div class="field"><label>Авто-отмена заявок без ставок, дней</label><input type="number" name="bidding_ttl_days" min="0" value="{{ g.settings.bidding_ttl_days }}" required>
<div class="field-hint">0 — отключено.</div></div>
<div class="field"><label>Комиссия платформы (0–0.9)</label><input type="number" name="commission" min="0" max="0.9" step="0.01" value="{{ g.settings.commission }}" required></div>
<div class="field"><label>Стоимость продвижения, ₽</label><input type="number" name="boost_price" min="0" step="0.01" value="{{ g.settings.boost_price }}" required></div>
<div class="field"><label>Длительность продвижения, дней</label><input type="number" name="boost_days" min="1" value="{{ g.settings.boost_days }}" required></div>
</div>
<div class="field"><label>Объявление в шапке интерфейса</label><textarea name="announcement" rows="2">{{ g.settings.announcement }}</textarea>
<div class="field-hint">Пустое значение отключает баннер.</div></div>
<hr style="border:0;border-top:1px solid var(--line);margin:20px 0">
<h2 style="margin-bottom:12px">💳 ЮKassa (YooKassa)</h2>
<div class="alert alert-info"><span>ℹ</span><div>
<b>Shop ID:</b> {{ YOOKASSA_SHOP_ID }}<br>
<b>Режим:</b> <span style="color:var(--teal);font-weight:700">БОЕВОЙ (LIVE)</span><br>
<b>Webhook URL:</b> <code>{{ url_for('yookassa_webhook', _external=True) }}</code><br>
<small>Укажите этот URL в настройках уведомлений в личном кабинете ЮKassa.</small>
</div></div>
<button class="btn btn-primary btn-block" style="margin-top:16px">Сохранить конфигурацию</button></form>
<p class="muted">Лимит правок применяется к новым заявкам. Комиссия удерживается при выплате исполнителям.</p>
</div><div class="sticky">
<div class="card card-tight"><div class="card-head"><h2>Промокоды</h2></div>
<form method="post" action="{{ url_for('promo_new') }}">{{ csrf() }}
<div class="field"><label>Код</label><input name="code" placeholder="WINTER20" required></div>
<div class="form-grid">
<div class="field"><label>Бонус, %</label><input type="number" name="bonus_pct" min="1" max="100" value="10" required></div>
<div class="field"><label>Активаций</label><input type="number" name="uses_left" min="1" value="100" required></div></div>
<button class="btn btn-primary btn-block">Создать промокод</button></form>
<div class="table-wrap" style="max-height:360px;margin-top:14px"><table>
<thead><tr><th>Код</th><th>%</th><th>Осталось</th><th></th></tr></thead><tbody>
{% for p in promos %}<tr><td><b class="num">{{ p.code }}</b></td><td class="num">+{{ p.bonus_pct }}%</td>
<td class="num">{{ p.uses_left }}</td>
<td><form method="post" action="{{ url_for('promo_toggle', code=p.code) }}">{{ csrf() }}
<button class="btn btn-sm {{ 'btn-danger' if p.active else 'btn-ok' }}">{{ 'Отключить' if p.active else 'Включить' }}</button></form></td></tr>
{% endfor %}</tbody></table></div></div>
</div></div>
{% endblock %}
"""
T["error.html"] = """
<!doctype html><html lang="ru"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>{{ code }} — StudWorks</title>
<link rel="icon" href="{{ url_for('favicon') }}">
<style>
:root{--bg:#f3f5f9;--surface:#fff;--ink:#0e1a2b;--muted:#63748d;--line:#e3e8f0;--pri:#2563eb}
@media(prefers-color-scheme:dark){:root{--bg:#080f1c;--surface:#101a2c;--ink:#e9eff8;--muted:#93a4c0;--line:#22314e;--pri:#6b9bff}}
*{box-sizing:border-box}body{margin:0;font:17px/1.6 -apple-system,BlinkMacSystemFont,"Segoe UI",Roboto,Arial,sans-serif;
background:var(--bg);color:var(--ink);display:grid;place-items:center;min-height:100vh;padding:24px}
.box{background:var(--surface);border:1px solid var(--line);border-radius:18px;padding:56px 44px;text-align:center;max-width:560px;
box-shadow:0 18px 52px rgba(14,26,43,.12)}
.e{font-size:66px;margin-bottom:16px}
h1{font-size:58px;margin:0 0 12px;letter-spacing:-.03em;font-variant-numeric:tabular-nums}
p{color:var(--muted);font-size:18px;margin:0 0 28px}
a{display:inline-flex;align-items:center;gap:9px;background:var(--pri);color:#fff;padding:13px 26px;border-radius:10px;
font-weight:640;font-size:16px;text-decoration:none}
a:hover{filter:brightness(1.08)}
</style></head><body>
<div class="box"><div class="e">{{ emoji }}</div><h1>{{ code }}</h1><p>{{ msg }}</p>
<a href="{{ url_for('index') }}">← На главную</a></div>
</body></html>
"""
T["backup.html"] = """
{% extends "base.html" %}{% import "macros.html" as m with context %}{% block content %}
<header class="page-head"><div><h1>Управление резервными копиями</h1><p class="page-sub">Ежедневные бэкапы, восстановление и настройки</p></div>
<div class="page-actions">
<a class="btn btn-ghost" href="{{ url_for('admin_tools') }}">Инструменты</a>
<a class="btn btn-ghost" href="{{ url_for('admin_system') }}">Система</a>
</div></header>
<div class="grid"><div>
<div class="card card-tight"><div class="card-head"><h2>Настройки автоматических бэкапов</h2></div>
<form method="post">{{ csrf() }}
<div class="form-grid">
<div class="field"><label>Включить ежедневные бэкапы</label>
<div class="field-hint"><input type="checkbox" name="backup_enabled" {% if backup_enabled %}checked{% endif %}> Да</div></div>
<div class="field"><label>Хранить бэкапы, дней</label>
<input type="number" name="backup_max_age" min="1" value="{{ backup_max_age }}" required></div>
</div>
<button class="btn btn-primary btn-block">Сохранить настройки</button></form>
<p class="muted">Бэкапы создаются каждый день в 3:00 по серверному времени.</p></div>
<div class="card card-tight"><div class="card-head"><h2>Создать резервную копию</h2></div>
<form method="post" style="margin-bottom:14px">{{ csrf() }}
<button class="btn btn-primary btn-block">Создать бэкап сейчас</button></form>
<div class="alert alert-info" style="padding:12px"><span>ℹ</span><div>
Текущий каталог бэкапов: <code>{{ backup_dir }}</code><br>
Размер базы данных: <b>{{ '%.1f'|format(info.db_size / 1024) }} KB</b></div></div></div>
<div class="card"><div class="card-head"><h2>Существующие бэкапы</h2><span class="muted num">{{ backups|length }}</span></div>
<div class="table-wrap" style="max-height:400px"><table>
<thead><tr><th>Файл</th><th>Размер</th><th>Дата</th><th>Действия</th></tr></thead><tbody>
{% for b in backups %}<tr><td><b>{{ b.name }}</b></td><td class="num">{{ b.size }}</td>
<td class="muted num">{{ b.date }}</td><td><div style="display:flex;gap:5px">
<a class="btn btn-sm btn-ghost" href="{{ url_for('admin_backup_download', name=b.name) }}">Скачать</a>
<form method="post" action="{{ url_for('admin_backup_restore', name=b.name) }}"
data-confirm="Восстановить копию? Текущая БД будет перезаписана.">{{ csrf() }}
<button class="btn btn-sm btn-danger">Восстановить</button></form>
<form method="post" action="{{ url_for('admin_backup_delete', name=b.name) }}"
data-confirm="Удалить этот бэкап?">{{ csrf() }}
<button class="btn btn-sm btn-ghost">Удалить</button></form></div></td></tr>
{% else %}<tr><td colspan="4" class="muted">Резервных копий пока нет.</td></tr>{% endfor %}</tbody></table></div>
<form method="post" action="{{ url_for('admin_backup_cleanup') }}" style="margin-top:12px">{{ csrf() }}
<button class="btn btn-danger btn-sm">Удалить старые бэкапы</button></form></div>
</div><div class="sticky">
<div class="card card-tight"><div class="card-head"><h2>Инструкция</h2></div>
<ul class="desc" style="margin:0 0 0 20px">
<li><b>Включите ежедневные бэкапы</b> для автоматического создания копий.</li>
<li><b>Храните бэкапы не менее 30 дней</b> для возможности отката.</li>
<li><b>Регулярно проверяйте</b> что бэкапы создаются и их можно скачать.</li>
<li><b>Восстанавливайте</b> из резервной копии в случае проблем с БД.</li>
</ul></div>
<div class="card card-tight"><div class="card-head"><h2>Сохранение данных</h2></div>
<form method="post" action="{{ url_for('profile_export') }}">{{ csrf() }}
<button class="btn btn-ghost btn-block">Экспорт профиля (JSON)</button></form>
<form method="post" action="{{ url_for('admin_backup') }}">{{ csrf() }}
<button class="btn btn-ghost btn-block">Скачать текущий бэкап</button></form></div>
</div></div>
{% endblock %}
"""
T["legal_privacy.html"] = """
{% extends "base.html" %}{% block public %}
<div class="container" style="max-width:800px;margin:60px auto;padding:0 20px 60px">
<div class="card" style="padding:40px 32px">
<h1>Политика конфиденциальности</h1>
<p class="muted" style="margin-top:8px">Последнее обновление: 15 декабря 2024 г.</p>
<div style="margin-top:32px">
<h2>1. Общие положения</h2>
<p>1.1. Настоящая политика конфиденциальности регулирует порядок сбора, хранения и использования персональных данных пользователей платформы StudWorks.</p>
<p>1.2. Использование сервиса означает согласие с данной политикой и условием обработки персональных данных.</p>
<h2>2. Сбор персональных данных</h2>
<p>2.1. При регистрации мы собираем: имя, email, телефон, учебное заведение, специальность.</p>
<p>2.2. При размещении заказа или выполнении работ—we收集 контактные данные, резюме, портфолио.</p>
<p>2.3. Технические данные: IP-адрес, устройство, браузер, cookies.</p>
<h2>3. Цели обработки данных</h2>
<p>3.1. Предоставление доступа к сервису и его функциям.</p>
<p>3.2. Идентификация пользователя и обеспечение безопасности.</p>
<p>3.3. Обработка заказов, выполнение работ, расчеты.</p>
<p>3.4. Отправка уведомлений о статусе заказов.</p>
<p>3.5. Улучшение качества сервиса и разработка новых функций.</p>
<h2>4. Хранение данных</h2>
<p>4.1. Персональные данные хранятся в зашифрованном виде на защищенных серверах.</p>
<p>4.2. Данные заказов и работ хранятся в течение срока, необходимого для выполнения обязательств и возврата средств.</p>
<p>4.3. Пользователь может удалить аккаунт — данные будут удалены в течение 30 дней.</p>
<h2>5. Передача данных третьим лицам</h2>
<p>5.1. Мы не передаем персональные данные третьим лицам за исключением случаев, предусмотренных законом.</p>
<p>5.2. Для обработки платежей через ЮKassa передаются необходимые данные для проведения транзакции.</p>
<p>5.3. При сотрудничестве с подрядчиками (техподдержка, сервисы уведомлений) обеспечивается конфиденциальность.</p>
<h2>6. Права пользователей</h2>
<p>6.1. Получить доступ к своим персональным данным.</p>
<p>6.2. Требовать исправления или удаления данных.</p>
<p>6.3. Ограничить обработку или возразить против неё.</p>
<p>6.4. Перенести данные в другую систему (portability).</p>
<p>6.5. Отозвать согласие на обработку данных.</p>
<h2>7. Безопасность</h2>
<p>7.1. Используем шифрование SSL/TLS для передачи данных.</p>
<p>7.2. Регулярные аудиты безопасности и тестирование уязвимостей.</p>
<p>7.3. Двухфакторная аутентификация для администраторов.</p>
<p>7.4. Ограничение доступа к персональным данным только уполномоченным лицам.</p>
<h2>8. Изменения в политике</h2>
<p>8.1. Мы оставляем за собой право вносить изменения в эту политику.</p>
<p>8.2. Новая версия публикуется на странице с датой последнего обновления.</p>
<p>8.3. Продолжение использования сервиса после изменений означаетAcceptation новых условий.</p>
<h2>9. Контакты</h2>
<p>По вопросам политики конфиденциальности обращайтесь: support@studworks.ru</p>
</div>
</div>
</div>
{% endblock %}
"""
T["legal_terms.html"] = """
{% extends "base.html" %}{% block public %}
<div class="container" style="max-width:800px;margin:60px auto;padding:0 20px 60px">
<div class="card" style="padding:40px 32px">
<h1>Пользовательское соглашение</h1>
<p class="muted" style="margin-top:8px">Последнее обновление: 15 декабря 2024 г.</p>
<div style="margin-top:32px">
<h2>1. Общие положения</h2>
<p>1.1. Настоящее соглашение регулирует отношения между пользователем и платформой StudWorks.</p>
<p>1.2. Пользователь принимает все условия соглашения при регистрации или первом использовании сервиса.</p>
<h2>2. Определения</h2>
<p>2.1. <b>Заказчик</b> — пользователь, размещающий заказ на выполнение работы.</p>
<p>2.2. <b>Исполнитель</b> — пользователь, выполняющий заказы.</p>
<p>2.3. <b>Администратор</b> — представители платформы, обеспечивающие функционирование сервиса.</p>
<p>2.4. <b>Работа</b> — академическая работа, выполненная по заказу.</p>
<h2>3. Регистрация и аккаунт</h2>
<p>3.1. Для использования сервиса требуется регистрация с достоверными данными.</p>
<p>3.2. Пользователь несет ответственность за сохранность учетных данных.</p>
<p>3.3. Администратор может заблокировать аккаунт при нарушении условий соглашения.</p>
<h2>4. Обязанности заказчика</h2>
<p>4.1. Предоставить полную и достоверную информацию о заказе.</p>
<p>4.2. Своевременно оплатить работу после приёмки.</p>
<p>4.3. Не требовать выполнения работы, противоречащей законодательству.</p>
<p>4.4. Не использовать услуги в мошеннических целях.</p>
<h2>5. Обязанности исполнителя</h2>
<p>5.1. Выполнять работу качественно и в срок.</p>
<p>5.2. Не плагиатировать чужие работы без разрешения.</p>
<p>5.3. Не раскрывать конфиденциальную информацию заказчика.</p>
<p>5.4. Соблюдать этические нормы академической честности.</p>
<h2>6. Порядок размещения и выполнения заказов</h2>
<p>6.1. Заказчик публикует заказ с описанием, бюджетом и сроками.</p>
<p>6.2. Исполнители делают ставки. Заказчик выбирает подходящую.</p>
<p>6.3. После выбора исполнителя средства замораживаются (Hold).</p>
<p>6.4. Работа выполняется поэтапно с возможностью правок в рамках лимита.</p>
<p>6.5. После приёмки работы средства переводятся исполнителю.</p>
<h2>7. Оплата и комиссии</h2>
<p>7.1. Комиссия платформы: от 5% до 15% в зависимости от суммы заказа.</p>
<p>7.2. Оплата производится через ЮKassa (платежные карты, электронные кошельки).</p>
<p>7.3. Возврат средств возможен в случае отмены заказа до начала выполнения.</p>
<p>7.4. Споры разрешаются администратором на основе представленных материалов.</p>
<h2>8. Интеллектуальная собственность</h2>
<p>8.1. Права на выполненную работу переходят заказчику после полной оплаты.</p>
<p>8.2. Исполнитель сохраняет право использовать свои методы и подходы.</p>
<p>8.3. Заказчик не может претендовать на авторство чужих работ.</p>
<h2>9. Ответственность</h2>
<p>9.1. Пользователи несут ответственность за нарушение условий соглашения.</p>
<p>9.2. Платформа не несет ответственности за содержание выполненных работ.</p>
<p>9.3. Платформа не является участником гражданского договора между заказчиком и исполнителем.</p>
<h2>10. Прекращение действия соглашения</h2>
<p>10.1. Пользователь может удалить аккаунт в любое время.</p>
<p>10.2. Администратор может заблокировать аккаунт при нарушении законодательства.</p>
<p>10.3. После удаления аккаунта данные хранятся в архиве в течение 5 лет.</p>
<h2>11. Заключительные положения</h2>
<p>11.1. Платформа оставляет за собой право изменять условия соглашения.</p>
<p>11.2. Новая версия вступает в силу с даты публикации.</p>
<p>11.3. Взаимодействие с платформой регулируется законодательством Российской Федерации.</p>
<h2>12. Контакты</h2>
<p>По вопросам пользовательского соглашения: legal@studworks.ru</p>
</div>
</div>
</div>
{% endblock %}
"""
T["legal_offer.html"] = """
{% extends "base.html" %}{% block public %}
<div class="container" style="max-width:800px;margin:60px auto;padding:0 20px 60px">
<div class="card" style="padding:40px 32px">
<h1>Публичная оферта</h1>
<p class="muted" style="margin-top:8px">Последнее обновление: 15 декабря 2024 г.</p>
<div style="margin-top:32px">
<h2>1. Общие положения</h2>
<p>1.1. Настоящая публичная оферта (далее — Оферта) является публичной офертой в соответствии со статьей 437 ГК РФ.</p>
<p>1.2. Акцепт офертыequivalent заключению договора на условиях, изложенных ниже.</p>
<p>1.3. Оферта вступает в силу с момента акцепта и действует бессрочно.</p>
<h2>2. Определения</h2>
<p>2.1. <b>Клиент</b> — физическое или юридическое лицо, акцептовавшее оферту.</p>
<p>2.2. <b>Платформа</b> — интерактивный сайт и сервисы StudWorks.</p>
<p>2.3. <b>Услуга</b> — посредничество в заключении договоров между заказчиками и исполнителями.</p>
<h2>3. Предмет оферты</h2>
<p>3.1. Платформа предоставляет услуги по размещению и поиску заказов на выполнение академических работ.</p>
<p>3.2. Платформа обеспечивает: хранение данных, расчеты, защиту прав сторон, арбитраж споров.</p>
<p>3.3. Платформа не является стороной договора между заказчиком и исполнителем.</p>
<h2>4. Услуги платформы</h2>
<p>4.1. <b>Размещение заказа</b> — публикация запроса на выполнение работы с указанием требований.</p>
<p>4.2. <b>Выполнение заказа</b> — оказание услуг по выполнению академических работ.</p>
<p>4.3. <b>Хранение материалов</b> — сохранение загруженных файлов и переписки в течение срока хранения.</p>
<p>4.4. <b>Обработка платежей</b> — проведение платежей через ЮKassa с использованием Hold-机制.</p>
<p>4.5. <b>Арбитраж споров</b> — рассмотрение разногласий между сторонами и вынесение решений.</p>
<h2>5. Порядок оказания услуг</h2>
<p>5.1. Клиент регистрируется на платформе и подтверждает личность.</p>
<p>5.2. Заказчик размещает заказ с описанием, бюджетом и сроками.</p>
<p>5.3. Исполнители делают ставки. Заказчик выбирает исполнителя.</p>
<p>5.4. Средства замораживаются на счете платформы (Hold).</p>
<p>5.5. Исполнитель выполняет работу в согласованные сроки.</p>
<p>5.6. Заказчик принимает или отклоняет работу.</p>
<p>5.7. При принятии средства переводятся исполнителю. При отклонении — открывается спор.</p>
<h2>6. Цена и порядок расчетов</h2>
<p>6.1. Комиссия платформы: 5% для заказов до 5000₽, 10% — от 5000₽ до 20000₽, 15% — свыше 20000₽.</p>
<p>6.2. Оплата производится через ЮKassa: карты Visa/Mastercard/Mir, электронные кошельки, мобильные платежи.</p>
<p>6.3. Средства замораживаются при выборе исполнителя и Released после приёмки работы.</p>
<p>6.4. В случае спора средства remain на счете платформы до решения арбитра.</p>
<p>6.5. Исполнитель может вывести средства на банковскую карту после перевода.</p>
<h2>7. Права и обязанности сторон</h2>
<h3>Обязанности платформы:</h3>
<p>7.1. Обеспечить техническую работоспособность сервиса.</p>
<p>7.2. Защитить персональные данные пользователей в соответствии с политикой конфиденциальности.</p>
<p>7.3. Обеспечить безопасность платежей через лицензированный платёжный оператор.</p>
<p>7.4. Рассмотреть споры и вынести объективное решение.</p>
<h3>Права платформы:</h3>
<p>7.5. Вносить изменения в условия сервиса с уведомлением пользователей.</p>
<p>7.6. Блокировать аккаунты, нарушающие условия соглашения.</p>
<p>7.7. Отказаться от оказания услуг без указания причин с уведомлением за 7 дней.</p>
<h3>Обязанности клиента:</h3>
<p>7.8. Предоставить достоверную информацию при регистрации.</p>
<p>7.9. Соблюдать условия сделки с контрагентом.</p>
<p>7.10. Не использовать сервис в противоправных целях.</p>
<p>7.11. Соблюдать авторские права и не плагиатировать.</p>
<h3>Права клиента:</h3>
<p>7.12. Получать полную информацию об услугах.</p>
<p>7.13. Получать квалифицированную помощь в решении вопросов.</p>
<p>7.14. Обжаловать решения администратора в установленном порядке.</p>
<h2>8. Ответственность сторон</h2>
<p>8.1. Платформа не несет ответственности за содержание выполненных работ.</p>
<p>8.2. Платформа не отвечает за действия third parties (например, банки, платежные системы).</p>
<p>8.3. Клиент несет ответственность за достоверность предоставленной информации.</p>
<p>8.4. Клиент несет ответственность за нарушение авторских прав третьих лиц.</p>
<p>8.5. Платформа не несет ответственности за убытки, вызванные форс-мажорными обстоятельствами.</p>
<h2>9. Форс-мажор</h2>
<p>9.1. Стороны освобождаются от ответственности при наступлении форс-мажора.</p>
<p>9.2. К форс-мажору относятся: стихийные бедствия, войны, эпидемии, блокировки сервисов, сбои в работе интернета.</p>
<p>9.3. Сторона, столкнувшаяся с форс-мажором, должна уведомить другую сторону в течение 24 часов.</p>
<h2>10. Прекращение и расторжение</h2>
<p>10.1. Настоящая оферта вступает в силу с момента акцепта и действует бессрочно.</p>
<p>10.2. Клиент может расторгнуть отношения с платформой, удалив аккаунт.</p>
<p>10.3. Платформа может прекратить предоставление услуг при системных отключениях или нарушении условий оферты.</p>
<p>10.4. После прекращения действия обязательства по хранению данных сохраняются в течение 5 лет.</p>
<h2>11. Разрешение споров</h2>
<p>11.1. Споры между сторонами разрешаются путем переговоров.</p>
<p>11.2. При недостижении договоренности спор передается на рассмотрение в суд по месту регистрации платформы.</p>
<p>11.3. Применимое право — законодательство Российской Федерации.</p>
<h2>12. Заключительные положения</h2>
<p>12.1. Вся переписка между сторонами осуществляется через форму обратной связи на платформе.</p>
<p>12.2. Уведомления направляются на email, указанный при регистрации.</p>
<p>12.3. Платформа оставляет за собой право изменять условия оферты. Новая версия вступает в силу через 7 дней после публикации.</p>
<p>12.4. Во всем остальном, что не урегулировано настоящей офертой, применяются нормы ГК РФ и иных действующих нормативных актов.</p>
<h2>13. Контактная информация</h2>
<p>Платформа StudWorks</p>
<p>Email: info@studworks.ru</p>
<p>Телефон: +7 (800) 123-45-67</p>
<p>Юридический адрес: г. Москва, ул. Науки, д. 1, офис 100</p>
</div>
</div>
</div>
{% endblock %}
"""
T["legal_cookies.html"] = """
{% extends "base.html" %}{% block public %}
<div class="container" style="max-width:800px;margin:60px auto;padding:0 20px 60px">
<div class="card" style="padding:40px 32px">
<h1>Политика в использовании cookies</h1>
<p class="muted" style="margin-top:8px">Последнее обновление: 15 декабря 2024 г.</p>
<div style="margin-top:32px">
<h2>1. Что такое cookies?</h2>
<p>1.1. Cookies — это небольшие текстовые файлы, которые сохраняются на вашем устройстве при посещении веб-сайта.</p>
<p>1.2. Они позволяют сайту запоминать ваши действия и предпочтения в течение определенного времени.</p>
<h2>2. Какие cookies мы используем</h2>
<p>2.1. <b>Необходимые cookies</b> — обеспечивают основную функциональность сайта (аутентификация, сессии).</p>
<p>2.2. <b>Функциональные cookies</b> — запоминают ваши предпочтения (язык, регион, тема оформления).</p>
<p>2.3. <b>Аналитические cookies</b> — собирают информацию о посещаемости и использовании сайта (Yandex.Metrica, Google Analytics).</p>
<p>2.4. <b>Рекламные cookies</b> — используются для показа релевантной рекламы (опционально).</p>
<h2>3. Цели использования cookies</h2>
<p>3.1. Идентификация пользователя при входе в систему.</p>
<p>3.2. Сохранение сессии и предотвращение несанкционированного доступа.</p>
<p>3.3. Запоминание ваших настроек и предпочтений.</p>
<p>3.4. Анализ поведения пользователей для улучшения сервиса.</p>
<p>3.5. Персонализация контента и рекламных материалов.</p>
<h2>4. Как управлять cookies</h2>
<p>4.1. Вы можете настроить браузер на блокировку или удаление cookies.</p>
<p>4.2. В браузерах есть настройки: "Конфиденциальность" или "Куки и другие данные сайтов".</p>
<p>4.3. Блокировка cookies может привести к снижению функциональности сайта.</p>
<h2>5. Третьи стороны</h2>
<p>5.1. Мы используем сервисы аналитики (Yandex.Metrica, Google Analytics) — они могут использовать свои cookies.</p>
<p>5.2. Платежные шлюзы (ЮKassa) используют свои cookies для обработки платежей.</p>
<p>5.3. Социальные сети могут использовать cookies при интеграции (поделиться, авторизация).</p>
<h2>6. Срок хранения</h2>
<p>6.1. Необходимые cookies: до окончания сессии или 30 дней.</p>
<p>6.2. Функциональные cookies: до 1 года.</p>
<p>6.3. Аналитические cookies: до 2 лет.</p>
<h2>7. Изменения в политике</h2>
<p>7.1. Мы оставляем за собой право изменять эту политику.</p>
<p>7.2. Новая версия публикуется с датой последнего обновления.</p>
<p>7.3. Продолжение использования сайта означает принятие изменений.</p>
<h2>8. Контакты</h2>
<p>По вопросам использования cookies обращайтесь: privacy@studworks.ru</p>
</div>
</div>
</div>
{% endblock %}
"""
app.jinja_loader = DictLoader(T)

# ============================== ЗАПУСК ======================================
init_db()
ensure_columns("users", {"last_seen": "TEXT", "is_available": "INTEGER NOT NULL DEFAULT 1",
                          "ref_code": "TEXT", "referred_by": "INTEGER",
                          "prefs": "TEXT NOT NULL DEFAULT ''", "is_public": "INTEGER NOT NULL DEFAULT 1",
                          "theme": "TEXT NOT NULL DEFAULT ''", "is_verified": "INTEGER NOT NULL DEFAULT 0",
                          "avatar": "TEXT"})
ensure_columns("orders", {"tags": "TEXT NOT NULL DEFAULT ''", "boosted_until": "TEXT",
                           "assigned_at": "TEXT", "started_at": "TEXT",
                           "paid_amount": "REAL NOT NULL DEFAULT 0", "payment_bid_id": "INTEGER REFERENCES bids(id)"})
ensure_columns("bids", {"counter_price": "REAL", "counter_days": "INTEGER"})
ensure_columns("reviews", {"reply": "TEXT", "reply_at": "TEXT"})
seed()
try:
    _counts = ensure_min_entities(MIN_ROWS)
    _changed = remove_demo_word()
    _under = [t for t, c in _counts.items() if c < MIN_ROWS]
    print(f"База данных: {sum(_counts.values())} записей в {len(TABLES)} таблицах (минимум {MIN_ROWS}).")
    print(f"Нормализация данных: затронуто таблиц — {len(_changed)}.")
    if _under:
        print("Требуют внимания:", ", ".join(_under))
except Exception as _e:
    print("Инициализация данных пропущена:", _e)

if __name__ == "__main__":
    threading.Thread(target=timeout_worker, daemon=True).start()
    st = load_settings()
    print("=" * 76) 
    print("StudWorks — http://127.0.0.1:5000")
    print("Доступ: admin/admin123 · student/student123 · author/author123 · client_1/stud123")
    print(f"Авто-приёмка: {st['auto_accept_days']} дн. · Правки: {st['max_revisions']} · "
          f"Комиссия: {st['commission']:.0%} · TTL заявок: {st['bidding_ttl_days']} дн.")
    print(f"Продвижение: {st['boost_price']:.0f} ₽ / {st['boost_days']} дн. · Промокод: STUD10")
    yk_status = "✅ НАСТРОЕНА" if YOOKASSA_AVAILABLE else "❌ SDK не установлен (pip install yookassa)"
    print(f"ЮKassa: {yk_status} (БОЕВОЙ РЕЖИМ · Shop ID: {YOOKASSA_SHOP_ID})")
    print(f"Webhook URL: http://127.0.0.1:5000/webhook/yookassa")
    print("Разделы: /overview · /board · /admin/tools · /api/v1/me · Поиск: Ctrl/Cmd+K")
    print("=" * 76)
    port = int(os.environ.get("PORT", 5000)) 
    app.run(host="0.0.0.0", port=port, debug=False)
