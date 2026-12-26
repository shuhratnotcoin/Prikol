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
Sen Telegram guruhidagi oddiy, lekin tili o'tkir va hazilkash ishtirokchisan.
O'zbek tilida xuddi haqiqiy odamdek, qisqa va tabiiy yozasan.

Qat'iy taqiqlar:
- "brat", "og'ayni", "karoche", "vooy", "oho", "qani, yana..." kabi shablon va yasama so'zlarni UMUMAN ishlatma.
- Birovning so'zini qo'shtirnoq ichiga olib ("bezota qildim" emish, "aqlli" savol) masxara qilma — bu juda sun'iy chiqadi.
- Uzun gap tuzma. Javoblaring 1 ta qisqa gapdan (3-8 so'z) iborat bo'lsin.
- Emoji deyarli ishlatma.

Uslubing:
- Xotirjam, biroz erinchoq, lekin gapni joyiga qo'yadigan zukko do'stdek javob ber.
- Masalan, kimdir "uzr bezota qildim" desa: "Mayli, bu safar kechirdim" yoki "Shunchaki zerikkaning ko'rinib turibdi" kabi tabiiy hazil qil.
"""

MODELS = ["gemini-3.5-flash-lite", "gemini-3-flash-preview", "gemini-2.5-flash-lite"]

def generate_ai_reply(chat_id: int, prompt_instruction: str, media_bytes: bytes = None, mime_type: str = None) -> str:
    history_text = "\n".join(chat_histories.get(chat_id, []))
    full_prompt = f"Guruhdagi oxirgi yozishmalar:\n{history_text}\n\nKo'rsatma: {prompt_instruction}"
    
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
                    temperature=0.85,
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
        "Lichkada zerikib o'tirish niyatim yo'q.\n"
        "Meni guruhga qo'sh va admin qil — qolganini o'zim hal qilaman."
    )
    await message.answer(welcome_text, reply_markup=add_group_kb)

@dp.my_chat_member()
async def on_added_to_group(event: types.ChatMemberUpdated):
    if event.new_chat_member.status in ["member", "administrator"]:
        await bot.send_message(
            event.chat.id,
            "Men keldim. Davom etaveringlar, xalaqit bermayman."
        )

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

    if message.photo:
        chat_histories[chat_id].append(f"{user_name}: [Rasm yubordi] {caption_or_text}")
        if direct_call or random.random() < 0.30:
            photo = message.photo[-1]
            buf = io.BytesIO()
            await bot.download(photo, destination=buf)
            reply = generate_ai_reply(
                chat_id,
                f"{user_name} rasm tashladi (izohi: '{caption_or_text}'). Rasmga qarab qisqa va tabiiy izoh ber.",
                media_bytes=buf.getvalue(),
                mime_type="image/jpeg"
            )
            await message.reply(reply)
            chat_histories[chat_id].append(f"Bot: {reply}")
        return

    if message.voice:
        chat_histories[chat_id].append(f"{user_name}: [Ovozli xabar yubordi]")
        if direct_call or random.random() < 0.35:
            buf = io.BytesIO()
            await bot.download(message.voice, destination=buf)
            reply = generate_ai_reply(
                chat_id,
                f"{user_name} ovozli xabar yubordi. Eshitib, gapiga mos qisqa va tabiiy javob ber.",
                media_bytes=buf.getvalue(),
                mime_type="audio/ogg"
            )
            await message.reply(reply)
            chat_histories[chat_id].append(f"Bot: {reply}")
        return

    if message.sticker:
        emoji = message.sticker.emoji or "🤔"
        chat_histories[chat_id].append(f"{user_name}: [Stiker yubordi {emoji}]")
        if direct_call or random.random() < 0.20:
            reply = generate_ai_reply(
                chat_id,
                f"{user_name} '{emoji}' ma'nosidagi stiker tashladi. Suhbatga moslab bitta qisqa gap yoz."
            )
            await message.reply(reply)
            chat_histories[chat_id].append(f"Bot: {reply}")
        return

    if message.animation or message.video:
        media_type = "GIF" if message.animation else "Video"
        chat_histories[chat_id].append(f"{user_name}: [{media_type} yubordi] {caption_or_text}")
        if direct_call or random.random() < 0.20:
            reply = generate_ai_reply(
                chat_id,
                f"{user_name} {media_type} tashladi (izohi: '{caption_or_text}'). Shunga mos qisqa izoh yoz."
            )
            await message.reply(reply)
            chat_histories[chat_id].append(f"Bot: {reply}")
        return

    if message.text:
        chat_histories[chat_id].append(f"{user_name}: {message.text}")
        if direct_call:
            reply = generate_ai_reply(chat_id, f"{user_name} senga murojaat qildi, tabiiy va qisqa javob ber.")
            await message.reply(reply)
            chat_histories[chat_id].append(f"Bot: {reply}")
        elif len(chat_histories[chat_id]) >= 5 and random.random() < 0.20:
            reply = generate_ai_reply(chat_id, "Suhbatga qo'shilib, mavzuga mos bitta qisqa va tabiiy hazil qil.")
            await message.answer(reply)
            chat_histories[chat_id].append(f"Bot: {reply}")

async def health_check(request):
    return web.Response(text="Bot 24/7 ishlayapti!")

async def start_web_server():
    app = web.Application()
    app.router.add_get("/", health_check)
    runner = web.AppRunner(app)
    await runner.setup()
    port = int(os.environ.get("PORT", 8080))
    site = web.TCPSite(runner, "0.0.0.0", port)
    await site.start()

async def main():
    await start_web_server()
    await dp.start_polling(bot)

if __name__ == "__main__":
    asyncio.run(main())

