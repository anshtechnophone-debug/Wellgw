import asyncio
import io
import logging
import os
import sqlite3
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

from aiogram import Bot, Dispatcher, F
from aiogram.enums import ChatType
from aiogram.filters import CommandStart
from aiogram.types import Message, CallbackQuery, InlineKeyboardMarkup, InlineKeyboardButton, BufferedInputFile
from dotenv import load_dotenv
from PIL import Image, ImageDraw, ImageFont

load_dotenv()
BOT_TOKEN = os.getenv("BOT_TOKEN", "").strip()
OWNER_ID = int(os.getenv("OWNER_ID", "0"))
MAIN_GROUP_ID = int(os.getenv("MAIN_GROUP_ID", "-1003801913218"))
REQUIRED_CHANNEL = os.getenv("REQUIRED_CHANNEL", "@xyronschannel").strip()
XYRON_BOT_URL = "https://t.me/xyronrobot"
DB_PATH = os.getenv("DB_PATH", "data/giveaways.sqlite3")
logging.basicConfig(level=os.getenv("LOG_LEVEL", "INFO").upper(), format="%(asctime)s %(levelname)s %(name)s: %(message)s")
log = logging.getLogger("wellgw")
Path(DB_PATH).parent.mkdir(parents=True, exist_ok=True)

if not BOT_TOKEN:
    raise RuntimeError("BOT_TOKEN is missing. Configure .env.")
if OWNER_ID <= 0:
    raise RuntimeError("OWNER_ID is missing or invalid. Set your numeric Telegram user ID in .env.")

db = sqlite3.connect(DB_PATH)
db.row_factory = sqlite3.Row
db.execute("PRAGMA journal_mode=WAL")
db.executescript("""
CREATE TABLE IF NOT EXISTS giveaways (
 id INTEGER PRIMARY KEY AUTOINCREMENT, host_chat_id INTEGER NOT NULL,
 host_chat_title TEXT NOT NULL, started_at INTEGER NOT NULL,
 ended_at INTEGER, status TEXT NOT NULL DEFAULT 'active'
);
CREATE UNIQUE INDEX IF NOT EXISTS one_active_giveaway_per_chat
ON giveaways(host_chat_id) WHERE status='active';
CREATE TABLE IF NOT EXISTS scores (
 giveaway_id INTEGER NOT NULL, user_id INTEGER NOT NULL, username TEXT,
 first_name TEXT NOT NULL, points REAL NOT NULL DEFAULT 0,
 messages INTEGER NOT NULL DEFAULT 0, replies INTEGER NOT NULL DEFAULT 0,
 PRIMARY KEY(giveaway_id,user_id)
);
CREATE TABLE IF NOT EXISTS counted_messages (
 giveaway_id INTEGER NOT NULL, chat_id INTEGER NOT NULL, message_id INTEGER NOT NULL,
 PRIMARY KEY(giveaway_id,chat_id,message_id)
);
""")
columns = {row["name"] for row in db.execute("PRAGMA table_info(giveaways)").fetchall()}
if "end_at" not in columns:
    db.execute("ALTER TABLE giveaways ADD COLUMN end_at INTEGER")
db.execute("UPDATE giveaways SET end_at=started_at+604800 WHERE status='active' AND end_at IS NULL")
db.commit()
bot = Bot(BOT_TOKEN)
dp = Dispatcher()
BOT_USERNAME = ""

# Premium custom emoji IDs supplied for the XYRON giveaway bot.
# The giveaway-title emoji remains standard until its custom ID is provided.
PREMIUM_EMOJI = {
    "game": "🎮",
    "points": '<tg-emoji emoji-id="5456140674028019486">⚡</tg-emoji>',
    "people": '<tg-emoji emoji-id="5350323906899112768">👥</tg-emoji>',
    "rewards": '<tg-emoji emoji-id="5240137070676036395">👑</tg-emoji>',
    "timer": '<tg-emoji emoji-id="6296123912191219153">⏳</tg-emoji>',
    "participation": '<tg-emoji emoji-id="5258362837411045098">🚀</tg-emoji>',
    "winner": '<tg-emoji emoji-id="5413566144986503832">🏆</tg-emoji>',
    "premium": '<tg-emoji emoji-id="5796417932024092645">💎</tg-emoji>',
    "top": '<tg-emoji emoji-id="5287686383027114707">🔝</tg-emoji>',
    "first": '<tg-emoji emoji-id="5292129165917592808">🥇</tg-emoji>',
    "second": '<tg-emoji emoji-id="5292016959896985319">🥈</tg-emoji>',
    "third": '<tg-emoji emoji-id="5289763107088930784">🥉</tg-emoji>',
    "star": '<tg-emoji emoji-id="5789570564448326827">⭐</tg-emoji>',
}

def active_giveaway(chat_id):
    return db.execute("SELECT * FROM giveaways WHERE host_chat_id=? AND status='active' ORDER BY id DESC LIMIT 1", (chat_id,)).fetchone()

def get_score(gid, uid):
    return db.execute("SELECT * FROM scores WHERE giveaway_id=? AND user_id=?", (gid, uid)).fetchone()

DEFAULT_DURATION = 604800
IST = timezone(timedelta(hours=5, minutes=30))

def parse_duration(value):
    try:
        amount, unit = int(value[:-1]), value[-1].lower()
    except (ValueError, TypeError, IndexError):
        return None
    factor = {"m": 60, "h": 3600, "d": 86400}.get(unit)
    seconds = amount * factor if factor and amount > 0 else None
    return seconds if seconds and seconds <= 7776000 else None

def format_ist(timestamp):
    return datetime.fromtimestamp(timestamp, IST).strftime("%d %b %Y, %I:%M %p IST")

def fmt_points(v):
    return f"{v:.1f}".rstrip("0").rstrip(".")

def clean_name(v):
    return (v or "Member").replace("<", "").replace(">", "")[:32]

def is_owner(uid):
    return uid == OWNER_ID

def join_keyboard(gid):
    return InlineKeyboardMarkup(inline_keyboard=[[
        InlineKeyboardButton(text="✦ 💎 JOIN GIVEAWAY 💎 ✦", url=f"https://t.me/{BOT_USERNAME}?start=join_{gid}", style="success")
    ]])

def verify_keyboard(gid):
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="📢 Join XYRON Channel", url=f"https://t.me/{REQUIRED_CHANNEL.lstrip('@')}", style="primary")],
        [InlineKeyboardButton(text="💬 Join Main Community", url="https://t.me/Random_Group_Chatv", style="primary")],
        [InlineKeyboardButton(text="🤖 Start XYRON Bot", url=XYRON_BOT_URL, style="primary")],
        [InlineKeyboardButton(text="✅ VERIFY & JOIN", callback_data=f"verify:{gid}", style="success")]
    ])

def font(size, bold=False):
    candidates = [
        "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf" if bold else "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
        "/usr/share/fonts/truetype/liberation2/LiberationSans-Bold.ttf" if bold else "/usr/share/fonts/truetype/liberation2/LiberationSans-Regular.ttf"
    ]
    for p in candidates:
        if Path(p).exists():
            return ImageFont.truetype(p, size)
    return ImageFont.load_default()

async def get_profile_photo(user_id):
    try:
        photos = await bot.get_user_profile_photos(user_id, limit=1)
        if not photos.photos:
            return None
        photo = photos.photos[0][-1]
        data = io.BytesIO()
        await bot.download(photo.file_id, destination=data)
        data.seek(0)
        return Image.open(data).convert("RGB")
    except Exception:
        log.debug("Could not fetch profile photo for %s", user_id, exc_info=True)
        return None

async def attach_profile_photos(records, rows):
    enriched = []
    for record, row in zip(records, rows):
        avatar = await get_profile_photo(record["user_id"])
        enriched.append((*row, avatar))
    return enriched

def paste_avatar(canvas, avatar, box):
    x1, y1, x2, y2 = box
    size = x2 - x1
    if avatar is None:
        return
    avatar = avatar.copy()
    side = min(avatar.size)
    left = (avatar.width - side) // 2
    top = (avatar.height - side) // 2
    avatar = avatar.crop((left, top, left + side, top + side)).resize((size, size), Image.Resampling.LANCZOS)
    mask = Image.new("L", (size, size), 0)
    ImageDraw.Draw(mask).ellipse((0, 0, size - 1, size - 1), fill=255)
    canvas.paste(avatar, (x1, y1), mask)

def render_leaderboard(title, subtitle, rows, footer):
    width, height = 1080, max(720, 430 + len(rows) * 86)
    im = Image.new("RGB", (width, height), "#11162e")
    d = ImageDraw.Draw(im)
    for y in range(height):
        t = y / max(1, height - 1)
        a, b = (15, 20, 48), (58, 25, 88)
        c = tuple(int(a[i] * (1-t) + b[i] * t) for i in range(3))
        d.line((0, y, width, y), fill=c)
    d.rounded_rectangle((32, 28, width-32, height-28), radius=34, fill="#171e3a", outline="#7962df", width=3)
    d.text((72, 62), title, font=font(48, True), fill="#ffffff")
    d.text((76, 130), subtitle[:78], font=font(24), fill="#b9c5ef")
    d.line((72, 188, width-72, 188), fill="#46517d", width=2)
    d.text((76, 204), "PRIZES", font=font(20, True), fill="#ffd36e")
    d.text((76, 238), "1st: Premium  |  2nd: 100 Telegram Stars  |  3rd: 70 Telegram Stars", font=font(21, True), fill="#ffffff")
    d.line((72, 282, width-72, 282), fill="#46517d", width=2)
    y = 306
    for i, row in enumerate(rows):
        rank, name, points = row[:3]
        avatar = row[3] if len(row) > 3 else None
        d.rounded_rectangle((66, y, width-66, y+68), radius=18, fill="#252e51" if i % 2 == 0 else "#202744")
        d.text((90, y+17), rank, font=font(27, True), fill="#ffd36e" if i < 3 else "#b6c0e4")
        if avatar is not None:
            paste_avatar(im, avatar, (150, y+5, 208, y+63))
        d.text((225, y+18), name[:24], font=font(25, True), fill="#ffffff")
        d.text((width-260, y+18), points, font=font(25, True), fill="#7cf0d2")
        y += 82
    d.text((76, height-82), footer[:90], font=font(20), fill="#aab5d9")
    out = io.BytesIO()
    im.save(out, format="PNG", optimize=True)
    return out.getvalue()

def render_score_card(name, points, messages, replies, rank, giveaway_title, username="", avatar=None):
    width, height = 1200, 520
    im = Image.new("RGB", (width, height), "#1b1448")
    d = ImageDraw.Draw(im)

    # Deep indigo gradient with a soft lavender glow.
    for y in range(height):
        t = y / max(1, height - 1)
        a, b = (27, 20, 72), (40, 28, 107)
        c = tuple(int(a[i] * (1 - t) + b[i] * t) for i in range(3))
        d.line((0, y, width, y), fill=c)
    d.ellipse((820, -220, 1390, 350), fill="#302477")
    d.rounded_rectangle((24, 22, width-24, height-22), radius=34, fill="#211956", outline="#7868d9", width=2)

    # Header: profile identity and current giveaway points.
    d.rounded_rectangle((58, 48, 146, 136), radius=28, fill="#493b91", outline="#9c8cff", width=2)
    if avatar is not None:
        paste_avatar(im, avatar, (58, 48, 146, 136))
    initials = "".join(part[0] for part in clean_name(name).split()[:2]).upper() or "?"
    box = d.textbbox((0, 0), initials, font=font(34, True))
    if avatar is None:
        d.text((102 - (box[2]-box[0])/2, 92 - (box[3]-box[1])/2 - box[1]), initials, font=font(34, True), fill="#ffffff")
    d.text((174, 50), clean_name(name), font=font(38, True), fill="#ffffff")
    handle = "@" + username.lstrip("@") if username else "Telegram member"
    d.text((176, 101), handle[:38], font=font(21), fill="#bdb5f0")
    d.text((width-350, 52), "TOTAL POINTS", font=font(17, True), fill="#bdb5f0")
    d.text((width-350, 79), fmt_points(points), font=font(48, True), fill="#8ef0d4")
    d.text((60, 160), giveaway_title[:78], font=font(19), fill="#a9a0df")
    d.line((58, 197, width-58, 197), fill="#51458f", width=2)

    # Compact performance strip in place of unsupported level progress.
    d.text((60, 218), "GIVEAWAY ACTIVITY", font=font(17, True), fill="#c6bef4")
    d.text((width-340, 218), f"CURRENT RANK  #{rank}", font=font(20, True), fill="#ffd77b")

    cards = [
        (58, 265, 405, 425, "CHAT RANK", f"#{rank}", "in this giveaway"),
        (426, 265, 773, 425, "MESSAGES", f"{messages:,}", "counted messages"),
        (794, 265, 1141, 425, "REPLIES", f"{replies:,}", "reply messages"),
    ]
    for x1, y1, x2, y2, label, value, caption in cards:
        d.rounded_rectangle((x1, y1, x2, y2), radius=24, fill="#30266d", outline="#55499e", width=1)
        d.text((x1+24, y1+20), label, font=font(16, True), fill="#bdb5f0")
        d.text((x1+24, y1+53), value, font=font(38, True), fill="#ffffff")
        d.text((x1+24, y1+116), caption, font=font(16), fill="#aaa1df")

    d.text((60, 454), "HOST GROUP: +0.5 / +1.4   •   MAIN COMMUNITY: ALL MESSAGES ×1.2", font=font(17, True), fill="#bdb5e8")
    out = io.BytesIO()
    im.save(out, format="PNG", optimize=True)
    return out.getvalue()

def user_rank(gid, uid):
    row = db.execute(
        "SELECT COUNT(*) + 1 AS rank FROM scores WHERE giveaway_id=? AND points > "
        "(SELECT points FROM scores WHERE giveaway_id=? AND user_id=?)",
        (gid, gid, uid)
    ).fetchone()
    return row["rank"] if row else 0

def top_rows(gid, limit=10):
    records = db.execute(
        "SELECT * FROM scores WHERE giveaway_id=? ORDER BY points DESC,messages DESC,user_id ASC LIMIT ?",
        (gid, limit)
    ).fetchall()
    rows = []
    for i, r in enumerate(records, 1):
        label = "@" + r["username"] if r["username"] else r["first_name"]
        rows.append((f"#{i}", clean_name(label), f"{fmt_points(r['points'])} pts"))
    return records, rows

def render_countdown(giveaway):
    width, height = 1000, 460
    im = Image.new("RGB", (width, height), "#11162e")
    d = ImageDraw.Draw(im)
    d.rounded_rectangle((24, 24, width-24, height-24), radius=30, fill="#171e3a", outline="#7962df", width=3)
    left = max(0, giveaway["end_at"] - int(time.time()))
    days, rem = divmod(left, 86400)
    hours, rem = divmod(rem, 3600)
    minutes, seconds = divmod(rem, 60)
    d.text((65, 65), "GIVEAWAY COUNTDOWN", font=font(42, True), fill="#ffffff")
    d.text((65, 135), f"#{giveaway['id']} • {giveaway['host_chat_title']}"[:55], font=font(24), fill="#b9c5ef")
    d.text((65, 210), f"{days}d {hours}h {minutes}m {seconds}s", font=font(58, True), fill="#7cf0d2")
    d.text((65, 305), "ENDS: " + format_ist(giveaway["end_at"]), font=font(28, True), fill="#ffffff")
    d.text((65, 375), "1st: Premium | 2nd: 100 Telegram Stars | 3rd: 70 Telegram Stars", font=font(19, True), fill="#b9c5ef")
    out = io.BytesIO()
    im.save(out, format="PNG", optimize=True)
    return out.getvalue()

async def finish_giveaway(giveaway):
    _, rows = top_rows(giveaway["id"], 10)
    if not rows:
        rows = [("—", "No participants", "0 pts")]
    image_data = render_leaderboard("GIVEAWAY FINAL RESULTS", f"{giveaway['host_chat_title']} • Giveaway #{giveaway['id']}", rows, "Final leaderboard")
    caption = (
        f"{PREMIUM_EMOJI['top']} <b>GIVEAWAY ENDED</b>\n\n"
        f"{PREMIUM_EMOJI['first']} <b>1st:</b> {PREMIUM_EMOJI['premium']} Premium\n"
        f"{PREMIUM_EMOJI['second']} <b>2nd:</b> 100 Telegram Stars {PREMIUM_EMOJI['star']}\n"
        f"{PREMIUM_EMOJI['third']} <b>3rd:</b> 70 Telegram Stars {PREMIUM_EMOJI['star']}"
    )
    for chat_id in (giveaway["host_chat_id"], OWNER_ID):
        try:
            await bot.send_photo(chat_id, BufferedInputFile(image_data, filename=f"giveaway-{giveaway['id']}-final.png"), caption=caption, parse_mode="HTML")
        except Exception:
            log.exception("Final leaderboard delivery failed for %s", chat_id)

async def expiry_worker():
    while True:
        try:
            now = int(time.time())
            due = db.execute("SELECT * FROM giveaways WHERE status='active' AND end_at<=?", (now,)).fetchall()
            for giveaway in due:
                changed = db.execute("UPDATE giveaways SET status='ended',ended_at=? WHERE id=? AND status='active'", (now, giveaway["id"])).rowcount
                db.commit()
                if changed:
                    await finish_giveaway(giveaway)
        except Exception:
            log.exception("Expiry worker error")
        await asyncio.sleep(20)

async def owner_dm(text, markup=None, parse_mode=None):
    try:
        await bot.send_message(OWNER_ID, text, reply_markup=markup, parse_mode=parse_mode)
    except Exception:
        log.exception("Owner DM failed. Owner must start the bot privately first.")

@dp.message(CommandStart())
async def start_handler(message: Message):
    payload = (message.text or "").partition(" ")[2].strip()
    if payload.startswith(("join_", "checkgroup_")):
        try:
            gid = int(payload.split("_", 1)[1])
        except ValueError:
            await message.answer("Invalid giveaway link.")
            return
        giveaway = db.execute("SELECT * FROM giveaways WHERE id=? AND status='active'", (gid,)).fetchone()
        if not giveaway:
            await message.answer("This giveaway has ended or is unavailable.")
            return
        await message.answer(
            '<tg-emoji emoji-id="5208541126583136130">🎉</tg-emoji> <b>GIVEAWAY ENTRY</b>\n\n'
            'Please join the required channel and group to participate in the giveaway.',
            reply_markup=verify_keyboard(gid),
            parse_mode="HTML"
        )
        return
    await message.answer("Welcome to XYRON Giveaways! Tap JOIN GIVEAWAY on a giveaway post to enter.")

@dp.callback_query(F.data.startswith("verify:"))
async def verify_handler(call: CallbackQuery):
    gid = int(call.data.split(":", 1)[1])
    giveaway = db.execute("SELECT * FROM giveaways WHERE id=? AND status='active'", (gid,)).fetchone()
    if not giveaway:
        await call.answer("This giveaway has ended.", show_alert=True)
        return
    uid = call.from_user.id
    try:
        cm = await bot.get_chat_member(REQUIRED_CHANNEL, uid)
        channel_ok = cm.status in ("creator", "administrator", "member") or (cm.status == "restricted" and getattr(cm, "is_member", False))
    except Exception:
        channel_ok = False
    try:
        gm = await bot.get_chat_member(MAIN_GROUP_ID, uid)
        group_ok = gm.status in ("creator", "administrator", "member") or (gm.status == "restricted" and getattr(gm, "is_member", False))
    except Exception:
        group_ok = False
    if not channel_ok or not group_ok:
        missing = []
        if not channel_ok:
            missing.append("XYRON channel")
        if not group_ok:
            missing.append("main community group")
        await call.answer("Please join " + " and ".join(missing) + " first.", show_alert=True)
        return
    db.execute(
        "INSERT INTO scores(giveaway_id,user_id,username,first_name,points) VALUES(?,?,?,?,0) "
        "ON CONFLICT(giveaway_id,user_id) DO UPDATE SET username=excluded.username,first_name=excluded.first_name",
        (gid, uid, call.from_user.username, call.from_user.full_name)
    )
    db.commit()
    await call.answer("You're entered! Start chatting to earn points.", show_alert=True)
    try:
        await bot.send_message(
            giveaway["host_chat_id"],
            f'🎉 <a href="tg://user?id={uid}">{clean_name(call.from_user.full_name)}</a> has joined the giveaway!',
            parse_mode="HTML"
        )
    except Exception:
        log.exception("Join notification failed")
    try:
        await call.message.edit_text("✅ YOU'RE ENTERED!\n\nYour entry is confirmed. Host-group messages earn normal points. All main-community messages earn 1.2× points.")
    except Exception:
        pass

@dp.message(F.chat.type.in_({ChatType.GROUP, ChatType.SUPERGROUP}))
async def group_handler(message: Message):
    user = message.from_user
    if not user or user.is_bot or message.sender_chat:
        return
    if " ".join((message.text or "").strip().lower().split()[:2]) == "giveaway start":
        if not is_owner(user.id):
            return
        old = active_giveaway(message.chat.id)
        if old:
            await owner_dm(f"⚠️ A giveaway is already active in {message.chat.title} (#{old['id']}). End it before starting another.")
            return
        parts = (message.text or "").strip().split()
        duration = parse_duration(parts[2]) if len(parts) == 3 else DEFAULT_DURATION
        if duration is None:
            await message.reply("Use: giveaway start [duration], e.g. giveaway start 7d (maximum 90d).")
            return
        started = int(time.time())
        cur = db.execute(
            "INSERT INTO giveaways(host_chat_id,host_chat_title,started_at,end_at,status) VALUES(?,?,?,?, 'active')",
            (message.chat.id, message.chat.title or "Telegram group", started, started + duration)
        )
        db.commit()
        gid = cur.lastrowid
        announcement = (
            f"{PREMIUM_EMOJI['game']} <b>XYRON EXCLUSIVE GIVEAWAY</b> {PREMIUM_EMOJI['game']}\n\n"
            "A premium community challenge starts now.\n"
            "Stay active, engage with members, earn points, and rise through the leaderboard.\n\n"
            f"{PREMIUM_EMOJI['points']} <b>POINTS SYSTEM</b>\n"
            "▫️ Normal message — <b>+0.5 points</b>\n"
            "▫️ Reply to a member — <b>+1.4 points</b>\n"
            f"{PREMIUM_EMOJI['people']} Main community bonus — <b>1.2× points</b> for everyone\n\n"
            f"{PREMIUM_EMOJI['rewards']} <b>EXCLUSIVE REWARDS</b>\n"
            f"{PREMIUM_EMOJI['first']} <b>1st Place</b> — {PREMIUM_EMOJI['premium']} Premium\n"
            f"{PREMIUM_EMOJI['second']} <b>2nd Place</b> — 100 Telegram Stars {PREMIUM_EMOJI['star']}\n"
            f"{PREMIUM_EMOJI['third']} <b>3rd Place</b> — 70 Telegram Stars {PREMIUM_EMOJI['star']}\n\n"
            f"{PREMIUM_EMOJI['timer']} <b>GIVEAWAY ENDS:</b> {format_ist(started + duration)}\n\n"
            f"{PREMIUM_EMOJI['participation']} Ready to participate? Tap the button below, join the required communities, and complete verification.\n\n"
            f"{PREMIUM_EMOJI['winner']} <b>Stay active. Earn more. Claim your reward.</b>\n"
            f"{PREMIUM_EMOJI['top']} Use <code>/prize</code> in this giveaway group to view the leaderboard."
        )
        await owner_dm(
            f"✅ Giveaway #{gid} has started in {message.chat.title}.\n\n"
            "Forward the announcement below to that group and pin it."
        )
        await owner_dm(announcement, join_keyboard(gid), parse_mode="HTML")
        return

    raw_text = (message.text or "").strip()
    if message.chat.id == MAIN_GROUP_ID:
        # Main community messages always earn 1.2× points. Ignore commands here.
        if raw_text.startswith("/"):
            return
        active_rows = db.execute("SELECT id FROM giveaways WHERE status='active'").fetchall()
        replied = message.reply_to_message is not None
        base_points = 1.4 if replied else 0.5
        for active_row in active_rows:
            gid = active_row["id"]
            if not get_score(gid, user.id):
                continue
            inserted = db.execute(
                "INSERT OR IGNORE INTO counted_messages(giveaway_id,chat_id,message_id) VALUES(?,?,?)",
                (gid, message.chat.id, message.message_id)
            )
            if inserted.rowcount == 0:
                continue
            db.execute(
                "UPDATE scores SET points=points+?,messages=messages+1,replies=replies+? WHERE giveaway_id=? AND user_id=?",
                (base_points * 1.2, 1 if replied else 0, gid, user.id)
            )
        db.commit()
        return

    giveaway = active_giveaway(message.chat.id)
    if not giveaway:
        return
    command = raw_text.split()[0].split("@")[0].lower() if raw_text.startswith("/") else ""
    if command == "/time":
        await message.reply_photo(BufferedInputFile(render_countdown(giveaway), filename=f"time-{giveaway['id']}.png"))
        return
    if command == "/settime":
        if not is_owner(user.id):
            return
        args = raw_text.split()
        duration = parse_duration(args[1]) if len(args) == 2 else None
        if duration is None:
            await message.reply("Usage: /settime 3d (max 90d).")
            return
        end_at = int(time.time()) + duration
        db.execute("UPDATE giveaways SET end_at=? WHERE id=? AND status='active'", (end_at, giveaway["id"]))
        db.commit()
        await message.reply("Deadline updated: " + format_ist(end_at))
        return
    if command in ("/score", "/rank"):
        target = message.reply_to_message.from_user if message.reply_to_message else user
        if not target or target.is_bot:
            return
        score = get_score(giveaway["id"], target.id)
        if not score:
            await message.reply("No verified entry or score found for this member.")
            return
        avatar = await get_profile_photo(target.id)
        card = render_score_card(
            target.full_name, score["points"], score["messages"], score["replies"],
            user_rank(giveaway["id"], target.id), f"{giveaway['host_chat_title']} • Giveaway #{giveaway['id']}", target.username, avatar
        )
        await message.reply_photo(BufferedInputFile(card, filename=f"rank-{target.id}.png"))
        return
    if command == "/prize":
        records, rows = top_rows(giveaway["id"], 10)
        rows = await attach_profile_photos(records, rows)
        if not rows:
            rows = [("—", "No participants yet", "0 pts")]
        card = render_leaderboard(
            "GIVEAWAY LEADERBOARD", f"{giveaway['host_chat_title']} • Giveaway #{giveaway['id']}",
            rows, "Host group: +0.5 / +1.4  |  Main community: all messages ×1.2"
        )
        await message.reply_photo(BufferedInputFile(card, filename=f"giveaway-{giveaway['id']}-leaderboard.png"))
        return
    if command == "/giveaway":
        await message.reply(f"🎉 Giveaway #{giveaway['id']} is ACTIVE in {giveaway['host_chat_title']}.")
        return
    if command == "/endgiveaway":
        if not is_owner(user.id):
            return
        db.execute("UPDATE giveaways SET status='ended',ended_at=? WHERE id=?", (int(time.time()), giveaway["id"]))
        db.commit()
        await finish_giveaway(giveaway)
        await owner_dm(f"Giveaway #{giveaway['id']} has ended in {giveaway['host_chat_title']}.")
        return
    participant = get_score(giveaway["id"], user.id)
    if not participant:
        return
    result = db.execute(
        "INSERT OR IGNORE INTO counted_messages(giveaway_id,chat_id,message_id) VALUES(?,?,?)",
        (giveaway["id"], message.chat.id, message.message_id)
    )
    if result.rowcount == 0:
        return
    replied = message.reply_to_message is not None
    db.execute(
        "UPDATE scores SET points=points+?,messages=messages+1,replies=replies+? WHERE giveaway_id=? AND user_id=?",
        (1.4 if replied else 0.5, 1 if replied else 0, giveaway["id"], user.id)
    )
    db.commit()

@dp.message(F.chat.type == ChatType.PRIVATE, F.text)
async def private_handler(message: Message):
    if not message.from_user or not is_owner(message.from_user.id):
        return
    command = (message.text or "").strip().lower()
    if command in ("/help", "/owner"):
        await message.answer(
            "OWNER COMMANDS\n\n"
            "Send 'giveaway start' in a group where the bot is admin.\n"
            "/prize — image leaderboard with prizes\n"
            "/time — countdown image and end time\n"
            "/settime 3d — change deadline (maximum 90d)\n"
            "/score — your score; reply to a user's message with /score to inspect them\n"
            "/giveaway — active giveaway details\n"
            "/endgiveaway — end the latest active giveaway\n"
            "All main-community messages earn 1.2× points; /prize is ignored in the main community."
        )
        return
    active = db.execute("SELECT * FROM giveaways WHERE status='active' ORDER BY id DESC LIMIT 1").fetchone()
    if command.startswith(("/prize", "/score", "/rank", "/giveaway", "/endgiveaway", "/time", "/settime")) and not active:
        await message.answer("There is no active giveaway.")
        return
    if command.startswith("/giveaway"):
        await message.answer(f"Giveaway #{active['id']}\nGroup: {active['host_chat_title']}\nStarted: {format_ist(active['started_at'])}\nEnds: {format_ist(active['end_at'])}\nStatus: ACTIVE")
    elif command.startswith("/time"):
        await message.answer_photo(BufferedInputFile(render_countdown(active), filename=f"time-{active['id']}.png"))
    elif command.startswith("/settime"):
        args = command.split()
        duration = parse_duration(args[1]) if len(args) == 2 else None
        if duration is None:
            await message.answer("Usage: /settime 3d (e.g. 12h, 3d; maximum 90d).")
            return
        end_at = int(time.time()) + duration
        db.execute("UPDATE giveaways SET end_at=? WHERE id=? AND status='active'", (end_at, active["id"]))
        db.commit()
        await message.answer("Deadline updated: " + format_ist(end_at))
    elif command.startswith("/endgiveaway"):
        db.execute("UPDATE giveaways SET status='ended',ended_at=? WHERE id=?", (int(time.time()), active["id"]))
        db.commit()
        await finish_giveaway(active)
        await message.answer(f"Giveaway #{active['id']} ended. Final leaderboard sent to the group.")
    elif command.startswith(("/score", "/rank")):
        target = message.reply_to_message.from_user if message.reply_to_message else message.from_user
        if not target:
            await message.answer("I couldn't identify that user.")
            return
        score = get_score(active["id"], target.id)
        if not score:
            await message.answer("No verified entry or score found for this user.")
            return
        avatar = await get_profile_photo(target.id)
        card = render_score_card(
            target.full_name, score["points"], score["messages"], score["replies"],
            user_rank(active["id"], target.id), f"{active['host_chat_title']} • Giveaway #{active['id']}", target.username, avatar
        )
        await message.answer_photo(BufferedInputFile(card, filename=f"rank-{target.id}.png"))
    elif command.startswith("/prize"):
        records, rows = top_rows(active["id"], 10)
        rows = await attach_profile_photos(records, rows)
        if not rows:
            rows = [("—", "No participants yet", "0 pts")]
        card = render_leaderboard(
            "GIVEAWAY LEADERBOARD", f"{active['host_chat_title']} • Giveaway #{active['id']}",
            rows, "Host group: +0.5 / +1.4  |  Main community: all messages ×1.2"
        )
        await message.answer_photo(BufferedInputFile(card, filename=f"giveaway-{active['id']}-leaderboard.png"))
    else:
        await message.answer("Unknown command. Send /help.")

async def main():
    global BOT_USERNAME
    me = await bot.get_me()
    BOT_USERNAME = me.username or ""
    if not BOT_USERNAME:
        raise RuntimeError("Bot needs a public username.")
    log.info("Wellgw starting as @%s", BOT_USERNAME)
    expiry_task = asyncio.create_task(expiry_worker())
    try:
        await dp.start_polling(bot, allowed_updates=dp.resolve_used_update_types())
    finally:
        expiry_task.cancel()
        await asyncio.gather(expiry_task, return_exceptions=True)

if __name__ == "__main__":
    asyncio.run(main())
