import io
import os
import time
import queue
import itertools
from datetime import datetime, timedelta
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

# ==========================================
# CONFIGURATION (Render Environment Variables)
# ==========================================
BOT_TOKEN = os.getenv('BOT_TOKEN')
UPI_ID = os.getenv('UPI_ID', 'your_upi_id@upi')
CONTACT_USERNAME = os.getenv('CONTACT_USERNAME', 'your_username')
WEBSITE_URL = os.getenv('WEBSITE_URL', 'https://yourwebsite.com')
ADMIN_CHAT_ID = os.getenv('ADMIN_CHAT_ID')

# Group 1 Settings
BOOK_DOWNLOAD_LINK = os.getenv('BOOK_DOWNLOAD_LINK', 'https://yourgroup1link.com')
DAILY_IMAGE_URL = os.getenv('DAILY_IMAGE_URL', 'https://yourwordpresssite.com/image.jpg')
DAILY_CAPTION = "📌 Don't miss out—unlock your premium access now."

# Group 2 Settings
GROUP2_LINK = os.getenv('GROUP2_LINK', 'https://yourgroup2link.com')
GROUP2_IMAGE_URL = os.getenv('GROUP2_IMAGE_URL', 'https://i.postimg.cc/QxD4RZbJ/20261216-204455.jpg')
GROUP2_PRICE = os.getenv('GROUP2_PRICE', '499')
GROUP2_CAPTION = (
    "🔥 Special Offer: Join Group 2!\n\n"
    "நீங்கள் Main Group 1-ல் இணைந்து 2 நாட்கள் ஆகிவிட்டது.\n"
    "இப்போது Main Group 2-ல் இணைய உடனே 'Buy Now' பட்டனை கிளிக் செய்யவும்.\n\n"
    "You joined Main Group 1 two days ago. \n"
    "To join Main Group 2 now, click the 'Buy Now' button. \n"
)

# Group 3 Settings (புதிதாக சேர்க்கப்பட்டது)
GROUP3_LINK = os.getenv('GROUP3_LINK', 'https://yourgroup3link.com')
GROUP3_IMAGE_URL = os.getenv('GROUP3_IMAGE_URL', 'https://i.postimg.cc/QxD4RZbJ/20261216-204455.jpg')
GROUP3_PRICE = os.getenv('GROUP3_PRICE', '399')
GROUP3_CAPTION = (
    "🔥 Special Offer: Join Group 3!\n\n"
    "நீங்கள் Main Group 1 மற்றும் Group 2 இரண்டையும் வாங்கிவிட்டீர்கள்.\n"
    "அடுத்ததாக Main Group 3-ல் இணைய உடனே 'Buy Now' பட்டனை கிளிக் செய்யவும்.\n\n"
    "You have purchased Main Group 1 and Group 2.\n"
    "To join Main Group 3 next, click the 'Buy Now' button immediately.\n"
)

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
            now = time.time()
            elapsed = now - last_sent_time
            if elapsed < MIN_INTERVAL:
                time.sleep(MIN_INTERVAL - elapsed)

            func(*args, **kwargs)
            last_sent_time = time.time()
        except ApiTelegramException as e:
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
    priority=3 : Low (Daily Broadcast Reminders, Group 2 & Group 3 Offers)
    """
    send_queue.put((priority, next(_counter), func, args, kwargs))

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
                'group2_link_sent': False,
                'group2_reminder_disabled': False,
                'group3_link_sent': False,
                'group3_reminder_disabled': False,
                'payment_stage': 'group1',
                'payment_started': False,
                'start_date': today_date
            }
        },
        upsert=True
    )

# MARKUPS (பட்டன் அமைப்புகள்)
def get_main_markup():
    markup = InlineKeyboardMarkup()
    markup.add(InlineKeyboardButton("💸 Buy Now", callback_data="buy_now"))
    markup.add(InlineKeyboardButton("📹 Demo Videos", url=WEBSITE_URL))
    markup.add(InlineKeyboardButton("💬 Message Admin", url=f"https://t.me/{CONTACT_USERNAME}"))
    return markup

def get_reminder_markup():
    markup = InlineKeyboardMarkup()
    markup.add(InlineKeyboardButton("💸 Buy Now", callback_data="buy_now"))
    markup.add(InlineKeyboardButton("📹 Demo Videos", url=WEBSITE_URL))
    markup.add(InlineKeyboardButton("💬 Message Admin", url=f"https://t.me/{CONTACT_USERNAME}"))
    markup.add(InlineKeyboardButton("🔕 Turn Off Reminders", callback_data="disable_reminder"))
    return markup

# குரூப் 2-க்கான 3 பட்டன்கள்
def get_group2_markup():
    markup = InlineKeyboardMarkup()
    markup.add(InlineKeyboardButton("💸 Buy Now", callback_data="buy_now_group2"))
    markup.add(InlineKeyboardButton("💬 Message Admin", url=f"https://t.me/{CONTACT_USERNAME}"))
    markup.add(InlineKeyboardButton("🔕 Stop Notifications", callback_data="stop_group2_notif"))
    return markup

# குரூப் 3-க்கான 3 பட்டன்கள்
def get_group3_markup():
    markup = InlineKeyboardMarkup()
    markup.add(InlineKeyboardButton("💸 Buy Now", callback_data="buy_now_group3"))
    markup.add(InlineKeyboardButton("💬 Message Admin", url=f"https://t.me/{CONTACT_USERNAME}"))
    markup.add(InlineKeyboardButton("🔕 Stop Notifications", callback_data="stop_group3_notif"))
    return markup

# ==========================================
# DAILY NOTIFICATION JOBS
# ==========================================
def send_daily_notification():
    print("Daily job started")
    today_dt = datetime.now(ist).date()

    # 1. குரூப் 1 வாங்காதவர்களுக்கான தினசரி ரிமைண்டர்
    query_g1 = {
        'link_sent': {'$ne': True},
        'reminder_disabled': {'$ne': True}
    }
    users_g1 = list(users_collection.find(query_g1))
    print(f"Eligible users for Group 1 reminder: {len(users_g1)}")
    
    markup_g1 = get_reminder_markup()
    for user in users_g1:
        enqueue_task(
            bot.send_photo,
            user['chat_id'],
            DAILY_IMAGE_URL,
            caption=DAILY_CAPTION,
            reply_markup=markup_g1,
            priority=3
        )

    # 2. குரூப் 1 வாங்கி 2 நாட்கள் ஆனவர்களுக்கான குரூப் 2 ஆஃபர்
    query_g2 = {
        'link_sent': True,
        'group2_link_sent': {'$ne': True},
        'group2_reminder_disabled': {'$ne': True}
    }
    users_g2 = list(users_collection.find(query_g2))
    markup_g2 = get_group2_markup()
    g2_count = 0

    for user in users_g2:
        p_date_str = user.get('purchase_date')
        if not p_date_str:
            continue
        try:
            p_date = datetime.strptime(p_date_str, '%Y-%m-%d').date()
            if (today_dt - p_date).days >= 2:
                enqueue_task(
                    bot.send_photo,
                    user['chat_id'],
                    GROUP2_IMAGE_URL,
                    caption=GROUP2_CAPTION,
                    reply_markup=markup_g2,
                    priority=3
                )
                g2_count += 1
        except Exception as e:
            print(f"Date parse error for user {user.get('chat_id')}: {e}")

    print(f"Eligible users for Group 2 offer: {g2_count}")

    # 3. குரூப் 2 வாங்கி 3 நாட்கள் ஆனவர்களுக்கான குரூப் 3 ஆஃபர் (3-வது நாளில் இருந்து டெய்லி)
    query_g3 = {
        'group2_link_sent': True,
        'group3_link_sent': {'$ne': True},
        'group3_reminder_disabled': {'$ne': True}
    }
    users_g3 = list(users_collection.find(query_g3))
    markup_g3 = get_group3_markup()
    g3_count = 0

    for user in users_g3:
        p2_date_str = user.get('group2_purchase_date')
        if not p2_date_str:
            continue
        try:
            p2_date = datetime.strptime(p2_date_str, '%Y-%m-%d').date()
            if (today_dt - p2_date).days >= 3:
                enqueue_task(
                    bot.send_photo,
                    user['chat_id'],
                    GROUP3_IMAGE_URL,
                    caption=GROUP3_CAPTION,
                    reply_markup=markup_g3,
                    priority=3
                )
                g3_count += 1
        except Exception as e:
            print(f"Date parse error for Group 3 user {user.get('chat_id')}: {e}")

    print(f"Eligible users for Group 3 offer: {g3_count}")

# SCHEDULER SETUP (இந்திய நேரம் இரவு 9:30 PM)
scheduler = BackgroundScheduler(timezone=ist)
scheduler.add_job(send_daily_notification, 'cron', hour=21, minute=30)
scheduler.start()

# ==========================================
# COMMAND HANDLERS
# ==========================================
@bot.message_handler(commands=['test'])
def test_handler(message):
    if ADMIN_CHAT_ID and str(message.chat.id) != str(ADMIN_CHAT_ID):
        return
    print("Test command received")
    send_daily_notification()
    enqueue_task(bot.reply_to, message, "Test notification queued (Group 1, Group 2 & Group 3)!", priority=2)

@bot.message_handler(commands=['stats'])
def stats_handler(message):
    if ADMIN_CHAT_ID and str(message.chat.id) != str(ADMIN_CHAT_ID):
        return

    today_dt = datetime.now(ist)

    starts_lines = []
    g1_lines = []
    g2_lines = []
    g3_lines = []

    for i in range(5):
        d = today_dt - timedelta(days=i)
        d_str = d.strftime('%Y-%m-%d')

        starts = users_collection.count_documents({'start_date': d_str})
        g1_sales = users_collection.count_documents({'link_sent': True, 'purchase_date': d_str})
        g2_sales = users_collection.count_documents({'group2_link_sent': True, 'group2_purchase_date': d_str})
        g3_sales = users_collection.count_documents({'group3_link_sent': True, 'group3_purchase_date': d_str})

        if i == 0:
            label = f"Today ({d_str})"
        elif i == 1:
            label = f"Yesterday ({d_str})"
        else:
            label = d_str

        starts_lines.append(f"✅ {label}: {starts}")
        g1_lines.append(f"✅ {label}: {g1_sales}")
        g2_lines.append(f"✅ {label}: {g2_sales}")
        g3_lines.append(f"✅ {label}: {g3_sales}")

    total_starts = users_collection.count_documents({})
    total_g1_sales = users_collection.count_documents({'link_sent': True})
    total_g2_sales = users_collection.count_documents({'group2_link_sent': True})
    total_g3_sales = users_collection.count_documents({'group3_link_sent': True})

    stats_msg = (
        f"📊 Bot & Sales Report:\n\n"
        f"📈 BOT STARTS:\n"
        + "\n".join(starts_lines) +
        f"\n🏆 Total Starts: {total_starts}\n\n"
        f"🛒 GROUP 1 SALES:\n"
        + "\n".join(g1_lines) +
        f"\n🏆 Total Group 1 Buyers: {total_g1_sales}\n\n"
        f"🔥 GROUP 2 SALES:\n"
        + "\n".join(g2_lines) +
        f"\n🏆 Total Group 2 Buyers: {total_g2_sales}\n\n"
        f"💎 GROUP 3 SALES:\n"
        + "\n".join(g3_lines) +
        f"\n🏆 Total Group 3 Buyers: {total_g3_sales}"
    )

    enqueue_task(bot.reply_to, message, stats_msg, priority=2)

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

# ==========================================
# CALLBACK HANDLERS (QR & BUTTONS)
# ==========================================
def send_qr_code(chat_id, price):
    upi_link = f"upi://pay?pa={UPI_ID}"
    img = qrcode.make(upi_link)
    bio = io.BytesIO()
    bio.name = 'qr_code.png'
    img.save(bio, 'PNG')
    bio.seek(0)
    
    caption = (
        f"💳 Complete Your Payment. ₹-{price}\n"
        f"UPI ID: {UPI_ID}\n\n"
        f"📲 Scan the QR above with any UPI app (Paytm, GPay, PhonePe…)..\n\n"
        f"📱 On this same phone? Screenshot the QR → open your UPI app → Scan → upload from gallery.\n\n"
        f"✅ After Payment Send your payment screenshot — our system verifies it automatically and Send Group Links.\n"
        f"_________\n\n"
        f"💳 கட்டணத்தை முடிக்க, ₹-{price}\n\n"
        f"📱 ஏதேனும் ஒரு UPI ஆப் மூலம் மேலே உள்ள QR குறியீட்டை ஸ்கேன் செய்யுங்கள்.\n\n"
        f"📱 இதே போனில் செய்கிறீர்கள் என்றால், ஸ்கிரீன்ஷாட் எடுத்து, உங்கள் UPI ஆப்பைத் திறந்து, ஸ்கேன் செய்து கேலரியில் இருந்து பதிவேற்றவும்.\n\n"
        f"✅ பணம் செலுத்திய பிறகு, அந்த ஸ்கிரீன்ஷாட்டை அனுப்பவும்; எங்கள் சிஸ்டம் அதைத் தானாகவே சரிபார்த்து, குழு இணைப்புகளை அனுப்பும்\n"
    )
    enqueue_task(bot.send_photo, chat_id, bio, caption=caption, priority=1)

# Group 1 Buy Now
@bot.callback_query_handler(func=lambda call: call.data == "buy_now")
def handle_buy_now(call):
    try:
        bot.answer_callback_query(call.id)
    except Exception:
        pass
    chat_id_str = str(call.message.chat.id)
    users_collection.update_one(
        {'_id': chat_id_str},
        {'$set': {'payment_stage': 'group1', 'payment_started': True}},
        upsert=True
    )
    send_qr_code(call.message.chat.id, "299")

# Group 2 Buy Now
@bot.callback_query_handler(func=lambda call: call.data == "buy_now_group2")
def handle_buy_now_group2(call):
    try:
        bot.answer_callback_query(call.id)
    except Exception:
        pass
    chat_id_str = str(call.message.chat.id)
    users_collection.update_one(
        {'_id': chat_id_str},
        {'$set': {'payment_stage': 'group2', 'payment_started': True}},
        upsert=True
    )
    send_qr_code(call.message.chat.id, GROUP2_PRICE)

# Group 3 Buy Now
@bot.callback_query_handler(func=lambda call: call.data == "buy_now_group3")
def handle_buy_now_group3(call):
    try:
        bot.answer_callback_query(call.id)
    except Exception:
        pass
    chat_id_str = str(call.message.chat.id)
    users_collection.update_one(
        {'_id': chat_id_str},
        {'$set': {'payment_stage': 'group3', 'payment_started': True}},
        upsert=True
    )
    send_qr_code(call.message.chat.id, GROUP3_PRICE)

# Turn off Group 1 Reminders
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

# Stop Group 2 Notifications
@bot.callback_query_handler(func=lambda call: call.data == "stop_group2_notif")
def handle_stop_group2_notif(call):
    chat_id_str = str(call.message.chat.id)
    users_collection.update_one(
        {'_id': chat_id_str},
        {'$set': {'group2_reminder_disabled': True}},
        upsert=True
    )
    try:
        bot.answer_callback_query(call.id, "Group 2 notifications turned off!", show_alert=True)
    except Exception:
        pass

    enqueue_task(
        bot.send_message,
        call.message.chat.id,
        "🔕 குரூப் 2 அறிவிப்புகள் நிறுத்தப்பட்டுள்ளன.\n(Group 2 notifications have been turned off.)",
        priority=2
    )

# Stop Group 3 Notifications
@bot.callback_query_handler(func=lambda call: call.data == "stop_group3_notif")
def handle_stop_group3_notif(call):
    chat_id_str = str(call.message.chat.id)
    users_collection.update_one(
        {'_id': chat_id_str},
        {'$set': {'group3_reminder_disabled': True}},
        upsert=True
    )
    try:
        bot.answer_callback_query(call.id, "Group 3 notifications turned off!", show_alert=True)
    except Exception:
        pass

    enqueue_task(
        bot.send_message,
        call.message.chat.id,
        "🔕 குரூப் 3 அறிவிப்புகள் நிறுத்தப்பட்டுள்ளன.\n(Group 3 notifications have been turned off.)",
        priority=2
    )

# ==========================================
# DELAYED LINK SENDER (10 SECONDS WAIT)
# ==========================================
def process_payment_after_delay(message, chat_id_str, today_date, current_time, stage):
    time.sleep(10)

    if stage == 'group3':
        users_collection.update_one(
            {'_id': chat_id_str},
            {
                '$set': {
                    'chat_id': chat_id_str,
                    'group3_link_sent': True,
                    'group3_purchase_date': today_date,
                    'group3_purchase_time': current_time
                }
            },
            upsert=True
        )
        reply_text = (
            f"💎 Welcome to Main Group-3!\n\n"
            f"Telegram's rules and policies are very strict right now. The group could be deleted or banned at any time, so please watch all videos quickly \n{GROUP3_LINK}"
        )
        purchase_title = "💎 New Group 3 Purchase (Link Sent)!"
    elif stage == 'group2':
        users_collection.update_one(
            {'_id': chat_id_str},
            {
                '$set': {
                    'chat_id': chat_id_str,
                    'group2_link_sent': True,
                    'group2_purchase_date': today_date,
                    'group2_purchase_time': current_time
                }
            },
            upsert=True
        )
        reply_text = (
            f"🔥 Welcome to Main Group-2!\n\n"
            f"Telegram's rules and policies are very strict right now. The group could be deleted or banned at any time, so please watch all videos quickly \n{GROUP2_LINK}"
        )
        purchase_title = "🔥 New Group 2 Purchase (Link Sent)!"
    else:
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
                    'reminder_disabled': False,
                    'group2_link_sent': False,
                    'group2_reminder_disabled': False,
                    'group3_link_sent': False,
                    'group3_reminder_disabled': False
                }
            },
            upsert=True
        )
        reply_text = (
            f"15 Groups inside Main Group-1.\n\n"
            f"Telegram's rules and policies are very strict right now. The group could be deleted or banned at any time, so please watch all videos quickly \n{BOOK_DOWNLOAD_LINK}"
        )
        purchase_title = "🛒 New Book Purchase - Group 1 (Link Sent)!"

    enqueue_task(bot.reply_to, message, reply_text, priority=1)

    if ADMIN_CHAT_ID:
        username = f"@{message.from_user.username}" if message.from_user.username else "No Username"
        admin_msg = (
            f"{purchase_title}\n\n"
            f"🆔 User ID: {chat_id_str}\n"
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

    # Buy Now கிளிக் செய்திருந்தால் மட்டுமே அனுமதிக்கும்; ஒரே நேரத்தில் 2 போட்டோ அனுப்பினாலும் ஒருமுறை மட்டுமே எடுத்துக்கொள்ளும்
    user = users_collection.find_one_and_update(
        {'_id': chat_id_str, 'payment_started': True},
        {'$set': {'payment_started': False}}
    )
    if not user:
        return

    stage = user.get('payment_stage', 'group1')

    enqueue_task(bot.reply_to, message, "Verifying screenshot ⏳⌛⏳", priority=1)

    Thread(
        target=process_payment_after_delay,
        args=(message, chat_id_str, today_date, current_time, stage),
        daemon=True
    ).start()

if __name__ == '__main__':
    keep_alive()
    bot.remove_webhook()
    print("Bot is running...")
    bot.infinity_polling(timeout=10, long_polling_timeout=5)
