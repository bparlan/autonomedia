import logging
import os

from dotenv import load_dotenv
from telegram import Update
from telegram.ext import ApplicationBuilder, CommandHandler, ContextTypes

from src.autonomedia.core.database import get_pool

load_dotenv()
logger = logging.getLogger("telegram_bot")


async def pause_platform(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not update.message:
        return
    if not context.args:
        await update.message.reply_text("Usage: /pause <platform>")
        return

    platform = context.args[0].lower()
    pool = get_pool()
    cursor = pool.execute(
        "SELECT 1 FROM platform_health WHERE platform_name = ?", (platform,)
    )
    exists = cursor.fetchone()
    if not exists:
        await update.message.reply_text(f"Platform {platform} not found.")
        return

    pool.execute(
        "UPDATE platform_health SET status = 'halted' WHERE platform_name = ?",
        (platform,),
    )
    pool.commit()
    await update.message.reply_text(
        f"🛑 Platform {platform} has been HALTED. Manual resume required."
    )


async def resume_platform(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not update.message:
        return
    if not context.args:
        await update.message.reply_text("Usage: /resume <platform>")
        return

    platform = context.args[0].lower()
    pool = get_pool()
    pool.execute(
        "UPDATE platform_health SET status = 'healthy' WHERE platform_name = ?",
        (platform,),
    )
    pool.commit()
    await update.message.reply_text(f"✅ Platform {platform} is now active.")


class TelegramNotifier:
    def __init__(self):
        self.token = os.getenv("TELEGRAM_BOT_TOKEN")
        self.chat_id = os.getenv("TELEGRAM_CHAT_ID")
        self.application = None
        if self.token:
            self.application = ApplicationBuilder().token(self.token).build()
            self.application.add_handler(CommandHandler("pause", pause_platform))
            self.application.add_handler(CommandHandler("resume", resume_platform))

    def run(self):
        """Starts the bot using the high-level run_polling."""
        if not self.application:
            return
        logger.info("Starting Telegram bot.")
        self.application.run_polling()

    async def notify(self, message: str):
        if not self.application or not self.chat_id:
            logger.warning("Telegram not configured, skipping notification.")
            return

        try:
            await self.application.bot.send_message(
                chat_id=self.chat_id,
                text=f"🤖 *Autonomedia Alert*\n\n{message}",
                parse_mode="Markdown",
            )
        except Exception as e:
            logger.error(f"Telegram notification failed: {e}")


notifier = TelegramNotifier()
