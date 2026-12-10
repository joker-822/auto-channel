import base64
from datetime import datetime
import html
import logging
import os
import random
from urllib.parse import unquote
from zoneinfo import ZoneInfo
import requests
from telegram import Bot, Update
from telegram.ext import ApplicationBuilder, CommandHandler, ContextTypes

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s - %(levelname)s - %(message)s",
)

# ပေးထားသော Token နှင့် ID (Railway Variables ထဲမှာလည်း ထည့်ထားနိုင်သည်)
BOT_TOKEN = os.environ.get(
    "BOT_TOKEN",
    "9239097787:AAHCsD47no7zlw_Av3W_GVagZSYbQDV6JsU",
)
CHANNEL_ID = os.environ.get("CHANNEL_ID", "8753276677")
ADMIN_USER_ID = int(os.environ.get("ADMIN_USER_ID", "8753276677"))

SUB_URL = "https://shadowmere.xyz/api/b64sub/"
INTERVAL_SECONDS = int(os.environ.get("INTERVAL_SECONDS", "21600"))  # ၆ နာရီခြား (စက္ကန့် ၂၁၆၀၀)
TZ = ZoneInfo("Asia/Yangon")  # မြန်မာစံတော်ချိန် (UTC+6:30)

MORNING_KEYWORDS = ("singapore", "sg", "🇸🇬")
AFTERNOON_KEYWORDS = ("japan", "jp", "🇯🇵")
BACKUP_KEYWORDS = (
    "us", "united states", "🇺🇸",
    "taiwan", "tw", "🇹🇼",
    "hong kong", "hk", "🇭🇰",
    "netherlands", "nl", "🇳🇱",
    "germany", "de", "🇩🇪",
)


def decode_ss_remark(ss_url: str) -> str:
    """ss:// link ထဲက #remark သို့မဟုတ် decoded part ထဲက စာသားကို ယူခြင်း"""
    parts = [ss_url.lower()]
    if "#" in ss_url:
        remark = unquote(ss_url.split("#", 1)[1]).lower()
        parts.append(remark)

    body = ss_url[5:].split("#", 1)[0]
    if "@" not in body:
        padded = body + "=" * ((4 - len(body) % 4) % 4)
        try:
            decoded_body = base64.urlsafe_b64decode(padded.encode("utf-8")).decode("utf-8", errors="ignore").lower()
            parts.append(decoded_body)
        except Exception:
            pass

    return " ".join(parts)


def match_keywords(key: str, keywords: tuple[str, ...]) -> bool:
    haystack = decode_ss_remark(key)
    short_codes = {"sg", "jp", "us", "tw", "hk", "nl", "de"}

    for kw in keywords:
        if kw in short_codes:
            cleaned = (
                haystack.replace("-", " ")
                .replace("_", " ")
                .replace("|", " ")
                .replace("/", " ")
                .replace("#", " ")
            )
            tokens = cleaned.split()
            if kw in tokens or f"[{kw}]" in haystack or f"({kw})" in haystack:
                return True
        else:
            if kw in haystack:
                return True
    return False


def get_period_label(now_mmt: datetime) -> tuple[str, str]:
    hour = now_mmt.hour
    if 0 <= hour < 12:
        return "morning", "🌅 မနက်ပိုင်း (Singapore ဦးစားပေး)"
    if 12 <= hour < 18:
        return "afternoon", "☀️ နေ့လည်ပိုင်း (Japan ဦးစားပေး)"
    return "evening", "🌙 ညပိုင်း"


def select_best_ss_key(keys: list[str], now_mmt: datetime) -> tuple[str | None, str]:
    if not keys:
        return None, "⚠️ Subscription ထဲမှာ ss:// key မတွေ့ပါ။"

    period, period_title = get_period_label(now_mmt)

    if period == "morning":
        sg_keys = [k for k in keys if match_keywords(k, MORNING_KEYWORDS)]
        if sg_keys:
            return sg_keys[0], f"{period_title} — Singapore တွေ့ရှိ"
        backup_keys = [k for k in keys if match_keywords(k, BACKUP_KEYWORDS)]
        if backup_keys:
            return backup_keys[0], f"{period_title} — Singapore မရှိ၍ အခြားသင့်တော်ရာ"
        return keys[0], f"{period_title} — Singapore မရှိ၍ ပထမဆုံး key"

    if period == "afternoon":
        jp_keys = [k for k in keys if match_keywords(k, AFTERNOON_KEYWORDS)]
        if jp_keys:
            return jp_keys[0], f"{period_title} — Japan တွေ့ရှိ"
        backup_keys = [k for k in keys if match_keywords(k, BACKUP_KEYWORDS)]
        if backup_keys:
            return backup_keys[0], f"{period_title} — Japan မရှိ၍ အခြားသင့်တော်ရာ"
        return keys[0], f"{period_title} — Japan မရှိ၍ ပထမဆုံး key"

    return random.choice(keys), f"{period_title} — ရွေးချယ်ထားသော key"


def fetch_ss_keys(url: str) -> list[str]:
    resp = requests.get(url, timeout=25)
    resp.raise_for_status()

    raw_b64 = resp.text.strip()
    padded = raw_b64 + "=" * ((4 - len(raw_b64) % 4) % 4)
    decoded = base64.b64decode(padded).decode("utf-8", errors="replace")

    keys = []
    seen = set()
    for line in decoded.splitlines():
        item = line.strip()
        if item.startswith("ss://") and item not in seen:
            seen.add(item)
            keys.append(item)
    return keys


async def post_scheduled_ss(bot: Bot) -> bool:
    if not CHANNEL_ID:
        raise ValueError("CHANNEL_ID is missing.")

    now_mmt = datetime.now(TZ)
    keys = fetch_ss_keys(SUB_URL)
    chosen_key, reason = select_best_ss_key(keys, now_mmt)

    if not chosen_key:
        await bot.send_message(
            chat_id=CHANNEL_ID,
            text=(
                f"⚠️ <b>{html.escape(now_mmt.strftime('%Y-%m-%d %I:%M %p MMT'))}</b>\n"
                "<code>ss://</code> key မတွေ့ရှိပါ။"
            ),
            parse_mode="HTML",
        )
        return False

    safe_key = html.escape(chosen_key)
    safe_reason = html.escape(reason)
    time_str = html.escape(now_mmt.strftime("%Y-%m-%d %I:%M %p MMT"))

    message_text = (
        f"🔐 <b>Auto SS Key (1 Key)</b>\n"
        f"🕒 {time_str}\n"
        f"📌 {safe_reason}\n\n"
        f"<code>{safe_key}</code>"
    )
    await bot.send_message(
        chat_id=CHANNEL_ID,
        text=message_text,
        parse_mode="HTML",
    )
    return True


async def scheduled_job(context: ContextTypes.DEFAULT_TYPE) -> None:
    try:
        posted = await post_scheduled_ss(context.bot)
        logging.info("Scheduled post status: %s", posted)
    except Exception as e:
        logging.error("Scheduled post failed: %s", e)


async def now_command(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not update.message or not update.effective_user:
        return

    if update.effective_user.id != ADMIN_USER_ID:
        await update.message.reply_text("⛔ ဒီ command ကို Admin သာ အသုံးပြုနိုင်ပါသည်။")
        return

    msg = await update.message.reply_text("⏳ လက်ရှိအချိန်အလိုက် ss:// key ရွေးပြီး တင်နေပါတယ်...")
    try:
        posted = await post_scheduled_ss(context.bot)
        if posted:
            await msg.edit_text("✅ <code>ss://</code> key တစ်ခု တင်ပြီးပါပြီ။", parse_mode="HTML")
        else:
            await msg.edit_text("⚠️ <code>ss://</code> key မတွေ့ပါ။", parse_mode="HTML")
    except Exception as e:
        await msg.edit_text(f"❌ Error: <code>{html.escape(str(e))}</code>", parse_mode="HTML")


async def status_command(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not update.message or not update.effective_user:
        return
    if update.effective_user.id != ADMIN_USER_ID:
        return

    now_mmt = datetime.now(TZ)
    _, period_label = get_period_label(now_mmt)
    await update.message.reply_text(
        f"🤖 <b>Bot Status: Active</b>\n"
        f"🕒 MMT: <code>{html.escape(now_mmt.strftime('%Y-%m-%d %I:%M:%S %p'))}</code>\n"
        f"📍 Mode: {html.escape(period_label)}\n"
        f"📢 Target ID: <code>{html.escape(str(CHANNEL_ID))}</code>\n"
        f"⏱ Interval: <code>{INTERVAL_SECONDS}s</code>",
        parse_mode="HTML",
    )


def main() -> None:
    app = ApplicationBuilder().token(BOT_TOKEN).build()
    app.add_handler(CommandHandler("now", now_command))
    app.add_handler(CommandHandler("status", status_command))

    app.job_queue.run_repeating(scheduled_job, interval=INTERVAL_SECONDS, first=10)

    logging.info("Bot started | CHANNEL_ID=%s | ADMIN_USER_ID=%s | INTERVAL=%s", CHANNEL_ID, ADMIN_USER_ID, INTERVAL_SECONDS)
    app.run_polling()


if __name__ == "__main__":
    main()
