"""
Minimal Telegram bot - echoes user messages.
Also prints your Telegram user ID on first msg (save in .env as ALLOWED_USER_ID).
"""

import os
from dotenv import load_dotenv
from telegram import Update
from telegram.ext import Application, CommandHandler, MessageHandler, ContextTypes, filters

load_dotenv()
TOKEN = os.getenv("TELEGRAM_TOKEN")

if not TOKEN:
    raise RuntimeError("TELEGRAM_TOKEN missing in .env")


async def start(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    uid = update.effective_user.id
    await update.message.reply_text(
        f"Hi! Bot alive.\nYour Telegram user ID: {uid}\n"
        f"Put this in .env as ALLOWED_USER_ID for security."
    )


async def echo(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    uid = update.effective_user.id
    text = update.message.text
    print(f"[{uid}] {text}")
    await update.message.reply_text(f"You said: {text}")


def main():
    app = Application.builder().token(TOKEN).build()
    app.add_handler(CommandHandler("start", start))
    app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, echo))
    print("Bot running. Open Telegram, send /start to your bot.")
    app.run_polling()


if __name__ == "__main__":
    main()
