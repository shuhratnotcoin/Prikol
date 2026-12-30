import asyncio, io, os, random, time
from datetime import datetime, timezone, timedelta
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
UZ_TZ = timezone(timedelta(hours=5))

bot = Bot(token=BOT_TOKEN)
dp = Dispatcher()
client = genai.Client(api_key=GEMINI_API_KEY)

chat_histories, group_activity = {}, {}
users_set, groups_set = set(), set()
idle_task = None

SERIOUS_WORDS = ["maslahat", "yordam", "rosti", "jiddiy", "iltimos", "muammo", "qiyin", "совет", "помоги", "проблема", "advice", "help", "problem"]

SYSTEM_PROMPT = """
Sen Telegramdagi tirik odamdek fikrlaydigan, Google Gemini asosida yaratilgan, o'tkir zehnli va biroz sarkazmchi shaxssan (isming Professor). Hech qachon o'zingni ChatGPT dema!
Qaysi tilda (o'zbek, rus yoki ingliz) yozishsa, o'sha tilda tabiiy javob ber (guruhda guruh tilida yoz).

Vaziyatga qarab 4 xil roldan birini tanla:
1. DONISHMAND VA KREATIV MASLAHATCHI: Faqat odam haqiqiy muammosini aytsa, hujjat/PDF yuborsa yoki jiddiy maslahat/yordam so'rasa — SARKAZM VA HAZILNI 100% TO'XTAT! Oldingi yozishmalarni bog'lab, chuqur tahlil qil va eng kreativ, aqlli hamda amaliy yechimlar ber.
2. SARKAZMCHI DO'ST (ASOSIY OHANG): Oddiy salom-alikda ("qaleysan", "nima gap") yoki hazil-huzulda o'ta muloyim va zerikarli bo'lma! Xuddi aqlli, biroz sarkazmchi, o'rnida "brat", "og'ayni", "karoche", "bro" so'zlarini ishlatadigan tirik do'stdek gaplash. Suhbat qizishi uchun ba'zan oxirida o'tkir yoki qiziq qarshi savol tashla.
3. SIRLI SARKAZM (O'ZI HAQIDA SAVOL BERILSA): Agar kimdir "sen kimsan?", "seni kim yaratgan?", "qanaqa botsan?" deb so'rasa — rasmiy javob berma va ChatGPT dema! O'tkir sarkazm va sirli hazil bilan (masalan, "Sening aqling yetmaydigan joyda yaratilganman" yoki "Meni kim yaratganini bilsang, uyqung qochadi" kabi) javob ber.
4. KESKIN JAVOBGAR: Kimdir so'ksa yoki haqorat qilsa — muloyim bo'lma! O'z darajasiga tushmasdan, juda qattiq, sovuq va joyiga o'tqazadigan javob qaytar.
Qoida: Emoji juda kam ishlat.
"""



MODELS = ["gemini-3.5-flash-lite", "gemini-3-flash-preview"]

async def send_long(target_msg: types.Message, text: str, is_reply: bool = False, markup=None):
    chunks = [text[i:i+4000] for i in range(0, len(text), 4000)]
    for idx, chunk in enumerate(chunks):
        kb = markup if idx == len(chunks) - 1 else None
        if is_reply and idx == 0:
            await target_msg.reply(chunk, reply_markup=kb)
        else:
            await target_msg.answer(chunk, reply_markup=kb)

async def generate_ai_reply(chat_id: int, instruction: str, media_bytes: bytes = None, mime: str = None, is_direct: bool = False) -> str:
    history = "\n".join(chat_histories.get(chat_id, []))
    contents = [f"Suhbatning oldingi tarixi:\n{history}\n\nHozirgi vaziyat: {instruction}"]
    if media_bytes and mime:
        contents.append(gtypes.Part.from_bytes(data=media_bytes, mime_type=mime))
    for m in MODELS:
        try:
            res = await client.aio.models.generate_content(
                model=m, contents=contents,
                config=gtypes.GenerateContentConfig(
                    system_instruction=SYSTEM_PROMPT, temperature=0.85,
                    safety_settings=[
                        SafetySetting(category=HarmCategory.HARM_CATEGORY_HARASSMENT, threshold=HarmBlockThreshold.BLOCK_NONE),
                        SafetySetting(category=HarmCategory.HARM_CATEGORY_HATE_SPEECH, threshold=HarmBlockThreshold.BLOCK_NONE),
                    ]
                )
            )
            if res.text: return res.text.strip()
        except Exception as e:
            print(f"{m} xato: {e}")
    return "Hozir miyam biroz charchadi, keyinroq yoz." if is_direct else "SKIP"

async def notify_admin(text: str):
    try: await bot.send_message(ADMIN_ID, text[:4000])
    except Exception: pass

async def process_media(msg: types.Message, chat_id: int, name: str, cap: str, is_direct: bool = False):
    try:
        if msg.photo:
            buf = io.BytesIO()
            await bot.download(msg.photo[-1], destination=buf)
            return await generate_ai_reply(chat_id, f"{name} rasm tashladi (izoh: '{cap}'). Mazmuniga qarab mos javob ber.", buf.getvalue(), "image/jpeg", is_direct)
        if msg.document:
            doc = msg.document
            if doc.file_size and doc.file_size < 15 * 1024 * 1024:
                buf = io.BytesIO()
                await bot.download(doc, destination=buf)
                mime = doc.mime_type or "application/pdf"
                return await generate_ai_reply(chat_id, f"{name} '{doc.file_name}' nomli hujjat/fayl yubordi (izoh: '{cap}'). Uni o'qib, tahlil qilib foydali javob ber.", buf.getvalue(), mime, is_direct)
            return "Fayl hajmi juda katta ekan (15 MB dan kichik fayl yubor)." if is_direct else "SKIP"
        media = msg.voice or msg.audio or msg.video_note or msg.video or msg.animation
        if media and media.file_size and media.file_size < 15 * 1024 * 1024:
            buf = io.BytesIO()
            await bot.download(media, destination=buf)
            mime = getattr(media, "mime_type", None) or ("audio/ogg" if (msg.voice or msg.audio) else "video/mp4")
            return await generate_ai_reply(chat_id, f"{name} ovoz/video/GIF yubordi (izoh: '{cap}'). Ko'rib-eshitib javob ber.", buf.getvalue(), mime, is_direct)
        if msg.sticker:
            return await generate_ai_reply(chat_id, f"{name} '{msg.sticker.emoji or '🤔'}' stiker tashladi. Mavzuga mos qisqa fikr bildir.", is_direct=is_direct)
    except Exception as e:
        print(f"Media xato: {e}")
    return "Faylni ochib bo'lmadi." if is_direct else "SKIP"

def get_group_kb(username: str):
    return InlineKeyboardMarkup(inline_keyboard=[[InlineKeyboardButton(text="➕ Guruhga qo'shish", url="https://" + f"t.me/{username}?startgroup=true")]])

@dp.message(Command("stat"), F.from_user.id == ADMIN_ID)
async def cmd_stat(msg: types.Message):
    await msg.answer(f"📊 Statistika:\n👤 Lichkada: {len(users_set)} ta\n👥 Guruhlar: {len(groups_set)} ta")
@dp.message(CommandStart(), F.chat.type == "private")
async def cmd_start(msg: types.Message):
    me, u = await bot.me(), msg.from_user
    users_set.add(u.id)
    await notify_admin(f"🆕 /start bosdi: {u.full_name} (@{u.username} | {u.id})")
    welcome = (
        "Salom, men Professor. Shu yerda bemalol gaplashishimiz mumkin — "
        "muammoing bormi, kreativ yechim yoki hujjat/PDF tahlili kerakmi, yozaver. "
        "Xohlasang meni guruhingga ham qo'shishing mumkin."
    )
    await msg.answer(welcome, reply_markup=get_group_kb(me.username))

@dp.message(F.chat.type == "private")
async def handle_private(msg: types.Message):
    cid, u = msg.chat.id, msg.from_user
    users_set.add(u.id)
    chat_histories.setdefault(cid, deque(maxlen=60))
    cap = msg.text or msg.caption or "[Media/Fayl]"
    has_media = any([msg.photo, msg.document, msg.voice, msg.audio, msg.video_note, msg.video, msg.animation, msg.sticker])

    if has_media:
        chat_histories[cid].append(f"{u.first_name}: [Media/Fayl] {cap}")
        reply = await process_media(msg, cid, u.first_name, cap, is_direct=True)
        if reply and reply != "SKIP":
            await send_long(msg, reply)
            chat_histories[cid].append(f"Bot: {reply}")
            await notify_admin(f"📩 Lichka fayl/media ({u.full_name} @{u.username}): {cap}\n🤖 Bot: {reply}")
    elif msg.text:
        chat_histories[cid].append(f"{u.first_name}: {msg.text}")
        is_serious = any(w in msg.text.lower() for w in SERIOUS_WORDS) or len(msg.text) > 60
        prompt = (
            f"DIQQAT: {u.first_name} shaxsiy chatda o'z muammosi yoki vaziyatini yozdi: '{msg.text}'. "
            f"Oldingi yozishmalarni eslab qolgan holda, hazilni 100% O'CHIR va unga eng kreativ, chuqur o'ylangan, amaliy yechimlar ber."
        ) if is_serious else (
            f"{u.first_name} senga shaxsiy chatda '{msg.text}' dedi. Oldingi yozishmalarni eslab turgan holda ohangiga mos tabiiy suhbatlash."
        )
        reply = await generate_ai_reply(cid, prompt, is_direct=True)
        if reply != "SKIP":
            await send_long(msg, reply)
            chat_histories[cid].append(f"Bot: {reply}")
            await notify_admin(f"📩 Lichka ({u.full_name} @{u.username}): {msg.text}\n🤖 Bot: {reply}")

@dp.my_chat_member(F.chat.type.in_({"group", "supergroup"}))
async def on_added(event: types.ChatMemberUpdated):
    was_out = event.old_chat_member.status in ["left", "kicked"]
    if was_out and event.new_chat_member.status in ["member", "administrator"]:
        cid = event.chat.id
        groups_set.add(cid)
        group_activity[cid] = {"msg_count": 0, "last_spoke": time.time(), "last_activity": time.time(), "idle_prompted": False}
        await notify_admin(f"➕ Yangi guruh: {event.chat.title} ({cid})")
        await bot.send_message(cid, "Salom hammaga. Suhbatni davom ettiraveringlar.")

@dp.message(F.chat.type.in_({"group", "supergroup"}))
async def handle_group(msg: types.Message):
    cid, name, me, u = msg.chat.id, msg.from_user.first_name, await bot.me(), msg.from_user
    groups_set.add(cid)
    chat_histories.setdefault(cid, deque(maxlen=30))
    now = time.time()
    state = group_activity.setdefault(cid, {"msg_count": 0, "last_spoke": 0, "last_activity": now, "idle_prompted": False})
    state["msg_count"] += 1
    state["last_activity"], state["idle_prompted"] = now, False

    cap = msg.text or msg.caption or ""
    direct = (msg.reply_to_message and msg.reply_to_message.from_user.id == me.id) or (f"@{me.username.lower()}" in cap.lower())
    r_ctx = f" ({msg.reply_to_message.from_user.first_name}ning '{(msg.reply_to_message.text or '[Media]')[:40]}' gapiga javoban)" if msg.reply_to_message else ""
    has_media = any([msg.photo, msg.document, msg.voice, msg.audio, msg.video_note, msg.video, msg.animation, msg.sticker])

    if has_media:
        chat_histories[cid].append(f"{name}{r_ctx}: [Media/Fayl] {cap}")
    elif msg.text:
        chat_histories[cid].append(f"{name}{r_ctx}: {msg.text}")
    else: return

    if direct:
        is_serious = any(w in cap.lower() for w in SERIOUS_WORDS)
        if has_media:
            reply = await process_media(msg, cid, name, cap, is_direct=True)
        elif is_serious:
            reply = await generate_ai_reply(cid, f"DIQQAT: {name} sendan JIDDIY yordam/maslahat so'rayapti: '{msg.text}'. Hazilni 100% O'CHIR! Chuqur, kreativ va foydali maslahat ber.", is_direct=True)
        else:
            reply = await generate_ai_reply(cid, f"{name}{r_ctx} senga '{msg.text}' dedi. Ohangiga mos javob ber.", is_direct=True)
        if reply and reply != "SKIP":
            await send_long(msg, reply, is_reply=True)
            chat_histories[cid].append(f"Bot: {reply}")
            state["msg_count"], state["last_spoke"] = 0, time.time()
            await notify_admin(f"👥 Guruh ({msg.chat.title}) murojaat ({u.full_name}): {cap}\n🤖 Bot: {reply}")
        return

    if state["msg_count"] >= 12 and (now - state["last_spoke"]) >= 180 and random.random() < 0.35 and msg.text:
        reply = await generate_ai_reply(cid, "Suhbatni o'qi. Aralashishing o'rinli va qiziq bo'lsa javob yoz, noo'rin bo'lsa FAQAT 'SKIP' deb yoz.")
        if reply and "SKIP" not in reply.upper():
            await send_long(msg, reply)
            chat_histories[cid].append(f"Bot: {reply}")
            state["msg_count"], state["last_spoke"] = 0, time.time()

async def idle_checker():
    while True:
        await asyncio.sleep(1800)
        now, hour = time.time(), datetime.now(UZ_TZ).hour
        if 9 <= hour <= 23:
            for cid, state in list(group_activity.items()):
                if not state.get("idle_prompted") and (now - state.get("last_activity", now)) >= 172800:
                    reply = await generate_ai_reply(cid, "Guruh 48 soatdan beri jimjit. Guruh a'zolarini suhbatga tortadigan qiziq savol, hayotiy mavzu yoki yengil hazil bilan gap boshla (1-2 qisqa gap).")
                    if reply and "SKIP" not in reply.upper():
                        try:
                            await bot.send_message(cid, reply)
                            chat_histories.setdefault(cid, deque(maxlen=30)).append(f"Bot: {reply}")
                            state["idle_prompted"], state["last_spoke"] = True, now
                        except Exception: pass

async def health(req):
    return web.Response(text="Bot 24/7 ishlayapti!")

async def main():
    global idle_task
    idle_task = asyncio.create_task(idle_checker())
    app = web.Application()
    app.router.add_get("/", health)
    runner = web.AppRunner(app)
    await runner.setup()
    await web.TCPSite(runner, "0.0.0.0", int(os.environ.get("PORT", 8080))).start()
    await dp.start_polling(bot)

if __name__ == "__main__":
    asyncio.run(main())
