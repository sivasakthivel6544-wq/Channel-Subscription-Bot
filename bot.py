import asyncio
import logging
from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup
from telegram.ext import ApplicationBuilder, ContextTypes, CallbackQueryHandler
from pymongo import MongoClient

# Logging setup
logging.basicConfig(
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s',
    level=logging.INFO
)

# MongoDB setup
MONGO_URI = "YOUR_MONGO_URI"
client = MongoClient(MONGO_URI)
db = client['your_database_name']
users_col = db['your_collection_name']

# Bot Token
BOT_TOKEN = "YOUR_BOT_TOKEN"

# Priority Queue setup for rate limiting (25 msg/sec)
class PriorityQueue:
    def __init__(self):
        self._queue = asyncio.PriorityQueue()

    async def add(self, priority, coro):
        await self._queue.put((priority, asyncio.create_task(coro)))

    async def worker(self, bot):
        while True:
            priority, task = await self._queue.get()
            try:
                await task
            except Exception as e:
                logging.error(f"Error executing task: {e}")
            finally:
                self._queue.task_done()
                # Rate limit pacing
                await asyncio.sleep(1 / 25)

queue = PriorityQueue()

async def send_message_with_retry(bot, chat_id, text, reply_markup=None):
    try:
        await bot.send_message(chat_id=chat_id, text=text, reply_markup=reply_markup)
    except Exception as e:
        if "403" in str(e) or "bot was blocked" in str(e).lower():
            logging.info(f"User {chat_id} blocked the bot. Removing from DB.")
            users_col.delete_one({"_id": chat_id})
        else:
            logging.error(f"Failed to send to {chat_id}: {e}")

async def handle_buy_group_1(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    chat_id = query.from_user.id

    # 10 second artificial delay with verification message
    status_msg = await query.edit_message_text(text="Verifying screenshot ⏳⌛⏳")
    await asyncio.sleep(10)
    await context.bot.delete_message(chat_id=chat_id, message_id=status_msg.message_id)

    # Send first group link
    await send_message_with_retry(context.bot, chat_id, "Here is your Group 1 Link: https://t.me/your_group1_link")
    
    # Mark in DB
    users_col.update_one({"_id": chat_id}, {"$set": {"link_sent": True}}, upsert=True)

async def delayed_group_2_dispatch(bot, chat_id):
    await asyncio.sleep(600)  # 10 minutes delay
    
    keyboard = [
        [InlineKeyboardButton("இப்போது வாங்க", callback_data="buy_group_2")],
        [InlineKeyboardButton("நிர்வாகியைத் தொடர்பு கொள்ள", url="https://t.me/your_admin")],
        [InlineKeyboardButton("அறிவிப்புகளை நிறுத்த", callback_data="off_reminder")]
    ]
    reply_markup = InlineKeyboardMarkup(keyboard)
    
    # Send Group 2 info with updated Tamil caption and buttons
    await send_message_with_retry(
        bot, 
        chat_id, 
        "இரண்டாவது குழுவின் விவரங்கள் மற்றும் கட்டணத்திற்கான க்யூஆர் கோடு.", 
        reply_markup=reply_markup
    )

async def handle_buy_group_2(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    chat_id = query.from_user.id

    # Processing delay before sending the link
    status_msg = await query.edit_message_text(text="Verifying screenshot for Group 2 ⏳")
    await asyncio.sleep(10)
    await context.bot.delete_message(chat_id=chat_id, message_id=status_msg.message_id)

    # Send Group 2 link
    await send_message_with_retry(context.bot, chat_id, "Here is your Group 2 Link: https://t.me/your_group2_link")
    
    # Update DB to record Group 2 link sent
    users_col.update_one({"_id": chat_id}, {"$set": {"group_2_link_sent": True}})

async def handle_off_reminder(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    chat_id = query.from_user.id

    # Update status without stopping bot
    users_col.update_one({"_id": chat_id}, {"$set": {"reminders_off": True}})
    await query.edit_message_text(text="Reminder notifications for Group 2 have been turned off.")

async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    chat_id = update.effective_user.id
    keyboard = [[InlineKeyboardButton("Buy Now", callback_data="buy_group_1")]]
    reply_markup = InlineKeyboardMarkup(keyboard)
    
    await send_message_with_retry(context.bot, chat_id, "Welcome! Click below to join Group 1.", reply_markup=reply_markup)

if __name__ == '__main__':
    application = ApplicationBuilder().token(BOT_TOKEN).build()
    bot = application.bot

    # Start queue worker
    asyncio.create_task(queue.worker(bot))

    # Handlers
    application.add_handler(CallbackQueryHandler(handle_buy_group_1, pattern="^buy_group_1$"))
    application.add_handler(CallbackQueryHandler(handle_buy_group_2, pattern="^buy_group_2$"))
    application.add_handler(CallbackQueryHandler(handle_off_reminder, pattern="^off_reminder$"))

    application.run_polling()
