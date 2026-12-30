import asyncio
import math
import os
import secrets
from io import BytesIO

from PIL import Image, ImageDraw
from telegram import (
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    InputMediaAnimation,
    InputMediaPhoto,
    Update,
)
from telegram.constants import ParseMode
from telegram.error import TelegramError
from telegram.ext import (
    Application,
    CallbackQueryHandler,
    CommandHandler,
    ContextTypes,
)


# Оформление карточки
WIDTH, HEIGHT = 400, 250
GOLD = "#F4C76B"
BRONZE = "#895222"
CREAM = "#FFE4A0"
FRAME_COUNT = 32
FRAME_MS = 60


def draw_coin(heads: bool) -> Image.Image:
    """Рисует орла или решку на прозрачном фоне."""
    coin = Image.new("RGBA", (144, 144))
    pen = ImageDraw.Draw(coin)

    for radius, color in [(71, BRONZE), (68, CREAM), (64, GOLD), (54, BRONZE), (52, GOLD)]:
        pen.ellipse((72 - radius, 72 - radius, 72 + radius, 72 + radius), fill=color)

    # Насечки по ободку
    for tick in range(48):
        angle = math.tau * tick / 48
        x, y = math.cos(angle), math.sin(angle)
        pen.line((72 + 57*x, 72 + 57*y, 72 + 61*x, 72 + 61*y), fill=BRONZE, width=2)

    if heads:
        # Орёл с расправленными крыльями
        pen.polygon([
            (32, 48), (53, 58), (62, 65), (67, 54), (75, 47),
            (86, 50), (94, 58), (82, 56), (79, 68), (92, 60),
            (112, 48), (103, 70), (90, 82), (79, 88), (84, 99),
            (73, 94), (60, 102), (65, 87), (51, 80), (40, 68),
        ], fill=BRONZE)
        pen.ellipse((76, 50, 79, 53), fill=CREAM)
    else:
        # Чеканная единица
        pen.polygon([
            (53, 60), (69, 46), (81, 46), (81, 90),
            (94, 90), (94, 98), (51, 98), (51, 90),
            (66, 90), (66, 62), (57, 68),
        ], fill=BRONZE)

    return coin


def make_art():
    background = Image.new("RGB", (WIDTH, HEIGHT), "#173E40")
    pen = ImageDraw.Draw(background)
    pen.rounded_rectangle((9, 9, 390, 240), radius=16, outline="#69877B")
    pen.rounded_rectangle((14, 14, 385, 235), radius=13, outline="#365B56")

    for x, y, size in [(62, 86, 5), (91, 167, 3), (322, 71, 4), (344, 155, 6)]:
        pen.polygon([
            (x, y-size), (x+1, y-1), (x+size, y), (x+1, y+1),
            (x, y+size), (x-1, y+1), (x-size, y), (x-1, y-1),
        ], fill="#B4BE9F")

    heads, tails = draw_coin(True), draw_coin(False)

    def frame(angle, lift):
        card = background.copy()
        draw = ImageDraw.Draw(card)
        shadow = round(52 - 18 * lift)
        draw.ellipse((200-shadow, 207, 200+shadow, 215), fill="#102F32")

        turn = math.cos(angle)
        width = max(5, round(144 * abs(turn)))
        face = heads if turn >= 0 else tails
        face = face.resize((width, 144), Image.Resampling.LANCZOS)
        x = (WIDTH - width) // 2
        y = 62 - round(37 * lift)

        draw.ellipse((x-4, y+2, x+width-2, y+144), fill=BRONZE)
        card.paste(face, (x, y), face)
        return card

    def png(image):
        buffer = BytesIO()
        image.save(buffer, format="PNG")
        return buffer.getvalue()

    frames = []
    for index in range(FRAME_COUNT):
        t = index / FRAME_COUNT
        frames.append(frame(3 * math.tau * t, math.sin(math.pi * t)))

    gif = BytesIO()
    frames[0].save(
        gif, format="GIF", save_all=True, append_images=frames[1:],
        duration=FRAME_MS, loop=0, disposal=2,
    )
    return png(frame(0, 0)), png(frame(math.pi, 0)), gif.getvalue()


HEADS, TAILS, SPIN = make_art()
active_cards = set()


def button(label):
    return InlineKeyboardMarkup([
        [InlineKeyboardButton(label, callback_data="flip")]
    ])


async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.effective_message.reply_photo(
        photo=HEADS,
        filename="coin.png",
        caption=(
            "🪙 <b>Орёл или решка?</b>\n\n"
            "Привет! Загадай сторону и нажми <b>«Подкинуть»</b>.\n"
            "Посмотрим, угадаешь ли ты!"
        ),
        parse_mode=ParseMode.HTML,
        reply_markup=button("🪙 Подкинуть"),
    )


async def flip(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    card = (query.message.chat.id, query.message.message_id)

    # Двойное нажатие не запускает второй бросок на той же карточке.
    if card in active_cards:
        await query.answer("Монетка ещё в воздухе!")
        return

    active_cards.add(card)
    try:
        await query.answer()
        await query.edit_message_media(
            media=InputMediaAnimation(
                media=SPIN,
                filename="spin.gif",
                caption="✨ Монетка в воздухе…",
            )
        )
        await asyncio.sleep(FRAME_COUNT * FRAME_MS / 1000)

        image, result = secrets.choice([
            (HEADS, "🦅 <b>Выпал орёл!</b>"),
            (TAILS, "🪙 <b>Выпала решка!</b>"),
        ])
        await query.edit_message_media(
            media=InputMediaPhoto(
                media=image,
                filename="result.png",
                caption=result,
                parse_mode=ParseMode.HTML,
            ),
            reply_markup=button("🪙 Ещё раз"),
        )
    except TelegramError:
        await query.message.reply_text(
            "Бросок прервался. Подкинем ещё раз?",
            reply_markup=button("🪙 Подкинуть"),
        )
    finally:
        active_cards.discard(card)


if __name__ == "__main__":
    token = os.getenv("BOT_TOKEN")
    if not token:
        raise SystemExit("Укажи токен бота в переменной BOT_TOKEN.")

    app = Application.builder().token(token).concurrent_updates(16).build()
    app.add_handler(CommandHandler("start", start))
    app.add_handler(CallbackQueryHandler(flip, pattern="^flip$"))
    app.run_polling()
