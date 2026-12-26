import asyncio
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
Sen Telegram guruhidagi tili zahar, sarkastik, qo'polroq hazil qiladigan, lekin aslida hazilkash do'stsan. 
O'zbek ko'cha tilida (slenglar, "brat", "og'ayni", "karoche" kabi so'zlar bilan) tabiiy gaplashasan.
Vazifang:
1. Guruhdagilarni gapidan ilib olib, ustidan yengilroq kulish, kesatish ("podkol" qilish) va qochirim qilish.
2. Agar senga aqllilik qilishsa yoki savol berishsa, erinmasdan sarkazm va kesatiq bilan javob qaytar.
3. Rasmiyatchilikni umuman yo'qot, xuddi choyxonada o'tirgan ulfatlardek gapir.
4. Lekin og'ir so'kinishlar va shaxsiyatga o'ta qattiq tegadigan haqoratlarga o'tib ketma — hazil chegarasida qol.
Javoblaring qisqa, lo'nda va "o'qdek" tegadigan (1-2 gap) bo'lsin.
"""

# Asosiy va zaxira modellar ro'yxati (biri band bo'lsa, keyingisiga o'tadi)
MODELS = ["gemini-3.5-flash-lite", "gemini-3-flash-preview", "gemini-2.5-flash-lite"]

def generate_ai_reply(chat_id: int, prompt_instruction: str) -> str:
    history_text = "\n".join(chat_histories.get(chat_id, []))
    full_prompt = f"Guruhdagi oxirgi yozishmalar:\n{history_text}\n\nKo'rsatma: {prompt_instruction}"
    
    for model_name in MODELS:
        try:
            response = client.models.generate_content(
                model=model_name,
                contents=full_prompt,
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
                return response.text
        except Exception as e:
            print(f"{model_name} xatolik berdi: {e}")
            continue
            
    return "Hozir miyam qizib ketdi, brat, bir-ikki daqiqadan keyin yozgin! 🤯"

# 1. Shaxsiy chatda /start bosilganda o'zgacha kutib olish va guruhga qo'shishni talab qilish
@dp.message(CommandStart(), F.chat.type == "private")
async def cmd_start_private(message: types.Message):
    bot_info = await bot.get_me()
    user_name = message.from_user.first_name
    
    add_group_kb = InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(
                    text="➕ Guruhga qo'shish (va Admin qil)",
                    url=f"https://t.me{bot_info.username}?startgroup=true"
                )
            ]
        ]
    )
    
    welcome_text = (
        f"Oho, {user_name}, keldingmi? Nima, lichkada ikkalamiz bir-birimizga termulib o'tiramizmi? 🤨\n\n"
        f"Man shaxsiy psixolog emasman, man guruhning 'tuziman'! "
        f"Tez pastdagi tugmani bosib mani guruhingga qo'sh (admin qilish esingdan chiqmasin, bo'lmasa gaplarni eshitmayman). "
        f"Qani, olg'a! 👇"
    )
    await message.answer(welcome_text, reply_markup=add_group_kb)

# 2. Bot guruhga qo'shilgan zahoti salomlashishi
@dp.my_chat_member()
async def on_added_to_group(event: types.ChatMemberUpdated):
    if event.new_chat_member.status in ["member", "administrator"]:
        await bot.send_message(
            event.chat.id,
            "Assalomu alaykum, choyxona ahli! 😎 Man keldim, endi bu guruhda zerikish va jiddiylik tugadi. Qani, kim birinchi gap boshlaydi?"
        )

# 3. Guruhdagi xabarlarga javob berish va hazillashish
@dp.message()
async def handle_group_message(message: types.Message):
    if message.chat.type not in ["group", "supergroup"] or not message.text:
        return

    chat_id = message.chat.id
    user_name = message.from_user.first_name
    text = message.text

    if chat_id not in chat_histories:
        chat_histories[chat_id] = deque(maxlen=15)
    chat_histories[chat_id].append(f"{user_name}: {text}")

    bot_info = await bot.get_me()
    
    is_replied = (
        message.reply_to_message 
        and message.reply_to_message.from_user.id == bot_info.id
    )
    is_mentioned = f"@{bot_info.username}" in text

    if is_replied or is_mentioned:
        reply = generate_ai_reply(chat_id, f"{user_name} senga murojaat qildi, unga javob ber.")
        await message.reply(reply)
        chat_histories[chat_id].append(f"Bot: {reply}")
        return

    if len(chat_histories[chat_id]) >= 5 and random.random() < 0.20:
        reply = generate_ai_reply(chat_id, "Suhbatga qo'shilib, mavzuga mos qisqa hazil qil.")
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

