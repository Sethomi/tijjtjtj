import asyncio
import json
import logging
import os
import re
from pathlib import Path

from aiogram import Bot, Dispatcher, F
from aiogram.filters import Command
from aiogram.types import (
    Message, CallbackQuery,
    InlineKeyboardMarkup, InlineKeyboardButton,
    InlineQuery, InlineQueryResultArticle, InputTextMessageContent,
    LinkPreviewOptions,
    WebAppInfo,
)

BASE_DIR = Path(__file__).resolve().parent
try:
    from dotenv import load_dotenv
    load_dotenv(BASE_DIR / ".env")
except ImportError:
    pass

BOT_TOKEN = os.getenv("BOT_TOKEN")

if not BOT_TOKEN:
    raise RuntimeError("BOT_TOKEN is not set in environment variables")

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(name)s: %(message)s")
log = logging.getLogger("nft-market")

bot = Bot(token=BOT_TOKEN)
dp = Dispatcher()

SELLER_FILE = BASE_DIR / "sellers.json"
INITIAL_SELLER_IDS = {8672824652, 8667789136, 7679103254, 9017523748}

def _load_sellers() -> tuple[set[int], set[str]]:
    ids = set(INITIAL_SELLER_IDS)
    usernames: set[str] = set()
    if SELLER_FILE.exists():
        try:
            data = json.loads(SELLER_FILE.read_text(encoding="utf-8"))
            if isinstance(data, dict):
                ids.update(int(x) for x in data.get("ids", []))
                usernames.update(str(x).lstrip("@").lower() for x in data.get("usernames", []))
            elif isinstance(data, list):
                for item in data:
                    s = str(item).strip()
                    if s.isdigit():
                        ids.add(int(s))
                    else:
                        usernames.add(s.lstrip("@").lower())
        except Exception:
            log.exception("Failed to read sellers.json")
    return ids, usernames

def _save_sellers() -> None:
    try:
        SELLER_FILE.write_text(
            json.dumps(
                {"ids": list(SELLER_IDS), "usernames": list(SELLER_USERNAMES)},
                ensure_ascii=False,
                indent=2,
            ),
            encoding="utf-8",
        )
    except Exception:
        log.exception("Failed to save sellers.json")

SELLER_IDS, SELLER_USERNAMES = _load_sellers()

def is_registered_seller(user_id: int, username: str | None = None) -> bool:
    if user_id in SELLER_IDS:
        return True
    if username and username.lower().lstrip("@") in SELLER_USERNAMES:
        SELLER_IDS.add(user_id)
        _save_sellers()
        return True
    return False

LANG_TEXTS = {
    "en": {
        "offer_header": "🎁 <b>TRANSIT · NFT OFFER</b>",
        "label_buyer": "Buyer",
        "label_valid": "Offer valid",
        "expires_value": "5h 59m",
        "offer_footer": "Accept to transfer the gift to the buyer on Transit.",
        "btn_reject": "Reject",
        "btn_accept": "Accept",
        "send_nft": "Send NFT",
        "result_stars_title": "Transit · offer in Stars",
        "result_gram_title": "Transit · offer in GRAM",
        "result_description": "{price} {currency}",
        "bad_format_title": "Invalid format",
        "bad_format_description": "https://t.me/nft/... <price> [ru|en]",
        "bad_format_message": "Invalid offer format.",
        "no_username_title": "No username",
        "no_username_description": "Set a username in your Telegram settings to send offers.",
        "no_username_message": "Set a username in your Telegram settings to send offers.",
        "not_registered_title": "NFT seller program",
        "not_registered_text": "Sorry, you are not registered in our NFT seller program.",
        "accept_ok": (
            "Offer for {nft_name} accepted.\n\n"
            "Send the NFT to @{sender} to close the deal on Transit.\n"
            "Offer amount: {price} {currency}"
        ),
        "reject_ok": "You declined the offer.\n\nThe deal has been cancelled on Transit. Nothing was charged.",
        "invalid_data": "Invalid offer data.",
        "invalid_price": "Invalid offer price.",
        "edit_failed": "Couldn't update the offer buttons. Please try again.",
        "not_found": "Couldn't find the offer message.",
    },
    "ru": {
        "offer_header": "🎁 <b>TRANSIT · ОФФЕР NFT</b>",
        "label_buyer": "Покупатель",
        "label_valid": "Оффер действителен",
        "expires_value": "5 ч 59 мин",
        "offer_footer": "Примите оффер, чтобы передать подарок покупателю на Transit.",
        "btn_reject": "Отклонить",
        "btn_accept": "Принять",
        "send_nft": "Передать NFT",
        "result_stars_title": "Transit · оффер за звёзды",
        "result_gram_title": "Transit · оффер за GRAM",
        "result_description": "{price} {currency}",
        "bad_format_title": "Неверный формат",
        "bad_format_description": "https://t.me/nft/... <цена> [ru|en]",
        "bad_format_message": "Ошибка формата оффера.",
        "no_username_title": "Нет username",
        "no_username_description": "Задайте username в настройках Telegram, чтобы отправлять офферы.",
        "no_username_message": "Задайте username в настройках Telegram, чтобы отправлять офферы.",
        "not_registered_title": "Программа продавцов NFT",
        "not_registered_text": "К сожалению, вы не зарегистрированы в нашей программе продавцов NFT.",
        "accept_ok": (
            "Оффер на {nft_name} принят.\n\n"
            "Передайте NFT пользователю @{sender}, чтобы закрыть сделку на Transit.\n"
            "Сумма оффера: {price} {currency}"
        ),
        "reject_ok": "Вы отклонили оффер.\n\nСделка на Transit отменена. Списаний не было.",
        "invalid_data": "Некорректные данные оффера.",
        "invalid_price": "Некорректная цена оффера.",
        "edit_failed": "Не удалось обновить кнопки оффера. Попробуйте ещё раз.",
        "not_found": "Не удалось найти сообщение с оффером.",
    },
}

def format_amount(value: str | int | float) -> str:
    number = float(value)
    if number.is_integer():
        return f"{int(number):,}".replace(",", " ")
    return f"{number:,.2f}".rstrip("0").rstrip(".").replace(",", " ")

def detect_lang(text: str) -> str:
    match = re.search(r"\b(ru|en)\b\s*$", text, re.IGNORECASE)
    return match.group(1).lower() if match else "en"

BALANCE_FILE = BASE_DIR / "user_balances.json"

def _load_balances() -> dict[int, int]:
    if BALANCE_FILE.exists():
        try:
            raw = json.loads(BALANCE_FILE.read_text(encoding="utf-8"))
            return {int(k): int(v) for k, v in raw.items()}
        except Exception:
            log.exception("Failed to read balances")
    return {}

def _save_balances() -> None:
    try:
        BALANCE_FILE.write_text(
            json.dumps({str(k): v for k, v in user_balances.items()}, ensure_ascii=False),
            encoding="utf-8",
        )
    except Exception:
        log.exception("Failed to save balances")

user_balances: dict[int, int] = _load_balances()

def get_balance(user_id: int) -> int:
    return user_balances.get(user_id, 0)

def add_balance(user_id: int, amount: int) -> None:
    user_balances[user_id] = get_balance(user_id) + amount
    _save_balances()

COMMUNITY_URL = "https://t.me/Transit_Space"

def get_start_keyboard() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=[[
        InlineKeyboardButton(text="Join the community", url=COMMUNITY_URL),
    ]])

@dp.message(Command("start"))
async def cmd_start(message: Message) -> None:
    await message.answer(
        "Welcome to Transit — the place to discover, trade, and collect unique digital gifts in our marketplace. Come start exploring! ",
        reply_markup=get_start_keyboard(),
    )

@dp.message(lambda msg: bool(msg.text and msg.text.split()[0].lower() in {".auth", "/auth", ".add", "/add"}))
async def cmd_auth_seller(message: Message) -> None:
    sender_id = message.from_user.id
    sender_username = message.from_user.username
    if not is_registered_seller(sender_id, sender_username):
        await message.answer("This command is available to registered NFT sellers only.")
        return

    parts = (message.text or "").split()
    if len(parts) != 2:
        await message.answer("Format: .auth <ID or @username>\nExamples:\n.auth 123456789\n.auth @username")
        return

    target = parts[1].strip()

    if target.isdigit():
        new_id = int(target)
        if new_id == sender_id:
            await message.answer("You are already registered in the seller program.")
            return
        if new_id in SELLER_IDS:
            await message.answer(f"✅ User with ID {new_id} is already registered.")
            return
        SELLER_IDS.add(new_id)
        _save_sellers()
        total = len(SELLER_IDS) + len(SELLER_USERNAMES)
        await message.answer(
            f"✅ User with ID {new_id} has been registered in the NFT seller program.\nTotal sellers: {total}"
        )
        return

    clean_username = target.lstrip("@").lower()
    if not clean_username:
        await message.answer("❌ Please provide a valid username or ID.")
        return

    if sender_username and clean_username == sender_username.lower():
        await message.answer("You are already registered in the seller program.")
        return

    if clean_username in SELLER_USERNAMES:
        await message.answer(f"✅ @{clean_username} is already registered.")
        return

    resolved_id: int | None = None
    try:
        chat = await bot.get_chat(f"@{clean_username}")
        resolved_id = chat.id
    except Exception:
        pass

    SELLER_USERNAMES.add(clean_username)
    if resolved_id:
        SELLER_IDS.add(resolved_id)
    _save_sellers()

    total = len(SELLER_IDS) + len(SELLER_USERNAMES)
    if resolved_id:
        await message.answer(
            f"✅ @{clean_username} (ID: {resolved_id}) has been registered in the NFT seller program.\nTotal sellers: {total}"
        )
    else:
        await message.answer(
            f"✅ @{clean_username} has been registered in the NFT seller program.\nTotal sellers: {total}"
        )

@dp.message(lambda msg: bool(msg.text and msg.text.split()[0].lower() in {".sellers", "/sellers"}))
async def cmd_sellers(message: Message) -> None:
    if not is_registered_seller(message.from_user.id, message.from_user.username):
        await message.answer("This command is available to registered NFT sellers only.")
        return

    lines = []
    idx = 1
    for sid in sorted(SELLER_IDS):
        lines.append(f"{idx}. ID: {sid}")
        idx += 1
    for uname in sorted(SELLER_USERNAMES):
        lines.append(f"{idx}. @{uname}")
        idx += 1

    total = len(lines)
    await message.answer(f"👥 Registered sellers ({total}):\n" + "\n".join(lines))

async def edit_callback_message_markup(call: CallbackQuery, reply_markup: InlineKeyboardMarkup | None) -> bool:
    if call.inline_message_id:
        await bot.edit_message_reply_markup(inline_message_id=call.inline_message_id, reply_markup=reply_markup)
        return True
    if call.message is not None:
        await bot.edit_message_reply_markup(
            chat_id=call.message.chat.id, message_id=call.message.message_id, reply_markup=reply_markup
        )
        return True
    return False

def build_offer_text(lang: str, nft_link: str, nft_name: str, sender_username: str, price: str, currency: str) -> str:
    t = LANG_TEXTS[lang]
    return (
        f"{t['offer_header']}\n\n"
        f"<b>{format_amount(price)} {currency}</b> — <a href='{nft_link}'>{nft_name}</a>\n\n"
        f"<blockquote><b>{t['label_buyer']}</b> @{sender_username}\n"
        f"<b>{t['label_valid']}</b> {t['expires_value']}</blockquote>\n\n"
        f"<i>{t['offer_footer']}</i>"
    )

def build_offer_keyboard(lang: str, prefix: str, price: str, nft_name: str, sender_username: str) -> InlineKeyboardMarkup:
    t = LANG_TEXTS[lang]
    return InlineKeyboardMarkup(inline_keyboard=[[
        InlineKeyboardButton(text=t["btn_reject"], callback_data=f"{prefix}reject|{lang}"),
        InlineKeyboardButton(
            text=t["btn_accept"],
            callback_data=f"{prefix}accept|{price}|{nft_name}|{sender_username}|{lang}",
        ),
    ]])

@dp.inline_query()
async def handle_inline_query(inline_query: InlineQuery) -> None:
    query_text = inline_query.query.strip()
    # Tolerate a leading bot mention, e.g. "@go_transit_bot https://t.me/nft/... 1313 ru"
    query_text = re.sub(r"^@\w+\s+", "", query_text)
    lang = detect_lang(query_text)
    t = LANG_TEXTS[lang]
    if not query_text:
        await inline_query.answer([], cache_time=1, is_personal=True)
        return
    if not is_registered_seller(inline_query.from_user.id, inline_query.from_user.username):
        await inline_query.answer([InlineQueryResultArticle(
            id="not_registered", title=t["not_registered_title"], description=t["not_registered_text"],
            input_message_content=InputTextMessageContent(message_text=t["not_registered_text"]),
        )], cache_time=1, is_personal=True)
        return
    match = re.search(r"(https://t\.me/nft/\S+)\s+([\d.]+)(?:\s+(?:ru|en))?\s*$", query_text, re.IGNORECASE)
    if not match:
        await inline_query.answer([InlineQueryResultArticle(
            id="error", title=t["bad_format_title"], description=t["bad_format_description"],
            input_message_content=InputTextMessageContent(message_text=t["bad_format_message"]),
        )], cache_time=1, is_personal=True)
        return
    nft_link = match.group(1)
    price_str = match.group(2)
    nft_name = nft_link.split("/")[-1].replace("-", " #")
    sender_username = inline_query.from_user.username
    if not sender_username:
        await inline_query.answer([InlineQueryResultArticle(
            id="no_username", title=t["no_username_title"],
            description=t["no_username_description"],
            input_message_content=InputTextMessageContent(
                message_text=t["no_username_message"]
            ),
        )], cache_time=1, is_personal=True)
        return

    results: list[InlineQueryResultArticle] = []
    try:
        stars_price = int(float(price_str))
        stars_offer_text = build_offer_text(lang, nft_link, nft_name, sender_username, str(stars_price), "⭐")
        stars_keyboard = build_offer_keyboard(lang, "", str(stars_price), nft_name, sender_username)
        results.append(InlineQueryResultArticle(
            id="offer_stars", title=t["result_stars_title"],
            description=t["result_description"].format(price=format_amount(stars_price), currency="⭐"),
            input_message_content=InputTextMessageContent(
                message_text=stars_offer_text, parse_mode="HTML",
                link_preview_options=LinkPreviewOptions(url=nft_link, show_above_text=True),
            ),
            reply_markup=stars_keyboard,
        ))
    except ValueError:
        pass

    gram_offer_text = build_offer_text(lang, nft_link, nft_name, sender_username, price_str, "GRAM")
    gram_keyboard = build_offer_keyboard(lang, "g", price_str, nft_name, sender_username)
    results.append(InlineQueryResultArticle(
        id="offer_gram", title=t["result_gram_title"],
        description=t["result_description"].format(price=format_amount(price_str), currency="GRAM"),
        input_message_content=InputTextMessageContent(
            message_text=gram_offer_text, parse_mode="HTML",
            link_preview_options=LinkPreviewOptions(url=nft_link, show_above_text=True),
        ),
        reply_markup=gram_keyboard,
    ))
    await inline_query.answer(results, cache_time=1, is_personal=True)

@dp.callback_query(F.data.startswith("accept|"))
async def handle_accept_offer(call: CallbackQuery) -> None:
    parts = (call.data or "").split("|", 4)
    if len(parts) != 5:
        await call.answer(LANG_TEXTS["en"]["invalid_data"], show_alert=True)
        return
    _, price, nft_name, sender_username, lang = parts
    t = LANG_TEXTS.get(lang, LANG_TEXTS["en"])
    try:
        price_int = int(float(price))
    except ValueError:
        await call.answer(t["invalid_price"], show_alert=True)
        return
    add_balance(call.from_user.id, price_int)
    # Hand the NFT over to the author of the offer
    transfer_keyboard = InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text=t["send_nft"], url=f"tg://send_gift?to=@{sender_username}")]
    ])
    try:
        edited = await edit_callback_message_markup(call, transfer_keyboard)
    except Exception:
        log.exception("Failed to update the accepted offer keyboard")
        await call.answer(t["edit_failed"], show_alert=True)
        return
    if not edited:
        await call.answer(t["not_found"], show_alert=True)
        return
    await call.answer(
        t["accept_ok"].format(
            nft_name=nft_name, sender=sender_username, price=format_amount(price_int), currency="⭐"
        ),
        show_alert=True,
    )

@dp.callback_query(F.data.startswith("reject|"))
async def handle_reject_offer(call: CallbackQuery) -> None:
    _, _, lang = (call.data or "").partition("|")
    t = LANG_TEXTS.get(lang, LANG_TEXTS["en"])
    try:
        edited = await edit_callback_message_markup(call, None)
    except Exception:
        log.exception("Failed to remove the declined offer buttons")
        await call.answer(t["edit_failed"], show_alert=True)
        return
    if not edited:
        await call.answer(t["not_found"], show_alert=True)
        return
    await call.answer(t["reject_ok"], show_alert=True)

@dp.callback_query(F.data.startswith("gaccept|"))
async def handle_gram_accept_offer(call: CallbackQuery) -> None:
    parts = (call.data or "").split("|", 4)
    if len(parts) != 5:
        await call.answer(LANG_TEXTS["en"]["invalid_data"], show_alert=True)
        return
    _, price, nft_name, sender_username, lang = parts
    t = LANG_TEXTS.get(lang, LANG_TEXTS["en"])
    # Hand the NFT over to the author of the offer
    transfer_keyboard = InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text=t["send_nft"], url=f"tg://send_gift?to=@{sender_username}")]
    ])
    try:
        edited = await edit_callback_message_markup(call, transfer_keyboard)
    except Exception:
        log.exception("Failed to update the accepted GRAM offer keyboard")
        await call.answer(t["edit_failed"], show_alert=True)
        return
    if not edited:
        await call.answer(t["not_found"], show_alert=True)
        return
    await call.answer(
        t["accept_ok"].format(
            nft_name=nft_name, sender=sender_username, price=format_amount(price), currency="GRAM"
        ),
        show_alert=True,
    )

@dp.callback_query(F.data.startswith("greject|"))
async def handle_gram_reject_offer(call: CallbackQuery) -> None:
    _, _, lang = (call.data or "").partition("|")
    t = LANG_TEXTS.get(lang, LANG_TEXTS["en"])
    try:
        edited = await edit_callback_message_markup(call, None)
    except Exception:
        log.exception("Failed to remove the declined GRAM offer buttons")
        await call.answer(t["edit_failed"], show_alert=True)
        return
    if not edited:
        await call.answer(t["not_found"], show_alert=True)
        return
    await call.answer(t["reject_ok"], show_alert=True)

async def main() -> None:
    log.info("Starting bot...")
    await bot.delete_webhook(drop_pending_updates=True)
    await dp.start_polling(bot)

if __name__ == "__main__":
    try:
        asyncio.run(main())
    except (KeyboardInterrupt, SystemExit):
        pass
