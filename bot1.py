import hashlib
import html
import json
import os
import random
import sqlite3
import time
import urllib.request
from typing import Optional, Dict, List, Tuple

# =========================
# OPTIONAL PILLOW
# =========================

try:
    from PIL import Image, ImageDraw, ImageFont, ImageOps
    PILLOW_AVAILABLE = True
except Exception:
    PILLOW_AVAILABLE = False

# =========================
# НАСТРОЙКИ
# =========================

BOT_TOKEN = "8004806135:AAENuVKg7tFaYmhjWEDEcZbmUhbA9L0SBlM"
API_URL = f"https://api.telegram.org/bot{BOT_TOKEN}/"

ADMIN_ID = 6991875

DB_DIR = "data"
DB_PATH = os.path.join(DB_DIR, "bot.db")
MEDIA_DIR = os.path.join(DB_DIR, "media")

os.makedirs(DB_DIR, exist_ok=True)
os.makedirs(MEDIA_DIR, exist_ok=True)

AUTO_ADD_INTERVAL = 300  # 5 минут

RARITY_CHANCES = {
    "common": 70,
    "rare": 20,
    "epic": 8,
    "legendary": 2,
}

RARITY_LABELS = {
    "common": "⚪ Обычная",
    "rare": "🔵 Редкая",
    "epic": "🟣 Эпическая",
    "legendary": "🟡 Легендарная",
}

RARITY_EMOJI = {
    "common": "▫",
    "rare": "🔹",
    "epic": "✨",
    "legendary": "👑",
}

USER_STATE: Dict[int, str] = {}

# =========================
# API
# =========================

def api_request(method: str, data: Optional[dict] = None) -> dict:
    url = API_URL + method

    if data is not None:
        encoded = json.dumps(data).encode("utf-8")
        request = urllib.request.Request(
            url,
            data=encoded,
            headers={"Content-Type": "application/json"},
            method="POST"
        )
    else:
        request = urllib.request.Request(url, method="GET")

    with urllib.request.urlopen(request, timeout=60) as response:
        return json.loads(response.read().decode("utf-8"))


def get_updates(offset: Optional[int] = None, timeout: int = 30) -> list:
    payload = {"timeout": timeout}
    if offset is not None:
        payload["offset"] = offset

    result = api_request("getUpdates", payload)
    return result.get("result", [])


def send_message(chat_id: int, text: str, reply_markup: Optional[dict] = None) -> None:
    payload = {
        "chat_id": chat_id,
        "text": text,
        "parse_mode": "HTML",
        "disable_web_page_preview": True
    }
    if reply_markup is not None:
        payload["reply_markup"] = reply_markup

    api_request("sendMessage", payload)


def send_photo(chat_id: int, photo_path: str, caption: Optional[str] = None, reply_markup: Optional[dict] = None) -> None:
    boundary = "----PythonTelegramBotBoundary"
    body_parts = []

    def add_field(name: str, value: str) -> None:
        body_parts.append(f"--{boundary}\r\n".encode())
        body_parts.append(f'Content-Disposition: form-data; name="{name}"\r\n\r\n'.encode())
        body_parts.append(value.encode("utf-8"))
        body_parts.append(b"\r\n")

    add_field("chat_id", str(chat_id))

    if caption:
        add_field("caption", caption)
        add_field("parse_mode", "HTML")

    if reply_markup:
        add_field("reply_markup", json.dumps(reply_markup, ensure_ascii=False))

    body_parts.append(f"--{boundary}\r\n".encode())
    body_parts.append(b'Content-Disposition: form-data; name="photo"; filename="quote.jpg"\r\n')
    body_parts.append(b"Content-Type: image/jpeg\r\n\r\n")
    with open(photo_path, "rb") as f:
        body_parts.append(f.read())
    body_parts.append(b"\r\n")
    body_parts.append(f"--{boundary}--\r\n".encode())

    body = b"".join(body_parts)

    request = urllib.request.Request(
        API_URL + "sendPhoto",
        data=body,
        headers={"Content-Type": f"multipart/form-data; boundary={boundary}"},
        method="POST"
    )

    with urllib.request.urlopen(request, timeout=120) as response:
        response.read()


def download_file(url: str, save_path: str) -> bool:
    try:
        urllib.request.urlretrieve(url, save_path)
        return True
    except Exception as e:
        print("Ошибка загрузки файла:", e)
        return False


def get_user_profile_photo_path(user_id: int) -> Optional[str]:
    try:
        result = api_request("getUserProfilePhotos", {
            "user_id": user_id,
            "limit": 1
        })

        photos = result.get("result", {}).get("photos", [])
        if not photos:
            return None

        sizes = photos[0]
        if not sizes:
            return None

        file_id = sizes[-1]["file_id"]

        file_info = api_request("getFile", {"file_id": file_id})
        file_path = file_info.get("result", {}).get("file_path")
        if not file_path:
            return None

        file_url = f"https://api.telegram.org/file/bot{BOT_TOKEN}/{file_path}"
        local_path = os.path.join(MEDIA_DIR, f"user_{user_id}.jpg")

        if download_file(file_url, local_path):
            return local_path

    except Exception as e:
        print("Ошибка получения фото профиля:", e)

    return None

# =========================
# КЛАВИАТУРЫ
# =========================

def private_keyboard(is_admin: bool = False) -> dict:
    rows = [
        [{"text": "🎲 Рандомная цитата"}],
        [{"text": "👤 Кабинет"}],
    ]

    if is_admin:
        rows.append([{"text": "🛠 Админ-панель"}])

    return {
        "keyboard": rows,
        "resize_keyboard": True,
        "input_field_placeholder": "Выбери действие..."
    }


def admin_keyboard() -> dict:
    return {
        "keyboard": [
            [{"text": "➕ Добавить цитату"}],
            [{"text": "⚙️ Автосохранение: вкл/выкл"}],
            [{"text": "🚫 Забанить"}, {"text": "✅ Разбанить"}],
            [{"text": "📊 Статистика"}],
            [{"text": "🔙 Назад"}]
        ],
        "resize_keyboard": True,
        "input_field_placeholder": "Панель администратора..."
    }

# =========================
# DB
# =========================

def db_connect():
    return sqlite3.connect(DB_PATH)


def init_db() -> None:
    conn = db_connect()
    cur = conn.cursor()

    cur.execute("""
        CREATE TABLE IF NOT EXISTS players (
            user_id INTEGER PRIMARY KEY,
            username TEXT,
            first_name TEXT,
            opens_count INTEGER DEFAULT 0,
            common_count INTEGER DEFAULT 0,
            rare_count INTEGER DEFAULT 0,
            epic_count INTEGER DEFAULT 0,
            legendary_count INTEGER DEFAULT 0,
            banned INTEGER DEFAULT 0
        )
    """)

    cur.execute("""
        CREATE TABLE IF NOT EXISTS loot_messages (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            text TEXT NOT NULL,
            rarity TEXT NOT NULL,
            source_type TEXT DEFAULT 'manual',
            source_user_id INTEGER,
            source_author_name TEXT,
            text_hash TEXT UNIQUE,
            created_at INTEGER NOT NULL
        )
    """)

    cur.execute("""
        CREATE TABLE IF NOT EXISTS group_messages (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            chat_id INTEGER NOT NULL,
            message_id INTEGER NOT NULL,
            user_id INTEGER,
            username TEXT,
            first_name TEXT,
            text TEXT NOT NULL,
            text_hash TEXT NOT NULL UNIQUE,
            used_for_loot INTEGER DEFAULT 0,
            created_at INTEGER NOT NULL
        )
    """)

    cur.execute("""
        CREATE TABLE IF NOT EXISTS drops (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER NOT NULL,
            loot_message_id INTEGER NOT NULL,
            rarity TEXT NOT NULL,
            dropped_at INTEGER NOT NULL
        )
    """)

    cur.execute("""
        CREATE TABLE IF NOT EXISTS settings (
            key TEXT PRIMARY KEY,
            value TEXT NOT NULL
        )
    """)

    cur.execute("INSERT OR IGNORE INTO settings (key, value) VALUES ('last_auto_add_ts', '0')")
    cur.execute("INSERT OR IGNORE INTO settings (key, value) VALUES ('auto_save_enabled', '1')")

    conn.commit()
    conn.close()

# =========================
# SETTINGS
# =========================

def get_setting(key: str, default: str = "0") -> str:
    conn = db_connect()
    cur = conn.cursor()
    cur.execute("SELECT value FROM settings WHERE key = ?", (key,))
    row = cur.fetchone()
    conn.close()
    return row[0] if row else default


def set_setting(key: str, value: str) -> None:
    conn = db_connect()
    cur = conn.cursor()
    cur.execute("""
        INSERT INTO settings (key, value)
        VALUES (?, ?)
        ON CONFLICT(key) DO UPDATE SET value = excluded.value
    """, (key, value))
    conn.commit()
    conn.close()


def is_auto_save_enabled() -> bool:
    return get_setting("auto_save_enabled", "1") == "1"


def toggle_auto_save() -> bool:
    new_value = "0" if is_auto_save_enabled() else "1"
    set_setting("auto_save_enabled", new_value)
    return new_value == "1"

# =========================
# HELPERS
# =========================

def normalize_text(text: str) -> str:
    return " ".join((text or "").strip().lower().split())


def make_text_hash(text: str) -> str:
    return hashlib.sha256(normalize_text(text).encode("utf-8")).hexdigest()


def safe_display_name(username: Optional[str], first_name: Optional[str]) -> str:
    if first_name:
        return first_name
    if username:
        return username
    return "Аноним"


def is_admin(user_id: int) -> bool:
    return user_id == ADMIN_ID


def roll_rarity() -> str:
    number = random.randint(1, 100)
    current = 0

    for rarity, chance in RARITY_CHANCES.items():
        current += chance
        if number <= current:
            return rarity

    return "common"

# =========================
# PLAYERS
# =========================

def get_or_create_player(user_id: int, username: Optional[str], first_name: Optional[str]) -> Dict:
    conn = db_connect()
    cur = conn.cursor()

    cur.execute("""
        SELECT user_id, username, first_name, opens_count,
               common_count, rare_count, epic_count, legendary_count, banned
        FROM players
        WHERE user_id = ?
    """, (user_id,))
    row = cur.fetchone()

    if row is None:
        cur.execute("""
            INSERT INTO players (
                user_id, username, first_name,
                opens_count, common_count, rare_count, epic_count, legendary_count, banned
            ) VALUES (?, ?, ?, 0, 0, 0, 0, 0, 0)
        """, (user_id, username, first_name))
        conn.commit()

        cur.execute("""
            SELECT user_id, username, first_name, opens_count,
                   common_count, rare_count, epic_count, legendary_count, banned
            FROM players
            WHERE user_id = ?
        """, (user_id,))
        row = cur.fetchone()
    else:
        cur.execute("""
            UPDATE players
            SET username = ?, first_name = ?
            WHERE user_id = ?
        """, (username, first_name, user_id))
        conn.commit()

        cur.execute("""
            SELECT user_id, username, first_name, opens_count,
                   common_count, rare_count, epic_count, legendary_count, banned
            FROM players
            WHERE user_id = ?
        """, (user_id,))
        row = cur.fetchone()

    conn.close()

    return {
        "user_id": row[0],
        "username": row[1],
        "first_name": row[2],
        "opens_count": row[3],
        "common_count": row[4],
        "rare_count": row[5],
        "epic_count": row[6],
        "legendary_count": row[7],
        "banned": row[8],
    }


def is_banned(user_id: int) -> bool:
    conn = db_connect()
    cur = conn.cursor()
    cur.execute("SELECT banned FROM players WHERE user_id = ?", (user_id,))
    row = cur.fetchone()
    conn.close()
    return bool(row and row[0] == 1)


def set_ban(user_id: int, banned: int) -> None:
    conn = db_connect()
    cur = conn.cursor()
    cur.execute("""
        INSERT INTO players (
            user_id, username, first_name,
            opens_count, common_count, rare_count, epic_count, legendary_count, banned
        ) VALUES (?, NULL, NULL, 0, 0, 0, 0, 0, ?)
        ON CONFLICT(user_id) DO UPDATE SET banned = excluded.banned
    """, (user_id, banned))
    conn.commit()
    conn.close()

# =========================
# LOOT / QUOTES
# =========================

def add_loot_message(
    text: str,
    rarity: str,
    source_type: str = "manual",
    source_user_id: Optional[int] = None,
    source_author_name: Optional[str] = None
) -> Tuple[bool, Optional[int]]:
    text = (text or "").strip()
    if len(text) < 3:
        return False, None

    text_hash = make_text_hash(text)

    conn = db_connect()
    cur = conn.cursor()

    cur.execute("SELECT id FROM loot_messages WHERE text_hash = ?", (text_hash,))
    row = cur.fetchone()
    if row:
        conn.close()
        return False, row[0]

    cur.execute("""
        INSERT INTO loot_messages (
            text, rarity, source_type, source_user_id, source_author_name, text_hash, created_at
        )
        VALUES (?, ?, ?, ?, ?, ?, ?)
    """, (
        text, rarity, source_type, source_user_id, source_author_name, text_hash, int(time.time())
    ))

    loot_id = cur.lastrowid
    conn.commit()
    conn.close()
    return True, loot_id


def get_random_loot() -> Optional[Dict]:
    conn = db_connect()
    cur = conn.cursor()

    rarity = roll_rarity()

    cur.execute("""
        SELECT id, text, rarity, source_user_id, source_author_name
        FROM loot_messages
        WHERE rarity = ?
        ORDER BY RANDOM()
        LIMIT 1
    """, (rarity,))
    row = cur.fetchone()

    if row is None:
        cur.execute("""
            SELECT id, text, rarity, source_user_id, source_author_name
            FROM loot_messages
            ORDER BY RANDOM()
            LIMIT 1
        """)
        row = cur.fetchone()

    conn.close()

    if row is None:
        return None

    return {
        "id": row[0],
        "text": row[1],
        "rarity": row[2],
        "source_user_id": row[3],
        "source_author_name": row[4],
    }


def save_drop(user_id: int, loot_message_id: int, rarity: str) -> None:
    conn = db_connect()
    cur = conn.cursor()

    column = f"{rarity}_count"

    cur.execute("""
        INSERT INTO drops (user_id, loot_message_id, rarity, dropped_at)
        VALUES (?, ?, ?, ?)
    """, (user_id, loot_message_id, rarity, int(time.time())))

    cur.execute(f"""
        UPDATE players
        SET opens_count = opens_count + 1,
            {column} = {column} + 1
        WHERE user_id = ?
    """, (user_id,))

    conn.commit()
    conn.close()

# =========================
# GROUP MESSAGE STORAGE
# =========================

def save_group_message(
    chat_id: int,
    message_id: int,
    user_id: int,
    username: Optional[str],
    first_name: Optional[str],
    text: str
) -> bool:
    text = (text or "").strip()

    if not text:
        return False
    if len(text) < 4:
        return False
    if text.startswith("/"):
        return False

    text_hash = make_text_hash(text)

    conn = db_connect()
    cur = conn.cursor()

    cur.execute("SELECT id FROM group_messages WHERE text_hash = ?", (text_hash,))
    row = cur.fetchone()
    if row:
        conn.close()
        return False

    cur.execute("""
        INSERT INTO group_messages (
            chat_id, message_id, user_id, username, first_name, text, text_hash, used_for_loot, created_at
        )
        VALUES (?, ?, ?, ?, ?, ?, ?, 0, ?)
    """, (
        chat_id, message_id, user_id, username, first_name, text, text_hash, int(time.time())
    ))

    conn.commit()
    conn.close()
    return True


def pick_random_group_message_for_loot() -> Optional[Dict]:
    conn = db_connect()
    cur = conn.cursor()

    cur.execute("""
        SELECT id, chat_id, message_id, user_id, username, first_name, text
        FROM group_messages
        WHERE used_for_loot = 0
        ORDER BY RANDOM()
        LIMIT 1
    """)
    row = cur.fetchone()
    conn.close()

    if row is None:
        return None

    return {
        "id": row[0],
        "chat_id": row[1],
        "message_id": row[2],
        "user_id": row[3],
        "username": row[4],
        "first_name": row[5],
        "text": row[6],
    }


def mark_group_message_used(group_message_id: int) -> None:
    conn = db_connect()
    cur = conn.cursor()
    cur.execute("UPDATE group_messages SET used_for_loot = 1 WHERE id = ?", (group_message_id,))
    conn.commit()
    conn.close()

# =========================
# PILLOW VISUALS
# =========================

def get_font(size: int):
    if not PILLOW_AVAILABLE:
        return None

    try:
        return ImageFont.truetype("arial.ttf", size=size)
    except Exception:
        pass

    try:
        return ImageFont.truetype("DejaVuSans.ttf", size=size)
    except Exception:
        pass

    try:
        return ImageFont.load_default()
    except Exception:
        return None


def create_pattern_background(width: int = 1179, height: int = 660):
    img = Image.new("RGB", (width, height), (7, 7, 12))
    draw = ImageDraw.Draw(img)

    for y in range(height):
        c = int(7 + (y / max(height, 1)) * 18)
        draw.line((0, y, width, y), fill=(c, c, c + 8))

    for _ in range(140):
        x = random.randint(0, width)
        y = random.randint(0, height)
        r = random.randint(2, 8)
        color = random.choice([
            (70, 60, 130),
            (80, 70, 150),
            (50, 50, 100),
            (90, 70, 160),
        ])
        draw.ellipse((x - r, y - r, x + r, y + r), outline=color, width=1)

    return img


def draw_rounded_rect(draw, xy, radius, fill):
    draw.rounded_rectangle(xy, radius=radius, fill=fill)


def fit_text(draw, text: str, font, max_width: int) -> List[str]:
    words = text.split()
    if not words:
        return [""]

    lines = []
    current = words[0]

    for word in words[1:]:
        candidate = current + " " + word
        bbox = draw.textbbox((0, 0), candidate, font=font)
        width = bbox[2] - bbox[0]
        if width <= max_width:
            current = candidate
        else:
            lines.append(current)
            current = word

    lines.append(current)
    return lines


def make_circle_avatar(image_path: Optional[str], size: int = 120):
    if not PILLOW_AVAILABLE:
        return None

    try:
        if image_path and os.path.exists(image_path):
            avatar = Image.open(image_path).convert("RGB")
        else:
            avatar = Image.new("RGB", (size, size), (60, 60, 70))
            draw = ImageDraw.Draw(avatar)
            draw.ellipse((0, 0, size - 1, size - 1), fill=(90, 90, 110))
    except Exception:
        avatar = Image.new("RGB", (size, size), (60, 60, 70))

    avatar = ImageOps.fit(avatar, (size, size), method=Image.LANCZOS)

    mask = Image.new("L", (size, size), 0)
    mask_draw = ImageDraw.Draw(mask)
    mask_draw.ellipse((0, 0, size, size), fill=255)

    result = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    result.paste(avatar, (0, 0), mask)
    return result


def render_quote_image(
    message_text: str,
    author_name: str,
    rarity: str,
    user_photo_path: Optional[str] = None
) -> Optional[str]:
    if not PILLOW_AVAILABLE:
        return None

    try:
        base = create_pattern_background(1179, 660).convert("RGBA")
        overlay = Image.new("RGBA", base.size, (0, 0, 0, 0))
        draw = ImageDraw.Draw(overlay)

        big_font = get_font(62)
        medium_font = get_font(30)
        small_font = get_font(20)
        icon_font = get_font(34)

        # Верхнее сообщение справа
        bubble_x1, bubble_y1, bubble_x2, bubble_y2 = 775, 20, 1148, 110
        draw_rounded_rect(draw, (bubble_x1, bubble_y1, bubble_x2, bubble_y2), 40, (170, 95, 255, 255))
        draw.text((805, 38), message_text[:18], font=medium_font, fill=(255, 255, 255, 255))
        draw.text((988, 52), "00:47", font=small_font, fill=(230, 210, 245, 220))
        draw.text((1082, 45), "✓✓", font=medium_font, fill=(245, 240, 255, 240))

        # Маленькая карточка справа
        small_x1, small_y1, small_x2, small_y2 = 950, 150, 1130, 315
        draw_rounded_rect(draw, (small_x1, small_y1, small_x2, small_y2), 22, (36, 30, 50, 245))
        draw.text((975, 173), "•••\n •/•", font=small_font, fill=(255, 180, 110, 255), spacing=2)
        draw.text((980, 235), message_text[:10], font=medium_font, fill=(255, 255, 255, 255))

        # Фото слева
        avatar = make_circle_avatar(user_photo_path, 120)
        if avatar:
            overlay.paste(avatar, (48, 186), avatar)

        # Большая карточка
        card_x1, card_y1, card_x2, card_y2 = 210, 135, 640, 465
        draw_rounded_rect(draw, (card_x1, card_y1, card_x2, card_y2), 50, (25, 20, 48, 245))

        draw.text((262, 188), "•••\n •/•", font=icon_font, fill=(255, 182, 108, 255), spacing=2)

        max_width = 320
        lines = fit_text(draw, message_text, big_font, max_width)

        text_y = 290
        for line in lines[:3]:
            draw.text((255, text_y), line, font=big_font, fill=(250, 250, 250, 255))
            text_y += 72

        author_line = f"— {author_name}"
        draw.text((255, 410), author_line[:24], font=small_font, fill=(200, 200, 220, 220))
        draw.text((255, 438), RARITY_LABELS.get(rarity, rarity), font=small_font, fill=(255, 180, 110, 240))

        final = Image.alpha_composite(base, overlay).convert("RGB")
        out_path = os.path.join(MEDIA_DIR, f"quote_{int(time.time())}_{random.randint(1000, 9999)}.jpg")
        final.save(out_path, "JPEG", quality=95)
        return out_path

    except Exception as e:
        print("Ошибка рендера картинки:", e)
        return None


def send_quote_result(
    chat_id: int,
    quote_text: str,
    author_name: str,
    rarity: str,
    author_user_id: Optional[int] = None,
    reply_markup: Optional[dict] = None
) -> None:
    caption = (
        f"<b>🎲 Рандомная цитата</b>\n"
        f"<b>Редкость:</b> {RARITY_LABELS.get(rarity, rarity)}\n"
        f"<b>Автор:</b> {html.escape(author_name)}"
    )

    image_path = None
    if PILLOW_AVAILABLE:
        photo_path = None
        if author_user_id:
            photo_path = get_user_profile_photo_path(author_user_id)

        image_path = render_quote_image(
            message_text=quote_text,
            author_name=author_name,
            rarity=rarity,
            user_photo_path=photo_path
        )

    if image_path and os.path.exists(image_path):
        try:
            send_photo(chat_id, image_path, caption=caption, reply_markup=reply_markup)
            return
        except Exception as e:
            print("Ошибка отправки фото:", e)

    fallback = (
        f"<b>🎲 Рандомная цитата</b>\n\n"
        f"<blockquote>{html.escape(quote_text)}</blockquote>\n\n"
        f"<b>Редкость:</b> {RARITY_LABELS.get(rarity, rarity)}\n"
        f"<b>Автор:</b> {html.escape(author_name)}"
    )
    send_message(chat_id, fallback, reply_markup=reply_markup)

# =========================
# TEXTS
# =========================

def build_profile_text(player: Dict) -> str:
    name = html.escape(player["first_name"] or "Игрок")
    username = f"@{html.escape(player['username'])}" if player["username"] else "нет"

    return (
        f"<b>👤 Кабинет</b>\n\n"
        f"<b>Имя:</b> {name}\n"
        f"<b>Username:</b> {username}\n"
        f"<b>ID:</b> <code>{player['user_id']}</code>\n\n"
        f"<b>🎲 Открытий:</b> {player['opens_count']}\n\n"
        f"{RARITY_LABELS['common']}: {player['common_count']}\n"
        f"{RARITY_LABELS['rare']}: {player['rare_count']}\n"
        f"{RARITY_LABELS['epic']}: {player['epic_count']}\n"
        f"{RARITY_LABELS['legendary']}: {player['legendary_count']}"
    )


def build_admin_panel_text() -> str:
    auto_status = "🟢 включено" if is_auto_save_enabled() else "🔴 выключено"
    return (
        f"<b>🛠 Админ-панель</b>\n\n"
        f"<b>Автосохранение:</b> {auto_status}\n\n"
        f"➕ <b>Добавить цитату</b>\n"
        f"⚙️ <b>Автосохранение: вкл/выкл</b>\n"
        f"🚫 <b>Забанить</b>\n"
        f"✅ <b>Разбанить</b>\n"
        f"📊 <b>Статистика</b>"
    )


def build_auto_added_text(group_msg: Dict, rarity: str, added: bool) -> str:
    author = safe_display_name(group_msg.get("username"), group_msg.get("first_name"))
    username = f"@{group_msg['username']}" if group_msg.get("username") else "без username"
    header = "🆕 Автодобавлена новая цитата" if added else "♻️ Повтор не добавлен"

    return (
        f"<b>{header}</b>\n\n"
        f"<b>Автор:</b> {html.escape(author)} ({html.escape(username)})\n"
        f"<b>Редкость:</b> {RARITY_LABELS[rarity]}\n\n"
        f"<blockquote>{html.escape(group_msg['text'])}</blockquote>"
    )


def build_stats_text() -> str:
    conn = db_connect()
    cur = conn.cursor()

    cur.execute("SELECT COUNT(*) FROM players")
    players_count = cur.fetchone()[0]

    cur.execute("SELECT COUNT(*) FROM loot_messages")
    loot_count = cur.fetchone()[0]

    cur.execute("SELECT COUNT(*) FROM group_messages")
    group_count = cur.fetchone()[0]

    cur.execute("SELECT COUNT(*) FROM drops")
    drops_count = cur.fetchone()[0]

    cur.execute("SELECT COUNT(*) FROM players WHERE banned = 1")
    banned_count = cur.fetchone()[0]

    conn.close()

    return (
        "<b>📊 Статистика</b>\n\n"
        f"<b>Игроков:</b> {players_count}\n"
        f"<b>Цитат в пуле:</b> {loot_count}\n"
        f"<b>Сообщений группы:</b> {group_count}\n"
        f"<b>Открытий:</b> {drops_count}\n"
        f"<b>Забанено:</b> {banned_count}\n"
        f"<b>Автосохранение:</b> {'включено' if is_auto_save_enabled() else 'выключено'}"
    )

# =========================
# ADMIN STATE
# =========================

def handle_admin_state(user_id: int, text: str, chat_id: int) -> bool:
    state = USER_STATE.get(user_id)

    if state == "await_add_quote":
        parts = text.split("|", 1)
        if len(parts) != 2:
            send_message(
                chat_id,
                "<b>Неверный формат.</b>\n\nОтправь так:\n<code>редкость | текст</code>\n\nПример:\n<code>epic | Очень красивая цитата</code>",
                reply_markup=admin_keyboard()
            )
            return True

        rarity = parts[0].strip().lower()
        msg_text = parts[1].strip()

        if rarity not in RARITY_CHANCES:
            send_message(
                chat_id,
                "Редкость: <code>common</code>, <code>rare</code>, <code>epic</code>, <code>legendary</code>",
                reply_markup=admin_keyboard()
            )
            return True

        added, _ = add_loot_message(
            msg_text,
            rarity,
            source_type="manual",
            source_user_id=user_id,
            source_author_name="Админ"
        )
        USER_STATE.pop(user_id, None)

        if added:
            send_message(
                chat_id,
                f"<b>✅ Цитата добавлена</b>\n\n<b>Редкость:</b> {RARITY_LABELS[rarity]}\n<blockquote>{html.escape(msg_text)}</blockquote>",
                reply_markup=admin_keyboard()
            )
        else:
            send_message(chat_id, "<b>⚠️ Такая цитата уже есть в базе.</b>", reply_markup=admin_keyboard())
        return True

    if state == "await_ban_user":
        try:
            target_id = int(text.strip())
            set_ban(target_id, 1)
            USER_STATE.pop(user_id, None)
            send_message(chat_id, f"🚫 Пользователь <code>{target_id}</code> забанен.", reply_markup=admin_keyboard())
        except ValueError:
            send_message(chat_id, "Отправь числовой ID пользователя.", reply_markup=admin_keyboard())
        return True

    if state == "await_unban_user":
        try:
            target_id = int(text.strip())
            set_ban(target_id, 0)
            USER_STATE.pop(user_id, None)
            send_message(chat_id, f"✅ Пользователь <code>{target_id}</code> разбанен.", reply_markup=admin_keyboard())
        except ValueError:
            send_message(chat_id, "Отправь числовой ID пользователя.", reply_markup=admin_keyboard())
        return True

    return False

# =========================
# AUTO ADD
# =========================

def auto_add_message_if_needed() -> None:
    if not is_auto_save_enabled():
        return

    now = int(time.time())
    last_ts = int(get_setting("last_auto_add_ts", "0"))

    if now - last_ts < AUTO_ADD_INTERVAL:
        return

    group_msg = pick_random_group_message_for_loot()
    set_setting("last_auto_add_ts", str(now))

    if group_msg is None:
        return

    rarity = roll_rarity()
    author_name = safe_display_name(group_msg.get("username"), group_msg.get("first_name"))

    added, _ = add_loot_message(
        text=group_msg["text"],
        rarity=rarity,
        source_type="auto_group",
        source_user_id=group_msg["user_id"],
        source_author_name=author_name
    )

    mark_group_message_used(group_msg["id"])

    try:
        send_message(
            ADMIN_ID,
            build_auto_added_text(group_msg, rarity, added),
            reply_markup=private_keyboard(is_admin=True)
        )
    except Exception as e:
        print("Не удалось отправить админу ЛС:", e)

# =========================
# HANDLERS
# =========================

def handle_private_message(message: dict) -> None:
    chat_id = message["chat"]["id"]
    from_user = message["from"]
    user_id = from_user["id"]
    username = from_user.get("username")
    first_name = from_user.get("first_name")
    text = (message.get("text") or "").strip()

    player = get_or_create_player(user_id, username, first_name)

    if is_banned(user_id):
        send_message(chat_id, "⛔ Ты заблокирован у бота.")
        return

    if is_admin(user_id) and handle_admin_state(user_id, text, chat_id):
        return

    lower_text = text.lower()

    if lower_text == "/start":
        welcome = (
            "<b>Добро пожаловать в бот цитат</b>\n\n"
            "Нажми <b>🎲 Рандомная цитата</b>, чтобы выбить цитату.\n"
            "В <b>Кабинете</b> хранится твоя статистика."
        )
        send_message(chat_id, welcome, reply_markup=private_keyboard(is_admin=is_admin(user_id)))
        return

    if lower_text in ("👤 кабинет", "кабинет"):
        send_message(chat_id, build_profile_text(player), reply_markup=private_keyboard(is_admin=is_admin(user_id)))
        return

    if lower_text in ("🎲 рандомная цитата", "рандомная цитата", "сооб"):
        loot = get_random_loot()
        if loot is None:
            send_message(chat_id, "Пока в базе нет цитат для выбивания.", reply_markup=private_keyboard(is_admin=is_admin(user_id)))
            return

        save_drop(user_id, loot["id"], loot["rarity"])

        author_name = loot["source_author_name"] or "Аноним"
        author_user_id = loot["source_user_id"]

        send_quote_result(
            chat_id=chat_id,
            quote_text=loot["text"],
            author_name=author_name,
            rarity=loot["rarity"],
            author_user_id=author_user_id,
            reply_markup=private_keyboard(is_admin=is_admin(user_id))
        )
        return

    if is_admin(user_id):
        if lower_text == "🛠 админ-панель":
            send_message(chat_id, build_admin_panel_text(), reply_markup=admin_keyboard())
            return

        if lower_text == "➕ добавить цитату":
            USER_STATE[user_id] = "await_add_quote"
            send_message(
                chat_id,
                "<b>Отправь цитату в формате:</b>\n<code>редкость | текст</code>\n\nПример:\n<code>rare | Привет, мир</code>",
                reply_markup=admin_keyboard()
            )
            return

        if lower_text == "⚙️ автосохранение: вкл/выкл":
            enabled = toggle_auto_save()
            send_message(
                chat_id,
                f"<b>Автосохранение сообщений:</b> {'🟢 включено' if enabled else '🔴 выключено'}",
                reply_markup=admin_keyboard()
            )
            return

        if lower_text == "🚫 забанить":
            USER_STATE[user_id] = "await_ban_user"
            send_message(chat_id, "Отправь ID пользователя для бана.", reply_markup=admin_keyboard())
            return

        if lower_text == "✅ разбанить":
            USER_STATE[user_id] = "await_unban_user"
            send_message(chat_id, "Отправь ID пользователя для разбана.", reply_markup=admin_keyboard())
            return

        if lower_text == "📊 статистика":
            send_message(chat_id, build_stats_text(), reply_markup=admin_keyboard())
            return

        if lower_text == "🔙 назад":
            USER_STATE.pop(user_id, None)
            send_message(chat_id, "Возврат в главное меню.", reply_markup=private_keyboard(is_admin=True))
            return

    send_message(
        chat_id,
        "Доступные действия:\n• <b>🎲 Рандомная цитата</b>\n• <b>👤 Кабинет</b>",
        reply_markup=private_keyboard(is_admin=is_admin(user_id))
    )


def handle_group_message(message: dict) -> None:
    from_user = message.get("from", {})
    text = message.get("text") or ""

    user_id = from_user.get("id")
    username = from_user.get("username")
    first_name = from_user.get("first_name")

    if not user_id:
        return

    get_or_create_player(user_id, username, first_name)

    if is_banned(user_id):
        return

    chat_id = message["chat"]["id"]
    message_id = message["message_id"]

    if is_auto_save_enabled():
        save_group_message(chat_id, message_id, user_id, username, first_name, text)

    lower_text = text.strip().lower()

    if lower_text in ("🎲 рандомная цитата", "рандомная цитата", "сооб"):
        loot = get_random_loot()
        if loot is None:
            send_message(chat_id, "Пока нет цитат для выбивания.")
            return

        save_drop(user_id, loot["id"], loot["rarity"])

        author_name = loot["source_author_name"] or "Аноним"
        author_user_id = loot["source_user_id"]

        send_quote_result(
            chat_id=chat_id,
            quote_text=loot["text"],
            author_name=author_name,
            rarity=loot["rarity"],
            author_user_id=author_user_id
        )


def handle_message(message: dict) -> None:
    chat_type = message.get("chat", {}).get("type")

    if chat_type == "private":
        handle_private_message(message)
    elif chat_type in ("group", "supergroup"):
        handle_group_message(message)

# =========================
# MAIN
# =========================

def main() -> None:
    init_db()
    print("Бот запущен")
    offset = None

    while True:
        try:
            auto_add_message_if_needed()

            updates = get_updates(offset=offset, timeout=30)

            for update in updates:
                offset = update["update_id"] + 1

                if "message" in update:
                    handle_message(update["message"])

        except Exception as e:
            print("Ошибка:", e)
            time.sleep(3)


if __name__ == "__main__":
    main()