import io
import os
import time
import uuid
import queue
import itertools
from datetime import datetime, timedelta
from urllib.parse import quote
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
NEW_UPI_ID = os.getenv('NEW_UPI_ID', 'new_upi_id@upi')
CONTACT_USERNAME = os.getenv('CONTACT_USERNAME', 'your_username')
WEBSITE_URL = os.getenv('WEBSITE_URL', 'https://yourwebsite.com')
ADMIN_CHAT_ID = (os.getenv('ADMIN_CHAT_ID') or '').strip() or None
FRIEND_CHAT_ID = (os.getenv('FRIEND_CHAT_ID') or '').strip() or None
FRIEND_ANBU_ID = (os.getenv('FRIEND_ANBU_ID') or '').strip() or None

PARTNER_IDS = {pid for pid in [FRIEND_CHAT_ID, FRIEND_ANBU_ID] if pid}

# Group 1 Settings
BOOK_DOWNLOAD_LINK = os.getenv('BOOK_DOWNLOAD_LINK', 'https://yourgroup1link.com')
DAILY_IMAGE_URL = os.getenv('DAILY_IMAGE_URL', 'https://yourwordpresssite.com/image.jpg')
DAILY_CAPTION = "📌 Don't miss out—unlock your premium access now."
GROUP1_PRICE_RAW = (os.getenv('GROUP1_PRICE') or '299').strip()
try:
    GROUP1_PRICE_NUM = int(float(GROUP1_PRICE_RAW))
except ValueError:
    GROUP1_PRICE_NUM = 299
GROUP1_PRICE = str(GROUP1_PRICE_NUM)

# Payment Methods Image
PAYMENT_IMAGE_URL = os.getenv('PAYMENT_IMAGE_URL', 'https://via.placeholder.com/600x400/000000/FFFFFF?text=Payment+Methods')

# Daily Videos Group (for Group 1 buyers only, at 9:00 PM IST)
DAILY_VIDEOS_IMAGE_URL = os.getenv('DAILY_VIDEOS_IMAGE_URL', DAILY_IMAGE_URL)
DAILY_VIDEOS_CAPTION = os.getenv('DAILY_VIDEOS_CAPTION', "🎬 Today's videos are live! Tap Join Now below.")
DAILY_VIDEOS_BOT_ID = (os.getenv('DAILY_VIDEOS_BOT_ID') or '').strip()
DAILY_VIDEOS_JOIN_URL = (
    os.getenv('DAILY_VIDEOS_JOIN_URL')
    or (f"https://t.me/{DAILY_VIDEOS_BOT_ID}" if DAILY_VIDEOS_BOT_ID else WEBSITE_URL)
)

# ==========================================
# FRIEND REFERRAL SETTINGS
# ==========================================
FRIEND_COMMISSION_PER_G1 = 60  # Rs. 60 per Group 1 purchase
MAX_SCREENSHOT_ATTEMPTS = 3
AUTO_APPROVE_SECONDS = 600  # 10 minutes

# MONGO DB SETUP
MONGO_URI = os.getenv('MONGO_URI')
if not BOT_TOKEN or not MONGO_URI:
    raise RuntimeError("BOT_TOKEN and MONGO_URI must be set in environment variables.")

client = MongoClient(MONGO_URI)
db = client['bot_database']
users_collection = db['users']

# Indexes for fast queries
users_collection.create_index('start_date')
users_collection.create_index('purchase_date')
users_collection.create_index('referrer_id')
users_collection.create_index([('pending_submission_id', 1), ('auto_approve_at', 1)])
users_collection.create_index([('link_sent', 1), ('reminder_disabled', 1), ('blocked', 1)])
users_collection.create_index([('link_sent', 1), ('buyers_reminder_disabled', 1), ('blocked', 1)])

ist = pytz.timezone('Asia/Kolkata')
bot = telebot.TeleBot(BOT_TOKEN, threaded=True)

try:
    BOT_USERNAME = bot.get_me().username
except Exception:
    BOT_USERNAME = os.getenv('BOT_USERNAME', 'YourBotUsername')

# ==========================================
# GLOBAL PRIORITY QUEUE (25 messages/second)
# ==========================================
send_queue = queue.PriorityQueue()
_counter = itertools.count()
MIN_INTERVAL = 1.0 / 25.0  # 0.04s per message

def _extract_chat_id(func, args, kwargs):
    if 'chat_id' in kwargs and kwargs['chat_id'] is not None:
        return str(kwargs['chat_id'])
    if func == bot.reply_to and args:
        msg = args[0]
        return str(getattr(getattr(msg, 'chat', None), 'id', '')) or None
    if args:
        first = args[0]
        if isinstance(first, (str, int)):
            return str(first)
    return None

def queue_worker():
    """Global priority queue with 25 msg/sec rate limit."""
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
                target_chat_id = _extract_chat_id(func, args, kwargs)
                if target_chat_id:
                    users_collection.update_one(
                        {'_id': target_chat_id},
                        {'$set': {'blocked': True}}
                    )
                print("[BLOCKED 403] User blocked the bot. Marked as blocked.")
            else:
                print(f"[Telegram API Error {e.error_code}]: {e.description}")
        except Exception as e:
            print(f"[Queue Send Error]: {e}")
        finally:
            send_queue.task_done()

def enqueue_task(func, *args, priority=2, **kwargs):
    send_queue.put((priority, next(_counter), func, args, kwargs))

Thread(target=queue_worker, daemon=True).start()

# ==========================================
# DATABASE FUNCTIONS
# ==========================================
def save_user(chat_id, referrer_id=None):
    chat_id_str = str(chat_id)
    today_date = datetime.now(ist).strftime('%Y-%m-%d')
    existing = users_collection.find_one({'_id': chat_id_str})

    if not existing:
        ref_str = str(referrer_id).strip() if referrer_id else None
        is_valid_ref = bool(ref_str and ref_str in PARTNER_IDS and ref_str != chat_id_str)
        doc = {
            '_id': chat_id_str,
            'chat_id': chat_id_str,
            'link_sent': False,
            'blocked': False,
            'reminder_disabled': False,
            'buyers_reminder_disabled': False,
            'payment_stage': 'group1',
            'payment_method': None,
            'payment_started': False,
            'pending_submission_id': None,
            'auto_approve_at': None,
            'submitted_at': None,
            'admin_msg_id': None,
            'admin_caption': None,
            'rejection_count': 0,
            'start_date': today_date,
            'source': 'friend_referral' if is_valid_ref else 'direct',
            'referrer_id': ref_str if is_valid_ref else None,
        }
        users_collection.insert_one(doc)
        if is_valid_ref:
            users_collection.update_one(
                {'_id': ref_str},
                {'$inc': {'total_referrals': 1}},
                upsert=True
            )

def _day_label(index, date_str):
    if index == 0:
        return f"Today ({date_str})"
    if index == 1:
        return f"Yesterday ({date_str})"
    return date_str

def _is_admin(chat_id):
    return bool(ADMIN_CHAT_ID and str(chat_id) == str(ADMIN_CHAT_ID))

def _is_anbu(chat_id):
    return bool(FRIEND_ANBU_ID and str(chat_id) == str(FRIEND_ANBU_ID))

def _is_friend_1(chat_id):
    return bool(FRIEND_CHAT_ID and str(chat_id) == str(FRIEND_CHAT_ID))

def _build_partner_stats_text(partner_id, title):
    today_dt = datetime.now(ist)
    dates = [(today_dt - timedelta(days=i)).strftime('%Y-%m-%d') for i in range(5)]

    total_ref_starts = users_collection.count_documents({'referrer_id': partner_id})
    total_ref_buyers = users_collection.count_documents({'referrer_id': partner_id, 'link_sent': True})
    total_commission = total_ref_buyers * FRIEND_COMMISSION_PER_G1

    lines = []
    for i, d_str in enumerate(dates):
        label = _day_label(i, d_str)
        starts_cnt = users_collection.count_documents({'referrer_id': partner_id, 'start_date': d_str})
        buyers_cnt = users_collection.count_documents({
            'referrer_id': partner_id,
            'link_sent': True,
            'purchase_date': d_str
        })
        income_cnt = buyers_cnt * FRIEND_COMMISSION_PER_G1
        lines.append(f"• {label}: {starts_cnt} starts | {buyers_cnt} buyers | ₹{income_cnt}")

    return (
        f"🤝 {title} Stats (Last 5 Days)\n\n"
        + "\n".join(lines)
        + f"\n\n👥 Total Ref Starts: {total_ref_starts}"
        + f"\n🛒 Total Ref Buyers: {total_ref_buyers}"
        + f"\n💸 Total Commission: ₹{total_commission}"
    )

# MARKUPS
def get_main_markup():
    markup = InlineKeyboardMarkup()
    markup.add(InlineKeyboardButton("💸 Buy Now", callback_data="buy_now"))
    markup.add(InlineKeyboardButton("📹 Demo Videos", url=WEBSITE_URL))
    markup.add(InlineKeyboardButton("💬 Message Admin", url=f"https://t.me/{CONTACT_USERNAME}"))
    return markup

def get_friend_markup(is_anbu=False):
    markup = InlineKeyboardMarkup()
    markup.add(InlineKeyboardButton("📊 Daily Report", callback_data="friend_daily_report"))
    if is_anbu:
        markup.add(InlineKeyboardButton("🔗 Referral Link", callback_data="anbu_referral_link"))
    return markup

def get_reminder_markup():
    markup = InlineKeyboardMarkup()
    markup.add(InlineKeyboardButton("💸 Buy Now", callback_data="buy_now"))
    markup.add(InlineKeyboardButton("📹 Demo Videos", url=WEBSITE_URL))
    markup.add(InlineKeyboardButton("💬 Message Admin", url=f"https://t.me/{CONTACT_USERNAME}"))
    markup.add(InlineKeyboardButton("🔕 Turn Off Reminders", callback_data="disable_reminder"))
    return markup

def get_daily_videos_markup():
    markup = InlineKeyboardMarkup()
    markup.add(InlineKeyboardButton("🚀 Join Now", url=DAILY_VIDEOS_JOIN_URL))
    markup.add(InlineKeyboardButton("🔕 Stop Notification", callback_data="disable_buyers_reminder"))
    return markup

def get_payment_method_markup():
    markup = InlineKeyboardMarkup()
    markup.add(InlineKeyboardButton("Google Pay", callback_data="pay_gpay"))
    markup.add(InlineKeyboardButton("PhonePe", callback_data="pay_phonepe"))
    markup.add(InlineKeyboardButton("Paytm", callback_data="pay_paytm"))
    markup.add(InlineKeyboardButton("Other UPI APP", callback_data="pay_other"))
    return markup

def get_admin_approval_markup(user_id, stage):
    markup = InlineKeyboardMarkup()
    markup.add(
        InlineKeyboardButton("✅ Approve", callback_data=f"approve_{stage}_{user_id}"),
        InlineKeyboardButton("❌ Reject", callback_data=f"reject_{stage}_{user_id}")
    )
    return markup

def get_contact_admin_markup():
    markup = InlineKeyboardMarkup()
    markup.add(InlineKeyboardButton("💬 Contact Admin", url=f"https://t.me/{CONTACT_USERNAME}"))
    return markup

# ==========================================
# APPROVAL HELPER & PERSISTENT TIMER JOBS
# ==========================================
def approve_and_send_link(user_id, stage, status_prefix="✅ APPROVED"):
    today_date = datetime.now(ist).strftime('%Y-%m-%d')
    current_time = datetime.now(ist).strftime('%Y-%m-%d %H:%M:%S')

    users_collection.update_one(
        {'_id': user_id},
        {
            '$set': {
                'chat_id': user_id,
                'link_sent': True,
                'purchase_date': today_date,
                'purchase_time': current_time,
                'rejection_count': 0,
                'pending_submission_id': None,
                'auto_approve_at': None,
                'submitted_at': None,
                'admin_msg_id': None,
                'admin_caption': None
            },
            '$setOnInsert': {
                'reminder_disabled': False,
                'buyers_reminder_disabled': False,
                'blocked': False
            }
        },
        upsert=True
    )
    reply_text = (
        f"15 Groups inside Main Group-1.\n\n"
        f"Telegram's rules and policies are very strict right now. The group could be deleted or banned at any time, so please watch all videos quickly \n{BOOK_DOWNLOAD_LINK}"
    )
    status_label = f"{status_prefix} (Group 1 Link Sent)"

    enqueue_task(bot.send_message, user_id, reply_text, priority=1)
    return status_label

def check_pending_timers():
    now_ts = time.time()
    pending_users = list(users_collection.find({
        'pending_submission_id': {'$ne': None},
        'auto_approve_at': {'$ne': None, '$lte': now_ts}
    }))

    for user in pending_users:
        user_id = user['_id']
        sub_id = user.get('pending_submission_id')
        stage = user.get('payment_stage', 'group1')
        admin_msg_id = user.get('admin_msg_id')
        old_caption = user.get('admin_caption') or ''
        submitted_at = user.get('submitted_at') or 0

        if admin_msg_id is None and (now_ts - submitted_at) < 120:
            continue

        locked = users_collection.find_one_and_update(
            {'_id': user_id, 'pending_submission_id': sub_id},
            {'$set': {'pending_submission_id': None, 'auto_approve_at': None, 'submitted_at': None}}
        )
        if not locked:
            continue

        status_label = approve_and_send_link(user_id, stage, status_prefix="⏰ AUTO-APPROVED (10 mins)")

        if ADMIN_CHAT_ID and admin_msg_id:
            enqueue_task(
                bot.edit_message_caption,
                chat_id=ADMIN_CHAT_ID,
                message_id=admin_msg_id,
                caption=f"{old_caption}\n\n{status_label}",
                reply_markup=None,
                priority=2
            )

# ==========================================
# DAILY NOTIFICATION JOBS
# ==========================================
def send_daily_notification():
    query_g1 = {
        'link_sent': {'$ne': True},
        'reminder_disabled': {'$ne': True},
        'blocked': {'$ne': True}
    }
    users_g1 = list(users_collection.find(query_g1))
    markup_g1 = get_reminder_markup()
    for user in users_g1:
        if str(user.get('chat_id')) in PARTNER_IDS:
            continue
        enqueue_task(
            bot.send_photo,
            user['chat_id'],
            DAILY_IMAGE_URL,
            caption=DAILY_CAPTION,
            reply_markup=markup_g1,
            priority=3
        )

def send_daily_videos_notification():
    query_buyers = {
        'link_sent': True,
        'buyers_reminder_disabled': {'$ne': True},
        'blocked': {'$ne': True}
    }
    buyers = list(users_collection.find(query_buyers))
    markup_videos = get_daily_videos_markup()
    for buyer in buyers:
        chat_id = buyer.get('chat_id') or buyer.get('_id')
        if str(chat_id) in PARTNER_IDS:
            continue
        enqueue_task(
            bot.send_photo,
            chat_id,
            DAILY_VIDEOS_IMAGE_URL,
            caption=DAILY_VIDEOS_CAPTION,
            reply_markup=markup_videos,
            priority=3
        )

scheduler = BackgroundScheduler(timezone=ist, job_defaults={'misfire_grace_time': 600, 'coalesce': True})
scheduler.add_job(send_daily_videos_notification, 'cron', hour=21, minute=0)
scheduler.add_job(send_daily_notification, 'cron', hour=21, minute=30)
scheduler.add_job(check_pending_timers, 'interval', minutes=1)
scheduler.start()

# ==========================================
# COMMAND HANDLERS
# ==========================================
@bot.message_handler(commands=['start'])
def start_handler(message):
    chat_id_str = str(message.chat.id)

    if chat_id_str in PARTNER_IDS:
        save_user(message.chat.id, referrer_id=None)
        is_anbu = _is_anbu(chat_id_str)
        enqueue_task(
            bot.send_message,
            message.chat.id,
            "👋 Welcome! Choose an option below:",
            reply_markup=get_friend_markup(is_anbu=is_anbu),
            priority=1
        )
        return

    referrer_id = None
    parts = message.text.split()
    if len(parts) > 1 and parts[1].startswith('ref_'):
        referrer_id = parts[1].replace('ref_', '').strip()

    save_user(message.chat.id, referrer_id=referrer_id)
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

@bot.message_handler(commands=['stats'])
def stats_handler(message):
    chat_id_str = str(message.chat.id)
    if ADMIN_CHAT_ID and chat_id_str != str(ADMIN_CHAT_ID):
        return

    today_dt = datetime.now(ist)
    dates = [(today_dt - timedelta(days=i)).strftime('%Y-%m-%d') for i in range(5)]

    total_starts = users_collection.count_documents({})
    total_buyers = users_collection.count_documents({'link_sent': True})
    total_income = total_buyers * GROUP1_PRICE_NUM

    start_lines = []
    buyer_lines = []
    income_lines = []

    for i, d_str in enumerate(dates):
        label = _day_label(i, d_str)
        starts_cnt = users_collection.count_documents({'start_date': d_str})
        buyers_cnt = users_collection.count_documents({'link_sent': True, 'purchase_date': d_str})
        income_cnt = buyers_cnt * GROUP1_PRICE_NUM

        start_lines.append(f"• {label}: {starts_cnt}")
        buyer_lines.append(f"• {label}: {buyers_cnt}")
        income_lines.append(f"• {label}: ₹{income_cnt} ({buyers_cnt} × ₹{GROUP1_PRICE_NUM})")

    msg = (
        f"📈 Bot Stats\n\n"
        f"👥 Total Bot Starts: {total_starts}\n"
        + "\n".join(start_lines)
        + f"\n\n🛒 Total Buyers: {total_buyers}\n"
        + "\n".join(buyer_lines)
        + f"\n\n💰 Total Income: ₹{total_income}\n"
        + "\n".join(income_lines)
    )
    enqueue_task(bot.send_message, message.chat.id, msg, priority=1)

@bot.message_handler(commands=['friend'])
def friend_stats_handler(message):
    chat_id_str = str(message.chat.id)
    if not (_is_admin(chat_id_str) or _is_friend_1(chat_id_str)):
        return

    if not FRIEND_CHAT_ID:
        enqueue_task(bot.send_message, message.chat.id, "⚠️ FRIEND_CHAT_ID is not configured.", priority=1)
        return

    msg = _build_partner_stats_text(str(FRIEND_CHAT_ID), "Friend Referral")
    enqueue_task(bot.send_message, message.chat.id, msg, priority=1)

@bot.message_handler(commands=['anbu'])
def anbu_stats_handler(message):
    chat_id_str = str(message.chat.id)
    if not (_is_admin(chat_id_str) or _is_anbu(chat_id_str)):
        return

    if not FRIEND_ANBU_ID:
        enqueue_task(bot.send_message, message.chat.id, "⚠️ FRIEND_ANBU_ID is not configured.", priority=1)
        return

    msg = _build_partner_stats_text(str(FRIEND_ANBU_ID), "Anbu Referral")
    enqueue_task(bot.send_message, message.chat.id, msg, priority=1)

# ==========================================
# CALLBACK HANDLERS (QR & BUTTONS)
# ==========================================
@bot.callback_query_handler(func=lambda call: call.data == "anbu_referral_link")
def handle_anbu_referral_link(call):
    try:
        bot.answer_callback_query(call.id)
    except Exception:
        pass
    chat_id_str = str(call.message.chat.id)
    if not _is_anbu(chat_id_str):
        return

    ref_link = f"https://t.me/{BOT_USERNAME}?start=ref_{chat_id_str}"
    markup = InlineKeyboardMarkup()
    markup.add(InlineKeyboardButton("🔗 Open Referral Link", url=ref_link))

    enqueue_task(
        bot.send_message,
        call.message.chat.id,
        f"🔗 Your Referral Link:\n{ref_link}",
        reply_markup=markup,
        priority=1
    )

@bot.callback_query_handler(func=lambda call: call.data == "friend_daily_report")
def handle_friend_daily_report(call):
    try:
        bot.answer_callback_query(call.id)
    except Exception:
        pass
    chat_id_str = str(call.message.chat.id)
    today_dt = datetime.now(ist)

    lines = []
    for i in range(5):
        d = today_dt - timedelta(days=i)
        d_str = d.strftime('%Y-%m-%d')
        g1_count = users_collection.count_documents({
            'referrer_id': chat_id_str,
            'link_sent': True,
            'purchase_date': d_str
        })
        income = g1_count * FRIEND_COMMISSION_PER_G1
        lines.append(f"• {_day_label(i, d_str)}: ₹{income}")

    total_g1_all_time = users_collection.count_documents({
        'referrer_id': chat_id_str,
        'link_sent': True
    })
    total_income = total_g1_all_time * FRIEND_COMMISSION_PER_G1

    msg = (
        "📊 Daily Report (Last 5 Days):\n\n"
        + "\n".join(lines)
        + f"\n\n💰 Total Income: ₹{total_income}"
    )
    enqueue_task(bot.send_message, call.message.chat.id, msg, priority=1)

def send_qr_code(chat_id, price, target_upi_id):
    pn = quote(str(CONTACT_USERNAME or "Merchant"))
    upi_link = f"upi://pay?pa={quote(str(target_upi_id))}&pn={pn}&am={quote(str(price))}&cu=INR"
    img = qrcode.make(upi_link)
    bio = io.BytesIO()
    bio.name = 'qr_code.png'
    img.save(bio, 'PNG')
    qr_bytes = bio.getvalue()

    caption = (
        f"💳 Complete Your Payment. ₹-{price}\n"
        f"UPI ID: {target_upi_id}\n\n"
        f"📲 Scan the QR above with any UPI app (Paytm, GPay, PhonePe…)..\n\n"
        f"📱 On this same phone? Screenshot the QR → open your UPI app → Scan → upload from gallery.\n\n"
        f"✅ After Payment Send your payment screenshot — our system verifies it automatically and Send Group Links.\n"
        f"_________\n\n"
        f"💳 கட்டணத்தை முடிக்க, ₹-{price}\n\n"
        f"📱 ஏதேனும் ஒரு UPI ஆப் மூலம் மேலே உள்ள QR குறியீட்டை ஸ்கேன் செய்யுங்கள்.\n\n"
        f"📱 இதே போனில் செய்கிறீர்கள் என்றால், ஸ்கிரீன்ஷாட் எடுத்து, உங்கள் UPI ஆப்பைத் திறந்து, ஸ்கேன் செய்து கேலரியில் இருந்து பதிவேற்றவும்.\n\n"
        f"✅ பணம் செலுத்திய பிறகு, அந்த ஸ்கிரீன்ஷாட்டை அனுப்பவும்; எங்கள் சிஸ்டம் அதைத் தானாகவே சரிபார்த்து, குழு இணைப்புகளை அனுப்பும்\n"
    )

    def _send():
        f = io.BytesIO(qr_bytes)
        f.name = 'qr_code.png'
        bot.send_photo(chat_id, f, caption=caption)

    enqueue_task(_send, priority=1)

@bot.callback_query_handler(func=lambda call: call.data == "buy_now")
def handle_buy_now(call):
    try:
        bot.answer_callback_query(call.id)
    except Exception:
        pass
    chat_id = call.message.chat.id
    user = users_collection.find_one({'_id': str(chat_id)}) or {}
    if user.get('link_sent'):
        enqueue_task(
            bot.send_message,
            chat_id,
            f"✅ You already have Group 1 access:\n{BOOK_DOWNLOAD_LINK}",
            priority=1
        )
        return

    caption_text = (
        "Choose your preferred payment method below:\n"
        "கீழே உள்ள பேமெண்ட் முறைகளில் ஒன்றைத் தேர்ந்தெடுக்கவும்:"
    )
    markup = get_payment_method_markup()

    enqueue_task(
        bot.send_photo,
        chat_id,
        PAYMENT_IMAGE_URL,
        caption=caption_text,
        reply_markup=markup,
        priority=1
    )

@bot.callback_query_handler(func=lambda call: call.data.startswith("pay_"))
def handle_payment_method_selection(call):
    try:
        bot.answer_callback_query(call.id)
    except Exception:
        pass

    chat_id_str = str(call.message.chat.id)
    user = users_collection.find_one({'_id': chat_id_str}) or {}
    if user.get('link_sent'):
        enqueue_task(
            bot.send_message,
            call.message.chat.id,
            f"✅ You already have Group 1 access:\n{BOOK_DOWNLOAD_LINK}",
            priority=1
        )
        return

    rejections = user.get('rejection_count', 0)
    if rejections >= MAX_SCREENSHOT_ATTEMPTS:
        enqueue_task(
            bot.send_message,
            call.message.chat.id,
            "You have reached the maximum of 3 screenshot attempts. Please contact the admin for assistance.",
            reply_markup=get_contact_admin_markup(),
            priority=1
        )
        return

    method_map = {
        "pay_gpay": ("gpay", UPI_ID),
        "pay_phonepe": ("phonepe", NEW_UPI_ID),
        "pay_paytm": ("paytm", NEW_UPI_ID),
        "pay_other": ("other", NEW_UPI_ID),
    }
    payment_method, selected_upi = method_map.get(call.data, ("other", NEW_UPI_ID))

    users_collection.update_one(
        {'_id': chat_id_str},
        {'$set': {'payment_stage': 'group1', 'payment_method': payment_method, 'payment_started': True}},
        upsert=True
    )

    send_qr_code(call.message.chat.id, GROUP1_PRICE, selected_upi)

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

@bot.callback_query_handler(func=lambda call: call.data == "disable_buyers_reminder")
def handle_disable_buyers_reminder(call):
    chat_id_str = str(call.message.chat.id)
    users_collection.update_one(
        {'_id': chat_id_str},
        {'$set': {'buyers_reminder_disabled': True}},
        upsert=True
    )
    try:
        bot.answer_callback_query(call.id, "Notifications turned off!", show_alert=True)
    except Exception:
        pass

    enqueue_task(
        bot.send_message,
        call.message.chat.id,
        "🔕 தினசரி வீடியோ அறிவிப்புகள் நிறுத்தப்பட்டுள்ளன.\n(Daily video notifications have been turned off.)",
        priority=2
    )

# ==========================================
# ADMIN APPROVE / REJECT HANDLERS
# ==========================================
@bot.callback_query_handler(func=lambda call: call.data.startswith("approve_") or call.data.startswith("reject_"))
def handle_admin_decision(call):
    if ADMIN_CHAT_ID and str(call.message.chat.id) != str(ADMIN_CHAT_ID):
        try:
            bot.answer_callback_query(call.id, "Unauthorized", show_alert=True)
        except Exception:
            pass
        return

    parts = call.data.split("_", 2)
    if len(parts) != 3:
        return

    action, stage, user_id = parts

    if action == "approve":
        locked = users_collection.find_one_and_update(
            {'_id': user_id, 'pending_submission_id': {'$ne': None}},
            {'$set': {'pending_submission_id': None, 'auto_approve_at': None, 'submitted_at': None}}
        )
        if not locked:
            try:
                bot.answer_callback_query(call.id, "⚠️ Already processed!", show_alert=True)
            except Exception:
                pass
            return

        try:
            bot.answer_callback_query(call.id, "✅ Payment Approved!")
        except Exception:
            pass

        status_label = approve_and_send_link(user_id, stage, status_prefix="✅ APPROVED")

        old_caption = call.message.caption or ""
        enqueue_task(
            bot.edit_message_caption,
            chat_id=call.message.chat.id,
            message_id=call.message.message_id,
            caption=f"{old_caption}\n\n{status_label}",
            reply_markup=None,
            priority=2
        )

    elif action == "reject":
        updated_user = users_collection.find_one_and_update(
            {'_id': user_id, 'pending_submission_id': {'$ne': None}},
            {
                '$inc': {'rejection_count': 1},
                '$set': {
                    'pending_submission_id': None,
                    'auto_approve_at': None,
                    'submitted_at': None,
                    'admin_msg_id': None,
                    'admin_caption': None
                }
            },
            return_document=True
        )
        if not updated_user:
            try:
                bot.answer_callback_query(call.id, "⚠️ Already processed!", show_alert=True)
            except Exception:
                pass
            return

        try:
            bot.answer_callback_query(call.id, "❌ Payment Rejected!")
        except Exception:
            pass

        new_count = updated_user.get('rejection_count', 1)
        remaining = max(0, MAX_SCREENSHOT_ATTEMPTS - new_count)

        if new_count < MAX_SCREENSHOT_ATTEMPTS:
            users_collection.update_one(
                {'_id': user_id},
                {'$set': {'payment_started': True}}
            )
            reject_msg = (
                f"This screenshot is fake or editable.\n"
                f"Please resend the original payment screenshot.\n\n"
                f"⚠️ You have {remaining} attempt(s) remaining (Total {MAX_SCREENSHOT_ATTEMPTS} attempts)."
            )
            enqueue_task(bot.send_message, user_id, reject_msg, priority=1)
            status_label = f"❌ REJECTED (Attempt {new_count}/{MAX_SCREENSHOT_ATTEMPTS})"
        else:
            users_collection.update_one(
                {'_id': user_id},
                {'$set': {'payment_started': False}}
            )
            reject_msg = (
                f"This screenshot is fake or editable.\n"
                f"You have reached the maximum of {MAX_SCREENSHOT_ATTEMPTS} attempts.\n"
                f"Please contact the admin for assistance."
            )
            enqueue_task(
                bot.send_message,
                user_id,
                reject_msg,
                reply_markup=get_contact_admin_markup(),
                priority=1
            )
            status_label = f"❌ REJECTED (Max {MAX_SCREENSHOT_ATTEMPTS}/{MAX_SCREENSHOT_ATTEMPTS} reached)"

        old_caption = call.message.caption or ""
        enqueue_task(
            bot.edit_message_caption,
            chat_id=call.message.chat.id,
            message_id=call.message.message_id,
            caption=f"{old_caption}\n\n{status_label}",
            reply_markup=None,
            priority=2
        )

# ==========================================
# HANDLE PHOTO (FORWARD TO ADMIN + PERSISTENT 10-MIN TIMER)
# ==========================================
@bot.message_handler(content_types=['photo'])
def handle_photo(message):
    chat_id_str = str(message.chat.id)
    current_time = datetime.now(ist).strftime('%Y-%m-%d %H:%M:%S')

    user_check = users_collection.find_one({'_id': chat_id_str})
    if not user_check or not user_check.get('payment_started'):
        return

    rejections = user_check.get('rejection_count', 0)
    if rejections >= MAX_SCREENSHOT_ATTEMPTS:
        enqueue_task(
            bot.reply_to,
            message,
            f"You have reached the maximum of {MAX_SCREENSHOT_ATTEMPTS} screenshot attempts. Please contact the admin.",
            reply_markup=get_contact_admin_markup(),
            priority=1
        )
        return

    stage = user_check.get('payment_stage', 'group1')

    if stage == 'group1' and user_check.get('link_sent'):
        users_collection.update_one({'_id': chat_id_str}, {'$set': {'payment_started': False}})
        return

    submission_id = str(uuid.uuid4())
    now_ts = time.time()
    auto_approve_at = now_ts + AUTO_APPROVE_SECONDS

    user = users_collection.find_one_and_update(
        {'_id': chat_id_str, 'payment_started': True},
        {
            '$set': {
                'payment_started': False,
                'pending_submission_id': submission_id,
                'auto_approve_at': auto_approve_at,
                'submitted_at': now_ts
            }
        }
    )
    if not user:
        return

    enqueue_task(bot.send_chat_action, chat_id_str, 'upload_photo', priority=1)

    referrer_id = user.get('referrer_id')
    if FRIEND_ANBU_ID and referrer_id and str(referrer_id) == str(FRIEND_ANBU_ID):
        source_label = "Friend (Anbu) Referral"
    elif FRIEND_CHAT_ID and referrer_id and str(referrer_id) == str(FRIEND_CHAT_ID):
        source_label = "Friend 1 Referral"
    else:
        source_label = "Direct (Organic)"

    method_label = user.get('payment_method') or 'unknown'
    group_label = "Group 1"
    attempt_num = rejections + 1
    enqueue_task(bot.reply_to, message, "Verifying screenshot. Up to 13 minutes.", priority=1)

    if ADMIN_CHAT_ID:
        username = f"@{message.from_user.username}" if message.from_user.username else "No Username"
        admin_caption = (
            f"📌 Source: {source_label}\n"
            f"💳 Method: {method_label}\n"
            f"🛒 Group: {group_label}\n"
            f"🔢 Attempt: {attempt_num}/{MAX_SCREENSHOT_ATTEMPTS}\n\n"
            f"🆔 User ID: {chat_id_str}\n"
            f"👤 Username: {username}\n"
            f"📅 Date & Time: {current_time}"
        )
        photo_file_id = message.photo[-1].file_id

        def send_to_admin():
            sent = bot.send_photo(
                ADMIN_CHAT_ID,
                photo_file_id,
                caption=admin_caption,
                reply_markup=get_admin_approval_markup(chat_id_str, stage)
            )
            users_collection.update_one(
                {'_id': chat_id_str, 'pending_submission_id': submission_id},
                {'$set': {'admin_msg_id': sent.message_id, 'admin_caption': admin_caption}}
            )

        enqueue_task(send_to_admin, priority=1)

if __name__ == '__main__':
    keep_alive()
    bot.remove_webhook()
    print("Bot is running...")
    bot.infinity_polling(timeout=10, long_polling_timeout=5)
