import asyncio, io, os, random
from collections import deque
from aiohttp import web
from aiogram import Bot, Dispatcher, types, F
from aiogram.filters import CommandStart, Command
from aiogram.types import InlineKeyboardMarkup, InlineKeyboardButton
from google import genai
from google.genai import types as gtypes
from google.genai.types import HarmCategory, HarmBlockThreshold, SafetySetting

BOT_TOKEN = os.getenv("BOT_TOKEN")
GEMINI_API_KEY = os.getenv("GEMINI_API_KEY")
ADMIN_ID = 7657445411

bot = Bot(token=BOT_TOKEN)
dp = Dispatcher()
client = genai.Client(api_key=GEMINI_API_KEY)

chat_histories = {}
users_set, groups_set = set(), set()

SYSTEM_PROMPT = """
Sen Telegram guruhidagi tili o'tkir, hazilkash, kinoyasi kuchli va gapga usta ishtirokchisan.
Senga qaysi tilda (o'zbek, rus yoki ingliz) murojaat qilishsa yoki yozishsa, o'sha tilda xuddi haqiqiy odamdek, qisqa va tabiiy javob ber (umumiy suhbatda guruhdagi asosiy tilda yoz).
Taqiqlar: "brat", "og'ayni", "karoche", "vooy", "oho", "qani, yana...", "братан", "короче", "bro" kabi shablon so'zlarni UMUMAN ishlatma. Birovning gapini qo'shtirnoq ichiga olib masxara qilma. Javoblar 1 ta qisqa gap (4-12 so'z) bo'lsin, emoji juda kam ishlat.
Uslub: Yumshoq bo'lma! Har bir gap, rasm, ovoz yoki videodan hazil yoki achchiqroq kinoya ("podkol") chiqar. Odamlarning maqtanishini yoki bahonasini darrov ilib olib ustidan kuldir, lekin og'ir so'kinish va haqoratga o'tma.
"""

MODELS = ["gemini-3.5-flash-lite", "gemini-3-flash-preview", "gemini-2.5-flash-lite"]

def generate_ai_reply(chat_id: int, instruction: str, media_bytes: bytes = None, mime: str = None) -> str:
    history = "\n".join(chat_histories.get(chat_id, []))
    contents = [f"Oxirgi yozishmalar:\n{history}\n\nKo'rsatma: {instruction}"]
    if media_bytes and mime:
        contents.append(gtypes.Part.from_bytes(data=media_bytes, mime_type=mime))
    
    for m in MODELS:
        try:
            res = client.models.generate_content(
                model=m, contents=contents,
                config=gtypes.GenerateContentConfig(
                    system_instruction=SYSTEM_PROMPT, temperature=0.95,
                    safety_settings=[SafetySetting(category=HarmCategory.HARM_CATEGORY_HARASSMENT, threshold=HarmBlockThreshold.BLOCK_NONE)]
                )
            )
            if res.text:
                return res.text.strip()
        except Exception as e:
            print(f"{m} xato: {e}")
    return "Hozir miyam ishlamayapti, keyinroq yoz."

async def notify_admin(text: str):
    try:
        await bot.send_message(ADMIN_ID, text)
    except Exception as e:
        print(f"Adminga yuborishda xato: {e}")

async def process_media(msg: types.Message, chat_id: int, name: str, cap: str):
    if msg.photo:
        buf = io.BytesIO()
        await bot.download(msg.photo[-1], destination=buf)
        return generate_ai_reply(chat_id, f"{name} rasm tashladi (izoh: '{cap}'). Rasmni ko'rib o'tkir kinoya qil.", buf.getvalue(), "image/jpeg")

    media = msg.voice or msg.audio or msg.video_note or msg.video or msg.animation
    if media:
        if media.file_size and media.file_size < 15 * 1024 * 1024:
            buf = io.BytesIO()
            await bot.download(media, destination=buf)
            mime = getattr(media, "mime_type", None) or ("audio/ogg" if (msg.voice or msg.audio) else "video/mp4")
            return generate_ai_reply(chat_id, f"{name} ovoz/video/GIF yubordi (izoh: '{cap}'). Ko'rib-eshitib, qaysi tilda bo'lsa o'sha tilda achchiq hazil qil.", buf.getvalue(), mime)
        return generate_ai_reply(chat_id, f"{name} juda katta fayl tashladi, hajmiga kinoya qil.")

    if msg.sticker:
        return generate_ai_reply(chat_id, f"{name} '{msg.sticker.emoji or '🤔'}' stiker tashladi. Suhbatga mos o'tkir hazil tashla.")
    return None

def get_group_kb(username: str):
    link = "https://" + f"t.me/{username}?startgroup=true"
    return InlineKeyboardMarkup(inline_keyboard=[[InlineKeyboardButton(text="➕ Guruhga qo'shish", url=link)]])

@dp.message(Command("stat"), F.from_user.id == ADMIN_ID)
async def cmd_stat(msg: types.Message):
    await msg.answer(f"📊 Statistika:\n👤 Lichkada: {len(users_set)} ta\n👥 Guruhlar: {len(groups_set)} ta")

@dp.message(CommandStart(), F.chat.type == "private")
async def cmd_start(msg: types.Message):
    me = await bot.get_me()
    u = msg.from_user
    users_set.add(f"{u.full_name} (@{u.username})")
    if u.id != ADMIN_ID:
        await notify_admin(f"🆕 /start bosdi:\n👤 {u.full_name} (@{u.username} | ID: {u.id})")
    await msg.answer("Lichkada ikkalamiz bir-birimizga termulib o'tirmaymiz-ku.\nMeni guruhga qo'sh va admin qil — haqiqiy tomosha o'sha yerda bo'ladi.", reply_markup=get_group_kb(me.username))

@dp.message(F.chat.type == "private")
async def handle_private(msg: types.Message):
    cid, u, me = msg.chat.id, msg.from_user, await bot.get_me()
    users_set.add(f"{u.full_name} (@{u.username})")
    chat_histories.setdefault(cid, deque(maxlen=10))
    cap = msg.text or msg.caption or "[Media]"

    if msg.photo or msg.voice or msg.audio or msg.video_note or msg.video or msg.animation or msg.sticker:
        chat_histories[cid].append(f"{u.first_name}: [Media] {cap}")
        reply = await process_media(msg, cid, u.first_name, cap)
        if reply:
            await msg.answer(reply, reply_markup=get_group_kb(me.username))
            chat_histories[cid].append(f"Bot: {reply}")
            if u.id != ADMIN_ID:
                await notify_admin(f"📩 Lichkaga media keldi ({u.full_name} @{u.username}):\n💬 {cap}\n🤖 Bot javobi: {reply}")
    elif msg.text:
        chat_histories[cid].append(f"{u.first_name}: {msg.text}")
        reply = generate_ai_reply(cid, f"{u.first_name} lichkada '{msg.text}' dedi. O'sha tilda o'tkir hazil bilan javob ber va guruhga qo'shishini ayt.")
        await msg.answer(reply, reply_markup=get_group_kb(me.username))
        chat_histories[cid].append(f"Bot: {reply}")
        if u.id != ADMIN_ID:
            await notify_admin(f"📩 Lichkaga yozdi ({u.full_name} @{u.username}):\n💬 {msg.text}\n🤖 Bot javobi: {reply}")

@dp.my_chat_member()
async def on_added(event: types.ChatMemberUpdated):
    if event.new_chat_member.status in ["member", "administrator"]:
        groups_set.add(event.chat.title)
        await notify_admin(f"➕ Yangi guruhga qo'shildi:\n👥 {event.chat.title} (ID: {event.chat.id})")
        await bot.send_message(event.chat.id, "Men keldim. Endi bu guruhda tinchlik bo'lmasligiga kafolat beraman.")

@dp.message(F.chat.type.in_({"group", "supergroup"}))
async def handle_group(msg: types.Message):
    cid, name, me = msg.chat.id, msg.from_user.first_name, await bot.get_me()
    u = msg.from_user
    groups_set.add(msg.chat.title)
    chat_histories.setdefault(cid, deque(maxlen=15))
    cap = msg.text or msg.caption or ""
    direct = (msg.reply_to_message and msg.reply_to_message.from_user.id == me.id) or (f"@{me.username}" in cap)

    if msg.photo or msg.voice or msg.audio or msg.video_note or msg.video or msg.animation or msg.sticker:
        chat_histories[cid].append(f"{name}: [Media] {cap}")
        if direct or random.random() < 0.35:
            reply = await process_media(msg, cid, name, cap)
            if reply:
                await msg.reply(reply)
                chat_histories[cid].append(f"Bot: {reply}")
                if direct and u.id != ADMIN_ID:
                    await notify_admin(f"👥 Guruhda ({msg.chat.title}) botga media tashlandi:\n👤 {u.full_name} (@{u.username}): {cap}\n🤖 Bot: {reply}")
    elif msg.text:
        chat_histories[cid].append(f"{name}: {msg.text}")
        if direct:
            reply = generate_ai_reply(cid, f"{name} senga murojaat qildi, o'sha tilda achchiqroq hazil bilan javob ber.")
            await msg.reply(reply)
            chat_histories[cid].append(f"Bot: {reply}")
            if u.id != ADMIN_ID:
                await notify_admin(f"👥 Guruhda ({msg.chat.title}) botga yozishdi:\n👤 {u.full_name} (@{u.username}): {msg.text}\n🤖 Bot: {reply}")
        elif len(chat_histories[cid]) >= 5 and random.random() < 0.25:
            reply = generate_ai_reply(cid, "Suhbatga qo'shilib, mavzuga mos bitta o'tkir hazil tashla.")
            await msg.answer(reply)
            chat_histories[cid].append(f"Bot: {reply}")

async def health(req): return web.Response(text="Bot 24/7 ishlayapti!")

async def main():
    app = web.Application()
    app.router.add_get("/", health)
    runner = web.AppRunner(app)
    await runner.setup()
    await web.TCPSite(runner, "0.0.0.0", int(os.environ.get("PORT", 8080))).start()
    await dp.start_polling(bot)

if __name__ == "__main__":
    asyncio.run(main())
