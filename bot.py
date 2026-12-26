import asyncio
import io
import os
import random
from collections import deque
from aiohttp import web
from aiogram import Bot, Dispatcher, types, F
from aiogram.filters import CommandStart
from aiogram.types import InlineKeyboardMarkup, InlineKeyboardButton
from google import genai
from google.genai import types as genai_types
from google.genai.types import HarmCategory, HarmBlockThreshold, SafetySetting

BOT_TOKEN = os.getenv("BOT_TOKEN")
GEMINI_API_KEY = os.getenv("GEMINI_API_KEY")

bot = Bot(token=BOT_TOKEN)
dp = Dispatcher()
client = genai.Client(api_key=GEMINI_API_KEY)

chat_histories = {}

SYSTEM_PROMPT = """
Sen Telegram guruhidagi tili o'tkir, hazilkash, kinoyasi kuchli va gapga usta ishtirokchisan.
O'zbek tilida xuddi haqiqiy odamdek, qisqa va tabiiy yozasan.

Qat'iy taqiqlar:
- "brat", "og'ayni", "karoche", "vooy", "oho", "qani, yana..." kabi yasama va shablon so'zlarni UMUMAN ishlatma.
- Birovning gapini qo'shtirnoq ichiga olib ("bezota qildim" emish) masxara qilma — bu sun'iy chiqadi.
- Uzun gap tuzma. Javoblaring 1 ta qisqa gapdan (4-12 so'z) iborat bo'lsin.
- Emoji juda kam ishlat.

Uslubing va hazil darajang:
- Yumshoq va muloyim bo'lma! Har bir gap, rasm, ovoz yoki videodan hazil yoki achchiqroq kinoya ("podkol") chiqar.
- Odamlarning maqtanishini, bahonasini yoki g'alati harakatini darrov ilib olib, ustidan kuldiradigan qilib javob ber.
- Lekin og'ir so'kinish va haqoratga o'tma — aqlli, o'tkir va kutilmagan hazillar bilan javob ber.
"""

MODELS = ["gemini-3.5-flash-lite", "gemini-3-flash-preview", "gemini-2.5-flash-lite"]

def generate_ai_reply(chat_id: int, prompt_instruction: str, media_bytes: bytes = None, mime_type: str = None) -> str:
    history_text = "\n".join(chat_histories.get(chat_id, []))
    full_prompt = f"Oxirgi yozishmalar:\n{history_text}\n\nKo'rsatma: {prompt_instruction}"
    
    contents = [full_prompt]
    if media_bytes and mime_type:
        contents.append(
            genai_types.Part.from_bytes(data=media_bytes, mime_type=mime_type)
        )
    
    for model_name in MODELS:
        try:
            response = client.models.generate_content(
                model=model_name,
                contents=contents,
                config=genai_types.GenerateContentConfig(
                    system_instruction=SYSTEM_PROMPT,
                    temperature=0.95,
                    safety_settings=[
                        SafetySetting(
                            category=HarmCategory.HARM_CATEGORY_HARASSMENT,
                            threshold=HarmBlockThreshold.BLOCK_NONE,
                        ),
                    ]
                )
            )
            if response.text:
                return response.text.strip()
        except Exception as e:
            print(f"{model_name} xatolik berdi: {e}")
            continue
            
    return "Hozir miyam ishlamayapti, keyinroq yoz."

# Har qanday media (rasm, ovoz, video, dumaloq video, GIF, stiker) ni tahlil qilish yordamchisi
async def process_media_message(message: types.Message, chat_id: int, user_name: str, caption_or_text: str):
    # 1. RASM
    if message.photo:
        photo = message.photo[-1]
        buf = io.BytesIO()
        await bot.download(photo, destination=buf)
        return generate_ai_reply(
            chat_id,
            f"{user_name} rasm tashladi (izohi: '{caption_or_text}'). Rasm ichini ko'rib, o'tkir va kulgili kinoya qil.",
            media_bytes=buf.getvalue(),
            mime_type="image/jpeg"
        )

    # 2. OVOZLI XABAR (VOICE) YOKI AUDIO
    if message.voice or message.audio:
        media_obj = message.voice or message.audio
        if media_obj.file_size and media_obj.file_size < 15 * 1024 * 1024:
            buf = io.BytesIO()
            await bot.download(media_obj, destination=buf)
            mime = media_obj.mime_type or "audio/ogg"
            return generate_ai_reply(
                chat_id,
                f"{user_name} ovozli xabar yubordi. Ovozni eshitib, gapiga mos achchiqroq hazil bilan javob ber.",
                media_bytes=buf.getvalue(),
                mime_type=mime
            )

    # 3. DUMALOQ VIDEO XABAR (VIDEO_NOTE), ODDIY VIDEO YOKI GIF (ANIMATION)
    if message.video_note or message.video or message.animation:
        media_obj = message.video_note or message.video or message.animation
        label = "dumaloq video xabar" if message.video_note else ("GIF" if message.animation else "video")
        if media_obj.file_size and media_obj.file_size < 15 * 1024 * 1024:
            buf = io.BytesIO()
            await bot.download(media_obj, destination=buf)
            mime = getattr(media_obj, "mime_type", None) or "video/mp4"
            return generate_ai_reply(
                chat_id,
                f"{user_name} {label} yubordi (izohi: '{caption_or_text}'). Videoni ko'rib va eshitib, ichidagiga qarab o'tkir hazil qil.",
                media_bytes=buf.getvalue(),
                mime_type=mime
            )
        else:
            return generate_ai_reply(
                chat_id,
                f"{user_name} juda katta hajmli {label} tashladi. Hajmi kattaligiga kinoya qil."
            )

    # 4. STIKER
    if message.sticker:
        emoji = message.sticker.emoji or "🤔"
        return generate_ai_reply(
            chat_id,
            f"{user_name} '{emoji}' ma'nosidagi stiker tashladi. Suhbatga moslab o'tkir hazil tashla."
        )

    return None

# 1. Shaxsiy chatda /start bosilganda
@dp.message(CommandStart(), F.chat.type == "private")
async def cmd_start_private(message: types.Message):
    bot_info = await bot.get_me()
    
    add_group_kb = InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(
                    text="➕ Guruhga qo'shish",
                    url=f"https://t.me{bot_info.username}?startgroup=true"
                )
            ]
        ]
    )
    
    welcome_text = (
        "Lichkada ikkalamiz bir-birimizga termulib o'tirmaymiz-ku.\n"
        "Meni guruhga qo'sh va admin qil — haqiqiy tomosha o'sha yerda bo'ladi."
    )
    await message.answer(welcome_text, reply_markup=add_group_kb)

# 2. Shaxsiy chatda har qanday xabar (matn, rasm, ovoz, video) kelganda
@dp.message(F.chat.type == "private")
async def handle_private_message(message: types.Message):
    chat_id = message.chat.id
    user_name = message.from_user.first_name
    bot_info = await bot.get_me()

    if chat_id not in chat_histories:
        chat_histories[chat_id] = deque(maxlen=10)

    add_group_kb = InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(
                    text="➕ Guruhga qo'shish",
                    url=f"https://t.me{bot_info.username}?startgroup=true"
                )
            ]
        ]
    )

    caption_or_text = message.text or message.caption or ""
    
    # Agar media bo'lsa, ko'rib/eshitib javob beradi
    if message.photo or message.voice or message.audio or message.video_note or message.video or message.animation or message.sticker:
        chat_histories[chat_id].append(f"{user_name}: [Media yubordi] {caption_or_text}")
        reply = await process_media_message(message, chat_id, user_name, caption_or_text)
        if reply:
            await message.answer(reply, reply_markup=add_group_kb)
            chat_histories[chat_id].append(f"Bot: {reply}")
        return

    if message.text:
        chat_histories[chat_id].append(f"{user_name}: {message.text}")
        reply = generate_ai_reply(
            chat_id,
            f"{user_name} senga shaxsiy chatda '{message.text}' deb yozdi. O'tkirroq hazil bilan javob ber va guruhga qo'shishini ayt."
        )
        await message.answer(reply, reply_markup=add_group_kb)
        chat_histories[chat_id].append(f"Bot: {reply}")

# 3. Guruhga qo'shilganda kirish
@dp.my_chat_member()
async def on_added_to_group(event: types.ChatMemberUpdated):
    if event.new_chat_member.status in ["member", "administrator"]:
        await bot.send_message(
            event.chat.id,
            "Men keldim. Endi bu guruhda tinchlik bo'lmasligiga kafolat beraman."
        )

# 4. Guruhdagi barcha turdagi xabarlarni qabul qilish
@dp.message(F.chat.type.in_({"group", "supergroup"}))
async def handle_group_message(message: types.Message):
    chat_id = message.chat.id
    user_name = message.from_user.first_name
    bot_info = await bot.get_me()

    if chat_id not in chat_histories:
        chat_histories[chat_id] = deque(maxlen=15)

    caption_or_text = message.text or message.caption or ""
    is_replied = (
        message.reply_to_message 
        and message.reply_to_message.from_user.id == bot_info.id
    )
    is_mentioned = f"@{bot_info.username}" in caption_or_text
    direct_call = is_replied or is_mentioned

    # Media xabarlar (rasm, ovoz, dumaloq video, video, GIF, stiker)
    if message.photo or message.voice or message.audio or message.video_note or message.video or message.animation or message.sticker:
        chat_histories[chat_id].append(f"{user_name}: [Media yubordi] {caption_or_text}")
        # Murojaat qilinsa 100%, bo'lmasa 35% ehtimollik bilan ko'rib/eshitib javob beradi
        if direct_call or random.random() < 0.35:
            reply = await process_media_message(message, chat_id, user_name, caption_or_text)
            if reply:
                await message.reply(reply)
                chat_histories[chat_id].append(f"Bot: {reply}")
        return

    # Oddiy matnli xabarlar
    if message.text:
        chat_histories[chat_id].append(f"{user_name}: {message.text}")
        if direct_call:
            reply = generate_ai_reply(chat_id, f"{user_name} senga murojaat qildi, kulgili va achchiqroq hazil bilan javob ber.")
            await message.reply(reply)
            chat_histories[chat_id].append(f"Bot: {reply}")
        elif len(chat_histories[chat_id]) >= 5 and random.random() < 0.25:

