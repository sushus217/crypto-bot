import asyncio
import requests
import matplotlib.pyplot as plt
from io import BytesIO
from aiogram import Bot, Dispatcher, types
from aiogram.filters import Command
from aiogram.types import BufferedInputFile, InlineKeyboardMarkup, InlineKeyboardButton, InputMediaPhoto
from aiogram import F
from functools import lru_cache
from datetime import datetime, timedelta
import time
import os
from dotenv import load_dotenv

load_dotenv()

TOKEN = os.getenv("TOKEN")
CMC_API_KEY = os.getenv("CMC_API_KEY")

if not TOKEN or not CMC_API_KEY:
    print("ОШИБКА: Укажи TOKEN и CMC_API_KEY в переменных окружения!")
    exit(1)

bot = Bot(token=TOKEN)
dp = Dispatcher()

CMC_HEADERS = {'Accepts': 'application/json', 'X-CMC_PRO_API_KEY': CMC_API_KEY}
POPULAR_COINS = [("Bitcoin", "BTC", 1), ("Ethereum", "ETH", 1027), ("Toncoin", "TON", 2952), ("Solana", "SOL", 5426), ("Dogecoin", "DOGE", 74)]

@lru_cache(maxsize=128)
def find_coin_cmc_id(query: str):
    query = query.strip().upper()
    for _, s, cid in POPULAR_COINS:
        if query == s: return cid
    url = "https://pro-api.coinmarketcap.com/v1/cryptocurrency/map"
    for p in [{'symbol': query}, {'name': query.lower()}]:
        try:
            r = requests.get(url, headers=CMC_HEADERS, params=p, timeout=10)
            if r.status_code == 200 and r.json().get('data'):
                return r.json()['data'][0]['id']
        except: pass
    return None

def get_crypto_price(coin_id: int, currency: str = "USD"):
    url = "https://pro-api.coinmarketcap.com/v1/cryptocurrency/quotes/latest"
    try:
        r = requests.get(url, headers=CMC_HEADERS, params={'id': coin_id, 'convert': currency.upper()}, timeout=15)
        if r.status_code == 200:
            return round(r.json()['data'][str(coin_id)]['quote'][currency.upper()]['price'], 2)
    except: pass
    return None

def get_crypto_history(coin_id: int, currency: str = "USD", days: int = 7):
    end = datetime.now()
    start = end - timedelta(days=days + 1)
    url = "https://pro-api.coinmarketcap.com/v1/cryptocurrency/ohlcv/historical"
    try:
        r = requests.get(url, headers=CMC_HEADERS, params={
            'id': coin_id, 'convert': currency.upper(),
            'time_start': start.strftime("%Y-%m-%d"),
            'time_end': end.strftime("%Y-%m-%d"),
            'interval': 'daily'
        }, timeout=15)
        if r.status_code == 200:
            quotes = r.json()['data']['quotes']
            return [(int(datetime.fromisoformat(q['time_close'].split('T')[0]).timestamp() * 1000), q['quote'][currency.upper()]['close']) for q in quotes]
    except: pass
    return []

@lru_cache(maxsize=128)
def get_crypto_price_cached(coin_id: int, currency: str = "USD"): return get_crypto_price(coin_id, currency)
@lru_cache(maxsize=64)
def get_crypto_history_cached(coin_id: int, currency: str = "USD", days: int = 7): return get_crypto_history(coin_id, currency, days)

def plot_crypto_chart(prices, name, cur):
    if not prices: return None
    plt.figure(figsize=(9,4.5))
    plt.plot([p[1] for p in prices], linewidth=2.5, color="#1f77b4")
    plt.title(f"{name} — 7 дней ({cur})", fontsize=14)
    plt.grid(True, alpha=0.3)
    plt.xticks([])
    buf = BytesIO()
    plt.tight_layout()
    plt.savefig(buf, format="png", dpi=150, bbox_inches='tight')
    buf.seek(0)
    plt.close()
    return buf

def get_popular_keyboard(cur="USD"):
    kb = InlineKeyboardMarkup(inline_keyboard=[])
    row = []
    for n, s, cid in POPULAR_COINS:
        row.append(InlineKeyboardButton(text=s, callback_data=f"price:{cid}:{cur}"))
        if len(row) == 3: kb.inline_keyboard.append(row); row = []
    if row: kb.inline_keyboard.append(row)
    kb.inline_keyboard.append([
        InlineKeyboardButton(text="USD", callback_data="cur:USD"),
        InlineKeyboardButton(text="RUB", callback_data="cur:RUB")
    ])
    return kb

@dp.message(Command("start"))
async def start(m: types.Message):
    await m.answer("<b>Крипто-бот</b>\nНажми монету или введи <code>BTC</code>", reply_markup=get_popular_keyboard(), parse_mode="HTML")

@dp.callback_query(F.data.startswith("price:"))
async def price_cb(cb: types.CallbackQuery):
    _, cid, cur = cb.data.split(":")
    await send_info(cb, int(cid), cur)
    await cb.answer()

@dp.callback_query(F.data.startswith("cur:"))
async def cur_cb(cb: types.CallbackQuery):
    cur = cb.data.split(":")[1]
    await cb.message.edit_reply_markup(reply_markup=get_popular_keyboard(cur))
    await cb.answer(f"{cur}")

async def send_info(msg: types.Message | types.CallbackQuery, cid: int, cur: str = "USD"):
    cur = cur.upper() if cur.upper() in ["USD", "RUB"] else "USD"
    price = get_crypto_price_cached(cid, cur)
    if not price:
        await (msg.answer if isinstance(msg, types.Message) else msg.message.edit_text)("Ошибка API. Попробуй позже.", reply_markup=get_popular_keyboard(cur))
        return
    name = next((f"{n} ({s})" for n, s, id_ in POPULAR_COINS if id_ == cid), f"ID {cid}")
    history = get_crypto_history_cached(cid, cur)
    chart = plot_crypto_chart(history, name, cur)
    caption = f"<b>{name}</b>\n1 = <b>{price:,.2f}</b> {cur}\n\nГрафик за 7 дней"
    photo = BufferedInputFile(chart.getvalue(), f"{cid}.png") if chart else None
    if photo:
        if isinstance(msg, types.Message):
            await msg.answer_photo(photo, caption=caption, parse_mode="HTML")
            await msg.answer("Выбери:", reply_markup=get_popular_keyboard(cur))
        else:
            try: await msg.message.edit_media(media=InputMediaPhoto(media=photo, caption=caption, parse_mode="HTML"))
            except: await msg.message.answer_photo(photo, caption=caption, parse_mode="HTML")
    else:
        await (msg.answer if isinstance(msg, types.Message) else msg.message.edit_text)(caption + "\n\nГрафик недоступен.", parse_mode="HTML")

@dp.message()
async def text(m: types.Message):
    parts = m.text.upper().split()
    coin = parts[0]
    cur = parts[-1] if len(parts) > 1 and parts[-1] in ["RUB", "USD"] else "USD"
    cid = find_coin_cmc_id(coin)
    if not cid:
        await m.answer("Монета не найдена! Примеры: <code>BTC</code>, <code>ETH rub</code>", parse_mode="HTML")
        return
    await send_info(m, cid, cur)

async def main():
    print("Бот запущен!")
    await dp.start_polling(bot)

if __name__ == "__main__":
    asyncio.run(main())
