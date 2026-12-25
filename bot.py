import io
import os
import time
import uuid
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
FRIEND_CHAT_ID = os.getenv('FRIEND_CHAT_ID')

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

# Group 3 Settings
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

# ==========================================
# REFERRAL SYSTEM SETTINGS
# ==========================================
EVERY_MONTH_LINK = os.getenv('EVERY_MONTH_LINK', 'https://your_monthly_group_link.com')
REFERRAL_IMAGE_URL = os.getenv('REFERRAL_IMAGE_URL', 'https://i.postimg.cc/QxD4RZbJ/20261216-204455.jpg')
REFERRAL_CAPTION = (
    "🎁 Special Referral Program!\n\n"
    "உங்களுடைய பிரத்யேக ரெஃபரல் லிங்கை நண்பர்களுக்குப் பகிரவும்.\n"
    "ஒவ்வொரு 25 ரெஃபரல்களுக்கும் 1 மாதம் இலவசமாகப் புதிய டெய்லி குரூப் லிங்க் கிடைக்கும்!\n"
    "1000 ரெஃபரல்கள் எட்டினால் Lifetime Membership இலவசம்!\n\n"
    "Share your unique referral link with friends.\n"
    "Get 1 month free Daily Group link for every 25 referrals!\n"
    "Reach 1000 referrals for Lifetime Membership!"
)
REFERRAL_COST = 25
LIFETIME_THRESHOLD = 1000
FRIEND_COMMISSION_PER_G1 = 60  # Rs. 60 per Group 1 purchase
MAX_SCREENSHOT_ATTEMPTS = 3
AUTO_APPROVE_SECONDS = 600  # 10 minutes
REFERRAL_DELAY_SECONDS = 3600  # 1 hour

# MONGO DB SETUP
MONGO_URI = os.getenv('MONGO_URI')
client = MongoClient(MONGO_URI)
db = client['bot_database']
users_collection = db['users']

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
                print("[BLOCKED 403] User blocked the bot. Skipping.")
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
def save_user(chat_id, referrer_id=None):
    chat_id_str = str(chat_id)
    today_date = datetime.now(ist).strftime('%Y-%m-%d')
    existing = users_collection.find_one({'_id': chat_id_str})

    if not existing:
        is_valid_ref = bool(referrer_id and str(referrer_id) != chat_id_str)
        doc = {
            '_id': chat_id_str,
            'chat_id': chat_id_str,
            'link_sent': False,
            'reminder_disabled': False,
            'group2_link_sent': False,
            'group2_reminder_disabled': False,
            'group3_link_sent': False,
            'group3_reminder_disabled': False,
            'payment_stage': 'group1',
            'payment_started': False,
            'pending_submission_id': None,
            'auto_approve_at': None,
            'admin_msg_id': None,
            'admin_caption': None,
            'referral_info_at': None,
            'referral_info_sent': False,
            'rejection_count': 0,
            'start_date': today_date,
            'source': 'referral' if is_valid_ref else 'direct',
            'referrer_id': str(referrer_id) if is_valid_ref else None,
            'total_referrals': 0,
            'referral_balance': 0,
            'deducted_months': 0,
            'is_lifetime': False,
            'last_monthly_link_month': None
        }
        users_collection.insert_one(doc)
        if is_valid_ref:
            credit_referrer(str(referrer_id))

def credit_referrer(referrer_id):
    # Skip normal referral rewards/monthly link deductions for FRIEND_CHAT_ID
    if FRIEND_CHAT_ID and str(referrer_id) == str(FRIEND_CHAT_ID):
        users_collection.find_one_and_update(
            {'_id': referrer_id},
            {'$inc': {'total_referrals': 1}}
        )
        return

    current_month = datetime.now(ist).strftime('%Y-%m')
    updated = users_collection.find_one_and_update(
        {'_id': referrer_id},
        {'$inc': {'total_referrals': 1, 'referral_balance': 1}},
        return_document=True
    )
    if not updated:
        return

    total_refs = updated.get('total_referrals', 0)
    balance = updated.get('referral_balance', 0)
    is_lifetime = updated.get('is_lifetime', False)
    last_month = updated.get('last_monthly_link_month')

    if total_refs >= LIFETIME_THRESHOLD and not is_lifetime:
        users_collection.update_one(
            {'_id': referrer_id},
            {'$set': {'is_lifetime': True}}
        )
        enqueue_task(
            bot.send_message,
            referrer_id,
            "🎉 Congratulations! You have reached 1,000 referrals!\n"
            "You are now upgraded to LIFETIME MEMBERSHIP. No more monthly referral deductions!\n\n"
            f"🔗 Monthly Group Link: {EVERY_MONTH_LINK}",
            priority=2
        )
        return

    if not is_lifetime and last_month != current_month and balance >= REFERRAL_COST:
        users_collection.update_one(
            {'_id': referrer_id},
            {
                '$inc': {'referral_balance': -REFERRAL_COST, 'deducted_months': 1},
                '$set': {'last_monthly_link_month': current_month}
            }
        )
        enqueue_task(
            bot.send_message,
            referrer_id,
            f"🎉 Congrats! You reached {REFERRAL_COST} referrals!\n"
            f"Here is your Daily Group link for this month:\n{EVERY_MONTH_LINK}",
            priority=2
        )

# MARKUPS
def get_main_markup():
    markup = InlineKeyboardMarkup()
    markup.add(InlineKeyboardButton("💸 Buy Now", callback_data="buy_now"))
    markup.add(InlineKeyboardButton("📹 Demo Videos", url=WEBSITE_URL))
    markup.add(InlineKeyboardButton("💬 Message Admin", url=f"https://t.me/{CONTACT_USERNAME}"))
    return markup

def get_friend_markup():
    markup = InlineKeyboardMarkup()
    markup.add(InlineKeyboardButton("📊 Daily Report", callback_data="friend_daily_report"))
    return markup

def get_reminder_markup():
    markup = InlineKeyboardMarkup()
    markup.add(InlineKeyboardButton("💸 Buy Now", callback_data="buy_now"))
    markup.add(InlineKeyboardButton("📹 Demo Videos", url=WEBSITE_URL))
    markup.add(InlineKeyboardButton("💬 Message Admin", url=f"https://t.me/{CONTACT_USERNAME}"))
    markup.add(InlineKeyboardButton("🔕 Turn Off Reminders", callback_data="disable_reminder"))
    return markup

def get_group2_markup():
    markup = InlineKeyboardMarkup()
    markup.add(InlineKeyboardButton("💸 Buy Now", callback_data="buy_now_group2"))
    markup.add(InlineKeyboardButton("💬 Message Admin", url=f"https://t.me/{CONTACT_USERNAME}"))
    markup.add(InlineKeyboardButton("🔕 Stop Notifications", callback_data="stop_group2_notif"))
    return markup

def get_group3_markup():
    markup = InlineKeyboardMarkup()
    markup.add(InlineKeyboardButton("💸 Buy Now", callback_data="buy_now_group3"))
    markup.add(InlineKeyboardButton("💬 Message Admin", url=f"https://t.me/{CONTACT_USERNAME}"))
    markup.add(InlineKeyboardButton("🔕 Stop Notifications", callback_data="stop_group3_notif"))
    return markup

def get_referral_markup():
    markup = InlineKeyboardMarkup()
    markup.add(InlineKeyboardButton("🔗 Your Referral Link", callback_data="my_ref_link"))
    markup.add(InlineKeyboardButton("📊 Total Referral & Expiry Date", callback_data="my_ref_stats"))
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
    now_ts = time.time()

    if stage == 'group3':
        users_collection.update_one(
            {'_id': user_id},
            {
                '$set': {
                    'chat_id': user_id,
                    'group3_link_sent': True,
                    'group3_purchase_date': today_date,
                    'group3_purchase_time': current_time,
                    'rejection_count': 0,
                    'pending_submission_id': None,
                    'auto_approve_at': None,
                    'admin_msg_id': None,
                    'admin_caption': None
                }
            },
            upsert=True
        )
        reply_text = (
            f"💎 Welcome to Main Group-3!\n\n"
            f"Telegram's rules and policies are very strict right now. The group could be deleted or banned at any time, so please watch all videos quickly \n{GROUP3_LINK}"
        )
        status_label = f"{status_prefix} (Group 3 Link Sent)"

    elif stage == 'group2':
        users_collection.update_one(
            {'_id': user_id},
            {
                '$set': {
                    'chat_id': user_id,
                    'group2_link_sent': True,
                    'group2_purchase_date': today_date,
                    'group2_purchase_time': current_time,
                    'rejection_count': 0,
                    'pending_submission_id': None,
                    'auto_approve_at': None,
                    'admin_msg_id': None,
                    'admin_caption': None
                }
            },
            upsert=True
        )
        reply_text = (
            f"🔥 Welcome to Main Group-2!\n\n"
            f"Telegram's rules and policies are very strict right now. The group could be deleted or banned at any time, so please watch all videos quickly \n{GROUP2_LINK}"
        )
        status_label = f"{status_prefix} (Group 2 Link Sent)"

    else:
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
                    'admin_msg_id': None,
                    'admin_caption': None,
                    'referral_info_at': now_ts + REFERRAL_DELAY_SECONDS,
                    'referral_info_sent': False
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
        status_label = f"{status_prefix} (Group 1 Link Sent)"

    enqueue_task(bot.send_message, user_id, reply_text, priority=1)
    return status_label

def check_pending_timers():
    """Runs every 1 minute to process 10-min auto-approvals & 1-hr referral promos safely across restarts."""
    now_ts = time.time()

    # 1. Check 10-minute auto-approve deadlines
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

        # Atomic lock to prevent duplicate link sending if admin clicks Approve at the same moment
        locked = users_collection.find_one_and_update(
            {'_id': user_id, 'pending_submission_id': sub_id},
            {'$set': {'pending_submission_id': None, 'auto_approve_at': None}}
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

    # 2. Check 1-hour delayed referral promo messages
    ref_due_users = list(users_collection.find({
        'referral_info_sent': False,
        'referral_info_at': {'$ne': None, '$lte': now_ts}
    }))

    for user in ref_due_users:
        user_id = user['_id']
        locked = users_collection.find_one_and_update(
            {'_id': user_id, 'referral_info_sent': False},
            {'$set': {'referral_info_sent': True, 'referral_info_at': None}}
        )
        if not locked:
            continue

        enqueue_task(
            bot.send_photo,
            user_id,
            REFERRAL_IMAGE_URL,
            caption=REFERRAL_CAPTION,
            reply_markup=get_referral_markup(),
            priority=2
        )

# ==========================================
# DAILY & MONTHLY NOTIFICATION JOBS
# ==========================================
def send_daily_notification():
    print("Daily job started")
    today_dt = datetime.now(ist).date()

    # 1. Group 1 reminder
    query_g1 = {
        'link_sent': {'$ne': True},
        'reminder_disabled': {'$ne': True}
    }
    users_g1 = list(users_collection.find(query_g1))
    print(f"Eligible users for Group 1 reminder: {len(users_g1)}")
    
    markup_g1 = get_reminder_markup()
    for user in users_g1:
        if FRIEND_CHAT_ID and str(user.get('chat_id')) == str(FRIEND_CHAT_ID):
            continue
        enqueue_task(
            bot.send_photo,
            user['chat_id'],
            DAILY_IMAGE_URL,
            caption=DAILY_CAPTION,
            reply_markup=markup_g1,
            priority=3
        )

    # 2. Group 2 offer (2 days after G1)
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

    # 3. Group 3 offer (3 days after G2)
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

def send_monthly_referral_links():
    print("Monthly referral job started")
    current_month = datetime.now(ist).strftime('%Y-%m')
    users = list(users_collection.find({'$or': [{'link_sent': True}, {'total_referrals': {'$gt': 0}}]}))

    for user in users:
        chat_id = user['chat_id']
        if FRIEND_CHAT_ID and str(chat_id) == str(FRIEND_CHAT_ID):
            continue
        is_lifetime = user.get('is_lifetime', False)
        balance = user.get('referral_balance', 0)

        if is_lifetime:
            enqueue_task(
                bot.send_message,
                chat_id,
                f"👑 Lifetime Member Monthly Link ({current_month}):\n{EVERY_MONTH_LINK}",
                priority=3
            )
            users_collection.update_one(
                {'_id': user['_id']},
                {'$set': {'last_monthly_link_month': current_month}}
            )
        elif balance >= REFERRAL_COST:
            users_collection.update_one(
                {'_id': user['_id']},
                {
                    '$inc': {'referral_balance': -REFERRAL_COST, 'deducted_months': 1},
                    '$set': {'last_monthly_link_month': current_month}
                }
            )
            enqueue_task(
                bot.send_message,
                chat_id,
                f"🎁 Monthly Daily Group Link ({current_month}):\n{EVERY_MONTH_LINK}\n\n"
                f"ℹ️ 25 referrals deducted. Remaining balance: {balance - REFERRAL_COST}",
                priority=3
            )
        else:
            if user.get('total_referrals', 0) > 0:
                enqueue_task(
                    bot.send_message,
                    chat_id,
                    "⚠️ You have low balance referrals. Please refer and get link.",
                    priority=3
                )

scheduler = BackgroundScheduler(timezone=ist)
scheduler.add_job(send_daily_notification, 'cron', hour=21, minute=30)
scheduler.add_job(send_monthly_referral_links, 'cron', day=1, hour=9, minute=0)
scheduler.add_job(check_pending_timers, 'interval', minutes=1)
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

@bot.message_handler(commands=['friend_referral'])
def friend_referral_admin_handler(message):
    if ADMIN_CHAT_ID and str(message.chat.id) != str(ADMIN_CHAT_ID):
        return
    if not FRIEND_CHAT_ID:
        enqueue_task(bot.reply_to, message, "⚠️ FRIEND_CHAT_ID is not set in Render environment variables.", priority=2)
        return

    f_id = str(FRIEND_CHAT_ID)
    f_starts = users_collection.count_documents({'referrer_id': f_id})
    f_g1 = users_collection.count_documents({'referrer_id': f_id, 'link_sent': True})
    f_g2 = users_collection.count_documents({'referrer_id': f_id, 'group2_link_sent': True})
    f_g3 = users_collection.count_documents({'referrer_id': f_id, 'group3_link_sent': True})

    msg = (
        f"📊 Friend Referral Report:\n\n"
        f"🆔 Friend Chat ID: {f_id}\n"
        f"• Bot Starts: {f_starts}\n"
        f"• Group 1 Buyers: {f_g1}\n"
        f"• Group 2 Buyers: {f_g2}\n"
        f"• Group 3 Buyers: {f_g3}"
    )
    enqueue_task(bot.reply_to, message, msg, priority=2)

@bot.message_handler(commands=['referral'])
def referral_stats_handler(message):
    if ADMIN_CHAT_ID and str(message.chat.id) != str(ADMIN_CHAT_ID):
        return

    ref_query = {'source': 'referral'}
    if FRIEND_CHAT_ID:
        ref_query['referrer_id'] = {'$ne': str(FRIEND_CHAT_ID)}

    ref_starts = users_collection.count_documents(ref_query)
    ref_g1 = users_collection.count_documents({**ref_query, 'link_sent': True})
    ref_g2 = users_collection.count_documents({**ref_query, 'group2_link_sent': True})
    ref_g3 = users_collection.count_documents({**ref_query, 'group3_link_sent': True})

    dir_starts = users_collection.count_documents({'source': {'$ne': 'referral'}})
    dir_g1 = users_collection.count_documents({'source': {'$ne': 'referral'}, 'link_sent': True})
    dir_g2 = users_collection.count_documents({'source': {'$ne': 'referral'}, 'group2_link_sent': True})
    dir_g3 = users_collection.count_documents({'source': {'$ne': 'referral'}, 'group3_link_sent': True})

    lifetime_count = users_collection.count_documents({'is_lifetime': True})

    msg = (
        f"📊 Source-wise Referral Report\n\n"
        f"🔗 VIA REFERRAL (Excluding Friend):\n"
        f"• Bot Starts: {ref_starts}\n"
        f"• Group 1 Buyers: {ref_g1}\n"
        f"• Group 2 Buyers: {ref_g2}\n"
        f"• Group 3 Buyers: {ref_g3}\n\n"
        f"🌐 DIRECT (Organic):\n"
        f"• Bot Starts: {dir_starts}\n"
        f"• Group 1 Buyers: {dir_g1}\n"
        f"• Group 2 Buyers: {dir_g2}\n"
        f"• Group 3 Buyers: {dir_g3}\n\n"
        f"👑 Lifetime Members (1000+ refs): {lifetime_count}"
    )
    enqueue_task(bot.reply_to, message, msg, priority=2)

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
    chat_id_str = str(message.chat.id)

    # Special menu for FRIEND_CHAT_ID
    if FRIEND_CHAT_ID and chat_id_str == str(FRIEND_CHAT_ID):
        save_user(message.chat.id, referrer_id=None)
        enqueue_task(
            bot.send_message,
            message.chat.id,
            "👋 Welcome! Choose an option below:",
            reply_markup=get_friend_markup(),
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

# ==========================================
# CALLBACK HANDLERS (QR & BUTTONS)
# ==========================================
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
        if i == 0:
            label = f"Today ({d_str})"
        elif i == 1:
            label = f"Yesterday ({d_str})"
        else:
            label = d_str
        lines.append(f"• {label}: ₹{income}")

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

def handle_buy_now_stage(call, stage, price):
    try:
        bot.answer_callback_query(call.id)
    except Exception:
        pass
    chat_id_str = str(call.message.chat.id)
    user = users_collection.find_one({'_id': chat_id_str}) or {}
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

    users_collection.update_one(
        {'_id': chat_id_str},
        {'$set': {'payment_stage': stage, 'payment_started': True}},
        upsert=True
    )
    send_qr_code(call.message.chat.id, price)

@bot.callback_query_handler(func=lambda call: call.data == "buy_now")
def handle_buy_now(call):
    handle_buy_now_stage(call, 'group1', "299")

@bot.callback_query_handler(func=lambda call: call.data == "buy_now_group2")
def handle_buy_now_group2(call):
    handle_buy_now_stage(call, 'group2', GROUP2_PRICE)

@bot.callback_query_handler(func=lambda call: call.data == "buy_now_group3")
def handle_buy_now_group3(call):
    handle_buy_now_stage(call, 'group3', GROUP3_PRICE)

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

# Your Referral Link button
@bot.callback_query_handler(func=lambda call: call.data == "my_ref_link")
def handle_my_ref_link(call):
    try:
        bot.answer_callback_query(call.id)
    except Exception:
        pass
    chat_id_str = str(call.message.chat.id)
    ref_link = f"https://t.me/{BOT_USERNAME}?start=ref_{chat_id_str}"
    enqueue_task(
        bot.send_message,
        call.message.chat.id,
        f"கீழே உள்ள லிங்க்கை பயன்படுத்தி நண்பர்களை சேர்க்கவும்\n\n{ref_link}",
        priority=1
    )

# Total Referral & Expiry Date button
@bot.callback_query_handler(func=lambda call: call.data == "my_ref_stats")
def handle_my_ref_stats(call):
    try:
        bot.answer_callback_query(call.id)
    except Exception:
        pass
    chat_id_str = str(call.message.chat.id)
    user = users_collection.find_one({'_id': chat_id_str}) or {}
    total_refs = user.get('total_referrals', 0)
    balance = user.get('referral_balance', 0)
    is_lifetime = user.get('is_lifetime', False)

    if is_lifetime:
        expiry_text = "Lifetime Membership 👑"
    else:
        months_left = balance // REFERRAL_COST
        expiry_text = f"{months_left} Month(s)"

    msg = (
        f"📊 Your Referral Status:\n\n"
        f"👥 Total Referrals: {total_refs}\n"
        f"💰 Balance Referrals: {balance}\n"
        f"⏳ Validity / Expiry: {expiry_text}"
    )
    enqueue_task(bot.send_message, call.message.chat.id, msg, priority=1)

# ==========================================
# ADMIN APPROVE / REJECT HANDLERS
# ==========================================
@bot.callback_query_handler(func=lambda call: call.data.startswith("approve_") or call.data.startswith("reject_"))
def handle_admin_decision(call):
    if ADMIN_CHAT_ID and str(call.message.chat.id) != str(ADMIN_CHAT_ID):
        return

    parts = call.data.split("_", 2)
    if len(parts) != 3:
        return

    action, stage, user_id = parts

    if action == "approve":
        # Atomic check to prevent duplicate approvals/links
        locked = users_collection.find_one_and_update(
            {'_id': user_id, 'pending_submission_id': {'$ne': None}},
            {'$set': {'pending_submission_id': None, 'auto_approve_at': None}}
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
        # Atomic check to prevent double-rejection or rejecting an auto-approved submission
        updated_user = users_collection.find_one_and_update(
            {'_id': user_id, 'pending_submission_id': {'$ne': None}},
            {
                '$inc': {'rejection_count': 1},
                '$set': {
                    'pending_submission_id': None,
                    'auto_approve_at': None,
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
            enqueue_task(
                bot.send_message,
                user_id,
                reject_msg,
                priority=1
            )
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

    # Prevent duplicate link sending if user already owns this stage
    if (stage == 'group1' and user_check.get('link_sent')) or \
       (stage == 'group2' and user_check.get('group2_link_sent')) or \
       (stage == 'group3' and user_check.get('group3_link_sent')):
        users_collection.update_one({'_id': chat_id_str}, {'$set': {'payment_started': False}})
        return

    submission_id = str(uuid.uuid4())
    auto_approve_at = time.time() + AUTO_APPROVE_SECONDS

    user = users_collection.find_one_and_update(
        {'_id': chat_id_str, 'payment_started': True},
        {
            '$set': {
                'payment_started': False,
                'pending_submission_id': submission_id,
                'auto_approve_at': auto_approve_at
            }
        }
    )
    if not user:
        return

    enqueue_task(bot.send_chat_action, chat_id_str, 'upload_photo', priority=1)

    referrer_id = user.get('referrer_id')
    if FRIEND_CHAT_ID and referrer_id and str(referrer_id) == str(FRIEND_CHAT_ID):
        source_label = "Friend Referral"
    elif referrer_id or user.get('source') == 'referral':
        source_label = "Your Referral"
    else:
        source_label = "Direct (Organic)"

    if stage == 'group3':
        group_label = "Group 3"
    elif stage == 'group2':
        group_label = "Group 2"
    else:
        group_label = "Group 1"

    attempt_num = rejections + 1
    enqueue_task(bot.reply_to, message, "Verifying screenshot. Up to 10 minutes.", priority=1)

    if ADMIN_CHAT_ID:
        username = f"@{message.from_user.username}" if message.from_user.username else "No Username"
        admin_caption = (
            f"📌 Source: {source_label}\n"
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
