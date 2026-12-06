import asyncio
import io
import logging
import os
import sqlite3
import time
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
BONUS_GROUP = os.getenv("BONUS_GROUP", "@Random_Group_Chatv").strip()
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
db.commit()
bot = Bot(BOT_TOKEN)
dp = Dispatcher()
BOT_USERNAME = ""
bonus_member_cache = {}

def active_giveaway(chat_id):
    return db.execute("SELECT * FROM giveaways WHERE host_chat_id=? AND status='active' ORDER BY id DESC LIMIT 1", (chat_id,)).fetchone()

def get_score(gid, uid):
    return db.execute("SELECT * FROM scores WHERE giveaway_id=? AND user_id=?", (gid, uid)).fetchone()

def fmt_points(v):
    return f"{v:.1f}".rstrip("0").rstrip(".")

def clean_name(v):
    return (v or "Member").replace("<", "").replace(">", "")[:32]

def is_owner(uid):
    return uid == OWNER_ID

async def is_bonus_group_member(uid):
    now = time.monotonic()
    cached = bonus_member_cache.get(uid)
    if cached and now - cached[0] < 120:
        return cached[1]
    try:
        member = await bot.get_chat_member(BONUS_GROUP, uid)
        is_member = member.status in ("creator", "administrator", "member") or (
            member.status == "restricted" and getattr(member, "is_member", False)
        )
    except Exception as exc:
        log.debug("Bonus group membership check failed for %s: %s", uid, exc)
        is_member = False
    bonus_member_cache[uid] = (now, is_member)
    return is_member

def join_keyboard(gid):
    return InlineKeyboardMarkup(inline_keyboard=[[
        InlineKeyboardButton(text="🎉 JOIN GIVEAWAY", url=f"https://t.me/{BOT_USERNAME}?start=join_{gid}", style="success")
    ]])

def verify_keyboard(gid):
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="📢 Join XYRON Channel", url=f"https://t.me/{REQUIRED_CHANNEL.lstrip('@')}", style="primary")],
        [InlineKeyboardButton(text="💬 Join Main Community", url=f"https://t.me/{BOT_USERNAME}?start=checkgroup_{gid}", style="primary")],
        [InlineKeyboardButton(text="🌟 Join Bonus Group (1.2×)", url="https://t.me/Random_Group_Chatv", style="success")],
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

def render_leaderboard(title, subtitle, rows, footer):
    width, height = 1080, max(560, 270 + len(rows) * 86)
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
    y = 214
    for i, (rank, name, points) in enumerate(rows):
        d.rounded_rectangle((66, y, width-66, y+68), radius=18, fill="#252e51" if i % 2 == 0 else "#202744")
        d.text((90, y+17), rank, font=font(27, True), fill="#ffd36e" if i < 3 else "#b6c0e4")
        d.text((205, y+18), name[:26], font=font(25, True), fill="#ffffff")
        d.text((width-260, y+18), points, font=font(25, True), fill="#7cf0d2")
        y += 82
    d.text((76, height-82), footer[:90], font=font(20), fill="#aab5d9")
    out = io.BytesIO()
    im.save(out, format="PNG", optimize=True)
    return out.getvalue()

def render_score_card(name, points, messages, replies, rank, giveaway_title):
    width, height = 1000, 620
    im = Image.new("RGB", (width, height), "#11162e")
    d = ImageDraw.Draw(im)
    for y in range(height):
        t = y / (height - 1)
        a, b = (15, 20, 48), (58, 25, 88)
        c = tuple(int(a[i] * (1-t) + b[i] * t) for i in range(3))
        d.line((0, y, width, y), fill=c)
    d.rounded_rectangle((30, 28, width-30, height-28), radius=36, fill="#171e3a", outline="#7962df", width=3)
    d.text((70, 62), "PLAYER RANK CARD", font=font(42, True), fill="#ffffff")
    d.text((74, 124), giveaway_title[:62], font=font(23), fill="#b9c5ef")
    d.rounded_rectangle((68, 190, width-68, 390), radius=28, fill="#252e51")
    d.text((105, 222), clean_name(name), font=font(38, True), fill="#ffffff")
    d.text((105, 295), f"RANK  #{rank}", font=font(31, True), fill="#ffd36e")
    d.text((width-350, 286), f"{fmt_points(points)} PTS", font=font(34, True), fill="#7cf0d2")
    d.rounded_rectangle((68, 420, 932, 530), radius=24, fill="#202744")
    d.text((105, 445), f"MESSAGES  {messages}", font=font(25, True), fill="#ffffff")
    d.text((535, 445), f"REPLIES  {replies}", font=font(25, True), fill="#ffffff")
    d.text((74, 558), "HOST GROUP: +0.5 / +1.4  •  MAIN COMMUNITY: 1.2× FOR BONUS-GROUP MEMBERS", font=font(18, True), fill="#aab5d9")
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

async def owner_dm(text, markup=None):
    try:
        await bot.send_message(OWNER_ID, text, reply_markup=markup)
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
            "🎉 GIVEAWAY ENTRY\n\nComplete the required membership checks, then press VERIFY & JOIN. The bonus group is optional.\n\n"
            "1. Join @xyronschannel\n2. Join the main community group\n3. Join @Random_Group_Chatv for 1.2× points from main-community messages (optional)",
            reply_markup=verify_keyboard(gid)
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
        await call.message.edit_text("✅ YOU'RE ENTERED!\n\nYour entry is confirmed. Host-group messages earn normal points. Main-community messages earn 1.2× if you are a member of @Random_Group_Chatv.")
    except Exception:
        pass

@dp.message(F.chat.type.in_({ChatType.GROUP, ChatType.SUPERGROUP}))
async def group_handler(message: Message):
    user = message.from_user
    if not user or user.is_bot or message.sender_chat:
        return
    if (message.text or "").strip().lower() == "giveaway start":
        if not is_owner(user.id):
            return
        old = active_giveaway(message.chat.id)
        if old:
            await owner_dm(f"⚠️ A giveaway is already active in {message.chat.title} (#{old['id']}). End it before starting another.")
            return
        cur = db.execute(
            "INSERT INTO giveaways(host_chat_id,host_chat_title,started_at,status) VALUES(?,?,?,'active')",
            (message.chat.id, message.chat.title or "Telegram group", int(time.time()))
        )
        db.commit()
        gid = cur.lastrowid
        announcement = (
            "🎉 XYRON COMMUNITY GIVEAWAY 🎉\n\n"
            "Chat, earn points and climb the leaderboard!\n\n"
            "⭐ Normal message: +0.5 points\n"
            "💬 Reply to a member: +1.4 points\n"
            "🌟 Main community messages: 1.2× for members of @Random_Group_Chatv\n\n"
            "Join @xyronschannel and the main community group, then verify through the JOIN GIVEAWAY button.\n"
            "Join @Random_Group_Chatv for the main-community bonus.\n"
            "Use /prize only in this giveaway group."
        )
        await owner_dm(
            f"✅ Giveaway #{gid} has started in {message.chat.title}.\n\n"
            "Forward the announcement below to that group and pin it."
        )
        await owner_dm(announcement, join_keyboard(gid))
        return

    raw_text = (message.text or "").strip()
    if message.chat.id == MAIN_GROUP_ID:
        # Main community messages are a bonus-scoring source only. Ignore commands here.
        if raw_text.startswith("/"):
            return
        if not await is_bonus_group_member(user.id):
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
    if command in ("/score", "/rank"):
        target = message.reply_to_message.from_user if message.reply_to_message else user
        if not target or target.is_bot:
            return
        score = get_score(giveaway["id"], target.id)
        if not score:
            await message.reply("No verified entry or score found for this member.")
            return
        card = render_score_card(
            target.full_name, score["points"], score["messages"], score["replies"],
            user_rank(giveaway["id"], target.id), f"{giveaway['host_chat_title']} • Giveaway #{giveaway['id']}"
        )
        await message.reply_photo(BufferedInputFile(card, filename=f"rank-{target.id}.png"))
        return
    if command == "/prize":
        _, rows = top_rows(giveaway["id"], 10)
        if not rows:
            rows = [("—", "No participants yet", "0 pts")]
        card = render_leaderboard(
            "GIVEAWAY LEADERBOARD", f"{giveaway['host_chat_title']} • Giveaway #{giveaway['id']}",
            rows, "Host group +0.5 / +1.4  |  Main community 1.2× for bonus-group members"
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
        await owner_dm(f"🏁 Giveaway #{giveaway['id']} has ended in {giveaway['host_chat_title']}.")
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
            "/prize — image leaderboard\n"
            "/score — your score; reply to a user's message with /score to inspect them\n"
            "/giveaway — active giveaway details\n"
            "/endgiveaway — end the latest active giveaway\n"
            "Main-community messages earn 1.2× for members of @Random_Group_Chatv; /prize is ignored in the main community."
        )
        return
    active = db.execute("SELECT * FROM giveaways WHERE status='active' ORDER BY id DESC LIMIT 1").fetchone()
    if command.startswith(("/prize", "/score", "/rank", "/giveaway", "/endgiveaway")) and not active:
        await message.answer("There is no active giveaway.")
        return
    if command.startswith("/giveaway"):
        await message.answer(
            f"🎉 Giveaway #{active['id']}\nGroup: {active['host_chat_title']}\n"
            f"Started: {time.strftime('%Y-%m-%d %H:%M UTC', time.gmtime(active['started_at']))}\nStatus: ACTIVE"
        )
    elif command.startswith("/endgiveaway"):
        db.execute("UPDATE giveaways SET status='ended',ended_at=? WHERE id=?", (int(time.time()), active["id"]))
        db.commit()
        await message.answer(f"🏁 Giveaway #{active['id']} ended. Use /prize for the final leaderboard.")
    elif command.startswith(("/score", "/rank")):
        target = message.reply_to_message.from_user if message.reply_to_message else message.from_user
        if not target:
            await message.answer("I couldn't identify that user.")
            return
        score = get_score(active["id"], target.id)
        if not score:
            await message.answer("No verified entry or score found for this user.")
            return
        card = render_score_card(
            target.full_name, score["points"], score["messages"], score["replies"],
            user_rank(active["id"], target.id), f"{active['host_chat_title']} • Giveaway #{active['id']}"
        )
        await message.answer_photo(BufferedInputFile(card, filename=f"rank-{target.id}.png"))
    elif command.startswith("/prize"):
        _, rows = top_rows(active["id"], 10)
        if not rows:
            rows = [("—", "No participants yet", "0 pts")]
        card = render_leaderboard(
            "GIVEAWAY LEADERBOARD", f"{active['host_chat_title']} • Giveaway #{active['id']}",
            rows, "Host group +0.5 / +1.4  |  Main community 1.2× for bonus-group members"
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
    await dp.start_polling(bot, allowed_updates=dp.resolve_used_update_types())

if __name__ == "__main__":
    asyncio.run(main())
