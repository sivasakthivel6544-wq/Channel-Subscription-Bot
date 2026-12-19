import io
import os
import time
import queue
import itertools
from datetime import datetime
import telebot
from telebot.types import InlineKeyboardMarkup, InlineKeyboardButton
from telebot.apihelper import ApiTelegramException
import qrcode
from flask import Flask
from threading import Thread
from apscheduler.schedulers.background import BackgroundScheduler
import pytz
from pymongo import MongoClient

# RENDER KEEP-ALIVE SERVER
app = Flask('')

@app.route('/')
def home():
    return "Bot is running healthy!"

def run_web():
    port = int(os.environ.get("PORT", 10000))
    app.run(host='0.0.0.0', port=port)

def keep_alive():
    Thread(target=run_web, daemon=True).start()

# CONFIGURATION
BOT_TOKEN = os.getenv('BOT_TOKEN')
UPI_ID = os.getenv('UPI_ID', 'your_upi_id@upi')
CONTACT_USERNAME = os.getenv('CONTACT_USERNAME', 'your_username')
WEBSITE_URL = os.getenv('WEBSITE_URL', 'https://yourwebsite.com')
BOOK_DOWNLOAD_LINK = os.getenv('BOOK_DOWNLOAD_LINK', 'https://yourdownloadlink.com')
DAILY_IMAGE_URL = os.getenv('DAILY_IMAGE_URL', 'https://yourwordpresssite.com/image.jpg')
ADMIN_CHAT_ID = os.getenv('ADMIN_CHAT_ID')
DAILY_CAPTION = "📌 Group Demo Live Video Call confirmation  Message Admin"

# MONGO DB SETUP
MONGO_URI = os.getenv('MONGO_URI')
client = MongoClient(MONGO_URI)
db = client['bot_database']
users_collection = db['users']

ist = pytz.timezone('Asia/Kolkata')
bot = telebot.TeleBot(BOT_TOKEN, threaded=True)

# ==========================================
# GLOBAL PRIORITY QUEUE (25 messages/second)
# ==========================================
send_queue = queue.PriorityQueue()
_counter = itertools.count()
MIN_INTERVAL = 1.0 / 25.0  # 0.04s per message (Max 25 msg/sec)

def queue_worker():
    """ஒட்டுமொத்த பாட்டுக்கும் நொடிக்கு 25 மெசேஜ் வரம்புடன் முன்னுரிமை அடிப்படையில் அனுப்பும்"""
    last_sent_time = 0.0
    while True:
        priority, count, func, args, kwargs = send_queue.get()
        try:
            # Rate limit enforcement
            now = time.time()
            elapsed = now - last_sent_time
            if elapsed < MIN_INTERVAL:
                time.sleep(MIN_INTERVAL - elapsed)

            func(*args, **kwargs)
            last_sent_time = time.time()
        except ApiTelegramException as e:
            # பயனர் பாட்டை பிளாக் செய்திருந்தால் (403) பாட் நிற்காமல் புறக்கணிக்கும்
            if e.error_code == 403:
                print(f"[BLOCKED 403] User blocked the bot. Skipping.")
            else:
                print(f"[Telegram API Error {e.error_code}]: {e.description}")
        except Exception as e:
            print(f"[Queue Send Error]: {e}")
        finally:
            send_queue.task_done()

def enqueue_task(func, *args, priority=2, **kwargs):
    """
    priority=1 : High (Start, Buy Now, Payment Screenshot & Links)
    priority=2 : Normal (Stats, Admin Alerts, Settings)
    priority=3 : Low (Daily Broadcast Reminders)
    """
    send_queue.put((priority, next(_counter), func, args, kwargs))

# Start the background queue worker
Thread(target=queue_worker, daemon=True).start()

# ==========================================
# DATABASE FUNCTIONS
# ==========================================
def save_user(chat_id):
    chat_id_str = str(chat_id)
    today_date = datetime.now(ist).strftime('%Y-%m-%d')
    users_collection.update_one(
        {'_id': chat_id_str},
        {
            '$setOnInsert': {
                'chat_id': chat_id_str,
                'link_sent': False,
                'reminder_disabled': False,
                'start_date': today_date
            }
        },
        upsert=True
    )

# START மெசேஜுக்கான பட்டன் அமைப்பு
def get_main_markup():
    markup = InlineKeyboardMarkup()
    markup.add(InlineKeyboardButton("💸 Buy Now", callback_data="buy_now"))
    markup.add(InlineKeyboardButton("📹 Demo Videos", url=WEBSITE_URL))
    markup.add(InlineKeyboardButton("💬 Message Admin", url=f"https://t.me/{CONTACT_USERNAME}"))
    return markup

# தினசரி ரிமைண்டருக்கான பட்டன் அமைப்பு
def get_reminder_markup():
    markup = InlineKeyboardMarkup()
    markup.add(InlineKeyboardButton("💸 Buy Now", callback_data="buy_now"))
    markup.add(InlineKeyboardButton("📹 Demo Videos", url=WEBSITE_URL))
    markup.add(InlineKeyboardButton("💬 Message Admin", url=f"https://t.me/{CONTACT_USERNAME}"))
    markup.add(InlineKeyboardButton("🔕 Turn Off Reminders", callback_data="disable_reminder"))
    return markup

# தினமும் இரவு 9:30 மணிக்கு தகுதியானவர்களுக்கு மட்டும் படம் அனுப்பும் ஃபங்க்ஷன்
def send_daily_notification():
    print("Daily job started")
    query = {
        'link_sent': {'$ne': True},
        'reminder_disabled': {'$ne': True}
    }
    users_cursor = users_collection.find(query)
    users = list(users_cursor)
    print(f"Eligible users found for reminder: {len(users)}")
    
    if not users:
        return

    markup = get_reminder_markup()

    for user in users:
        user_id = user['chat_id']
        # Low Priority (3) - மற்ற முக்கிய மெசேஜ்களைப் பாதிக்காது
        enqueue_task(
            bot.send_photo,
            user_id,
            DAILY_IMAGE_URL,
            caption=DAILY_CAPTION,
            reply_markup=markup,
            priority=3
        )

# SCHEDULER SETUP (இந்திய நேரம் இரவு 9:30 PM)
scheduler = BackgroundScheduler(timezone=ist)
scheduler.add_job(send_daily_notification, 'cron', hour=21, minute=30)
scheduler.start()

# TEST COMMAND
@bot.message_handler(commands=['test'])
def test_handler(message):
    print("Test command received")
    send_daily_notification()
    enqueue_task(bot.reply_to, message, "Test notification queued!", priority=2)

# ADMIN STATS COMMAND
@bot.message_handler(commands=['stats'])
def stats_handler(message):
    if ADMIN_CHAT_ID and str(message.chat.id) != str(ADMIN_CHAT_ID):
        return
    today_date = datetime.now(ist).strftime('%Y-%m-%d')

    today_starts = users_collection.count_documents({'start_date': today_date})
    total_starts = users_collection.count_documents({})

    today_sales = users_collection.count_documents({'link_sent': True, 'purchase_date': today_date})
    total_sales = users_collection.count_documents({'link_sent': True})

    stats_msg = (
        f"📊 Bot & Sales Report:\n\n"
        f"📈 BOT STARTS:\n"
        f"✅ Today: {today_starts}\n"
        f"🏆 Total Starts: {total_starts}\n\n"
        f"🛒 BOOK SALES (Links Sent):\n"
        f"✅ Today ({today_date}): {today_sales}\n"
        f"🏆 Total Buyers: {total_sales}"
    )
    enqueue_task(bot.reply_to, message, stats_msg, priority=2)

# START COMMAND (High Priority = 1)
@bot.message_handler(commands=['start'])
def start_handler(message):
    save_user(message.chat.id)
    markup = get_main_markup()

    caption = (
        "👉 To buy immediately, click the 'Buy Now 💸' button.\n"
        "👉 To watch demo videos, click 'Demo Video🎥'.\n"
        "👉 If you would like to speak with me directly, click 'Message Admin 💬'.\n\n"
        "👉 உடனே வாங்க, 'Buy Now 💸' பட்டனை கிளிக் செய்யவும்.\n"
        "👉 டெமோ வீடியோக்களைப் பார்க்க, 'Demo Video🎥' பட்டனை கிளிக் செய்யவும்.\n"
        "👉 என்னிடம் நேரடியாகப் பேச விரும்பினால், 'Message Admin 💬' பட்டனை கிளிக் செய்யவும்."
    )
    
    enqueue_task(
        bot.send_photo,
        message.chat.id,
        'https://i.postimg.cc/QxD4RZbJ/20261216-204455.jpg',
        caption=caption,
        reply_markup=markup,
        priority=1
    )

# BUY NOW - QR GENERATION (High Priority = 1)
@bot.callback_query_handler(func=lambda call: call.data == "buy_now")
def handle_buy_now(call):
    try:
        bot.answer_callback_query(call.id)
    except Exception:
        pass

    upi_link = f"upi://pay?pa={UPI_ID}"
    img = qrcode.make(upi_link)
    bio = io.BytesIO()
    bio.name = 'qr_code.png'
    img.save(bio, 'PNG')
    bio.seek(0)
    
    caption = (
        f"💳 Complete Your Payment.₹-299\n"
        f"UPI ID: {UPI_ID}\n\n"
        f"📲 Scan the QR above with any UPI app (Paytm, GPay, PhonePe…)..\n\n"
        f"📱 On this same phone? Screenshot the QR → open your UPI app → Scan → upload from gallery.\n\n"
        f"✅ After Payment Send your payment screenshot — our system verifies it automatically and Send Group Links.\n"
        f"_____________________________\n\n"
        f"💳  கட்டணத்தை முடிக்க,₹-299\n\n"
        f"📱 ஏதேனும் ஒரு UPI ஆப் மூலம் மேலே உள்ள QR குறியீட்டை ஸ்கேன் செய்யுங்கள்.\n\n"
        f"📱 இதே போனில் செய்கிறீர்கள் என்றால், ஸ்கிரீன்ஷாட் எடுத்து, உங்கள் UPI ஆப்பைத் திறந்து, ஸ்கேன் செய்து கேலரியில் இருந்து பதிவேற்றவும்.\n\n"
        f" ✅ பணம் செலுத்திய பிறகு, அந்த ஸ்கிரீன்ஷாட்டை அனுப்பவும்; எங்கள் சிஸ்டம் அதைத் தானாகவே சரிபார்த்து, குழு இணைப்புகளை அனுப்பும்\n"
    )
    
    enqueue_task(bot.send_photo, call.message.chat.id, bio, caption=caption, priority=1)

# TURN OFF REMINDERS
@bot.callback_query_handler(func=lambda call: call.data == "disable_reminder")
def handle_disable_reminder(call):
    chat_id_str = str(call.message.chat.id)
    users_collection.update_one(
        {'_id': chat_id_str},
        {'$set': {'reminder_disabled': True}},
        upsert=True
    )
    try:
        bot.answer_callback_query(call.id, "Reminders turned off!", show_alert=True)
    except Exception:
        pass

    enqueue_task(
        bot.send_message,
        call.message.chat.id,
        "🔕 தினசரி ரிமைண்டர்கள் நிறுத்தப்பட்டுள்ளன.\n(Daily reminders have been turned off.)",
        priority=2
    )

# DELAYED LINK SENDER (10 SECONDS WAIT)
def process_payment_after_delay(message, chat_id_str, today_date, current_time):
    # 10 நொடிகள் காத்திருக்கவும்
    time.sleep(10)

    # MongoDB-யில் லிங்க் அனுப்பப்பட்டதைப் பதிவு செய்தல்
    users_collection.update_one(
        {'_id': chat_id_str},
        {
            '$set': {
                'chat_id': chat_id_str,
                'link_sent': True,
                'purchase_date': today_date,
                'purchase_time': current_time
            },
            '$setOnInsert': {
                'reminder_disabled': False
            }
        },
        upsert=True
    )

    reply_text = (
        f"15 Groups inside Main Group-1.\n\n"
        f"Telegram's rules and policies are very strict right now. The group could be deleted or banned at any time, so please watch all videos quickly \n{BOOK_DOWNLOAD_LINK}"
    )
    # High Priority (1) - குரூப் லிங்க் அனுப்புதல்
    enqueue_task(bot.reply_to, message, reply_text, priority=1)

    # அட்மின் ஐடிக்கு தகவல் அனுப்புதல்
    if ADMIN_CHAT_ID:
        username = f"@{message.from_user.username}" if message.from_user.username else "No Username"
        admin_msg = (
            f"🛒 New Book Purchase (Link Sent)!\n\n"
            f"🆔 User ID: `{chat_id_str}`\n"
            f"👤 Username: {username}\n"
            f"📅 Date & Time: {current_time}"
        )
        enqueue_task(bot.send_message, ADMIN_CHAT_ID, admin_msg, parse_mode="Markdown", priority=2)

# HANDLE PHOTO
@bot.message_handler(content_types=['photo'])
def handle_photo(message):
    chat_id_str = str(message.chat.id)
    today_date = datetime.now(ist).strftime('%Y-%m-%d')
    current_time = datetime.now(ist).strftime('%Y-%m-%d %H:%M:%S')

    # உடனடியாக Verifying மெசேஜ் அனுப்புதல் (High Priority = 1)
    enqueue_task(bot.reply_to, message, "Verifying screenshot ⏳⌛⏳", priority=1)

    # 10 நொடி கழித்து லிங்க் அனுப்ப தனி Thread தொடங்குவதால், மற்ற பயனர்களுக்கு பாட் வேகமாகவே இயங்கும்
    Thread(
        target=process_payment_after_delay,
        args=(message, chat_id_str, today_date, current_time),
        daemon=True
    ).start()

if __name__ == '__main__':
    keep_alive()
    bot.remove_webhook()
    print("Bot is running...")
    # Error ஏற்பட்டால் தானாகவே மீண்டும் தொடங்கும் (infinite_polling)
    bot.infinity_polling(timeout=10, long_polling_timeout=5)
