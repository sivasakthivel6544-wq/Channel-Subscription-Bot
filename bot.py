import io
import os
from datetime import datetime
import telebot
from telebot.types import InlineKeyboardMarkup, InlineKeyboardButton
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
    Thread(target=run_web).start()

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
bot = telebot.TeleBot(BOT_TOKEN)

# பயனர்களின் Chat ID மற்றும் தொடக்க தேதியை MongoDB-யில் சேமிக்கும் ஃபங்க்ஷன்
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

# தினசரி ரிமைண்டருக்கான பட்டன் அமைப்பு (Turn Off Reminder பட்டனுடன்)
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
    # லிங்க் அனுப்பப்படாதவர்கள் மற்றும் ரிமைண்டரை ஆஃப் செய்யாதவர்களை மட்டும் எடுக்கும் குவரி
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
        try:
            bot.send_photo(user_id, DAILY_IMAGE_URL, caption=DAILY_CAPTION, reply_markup=markup)
            print(f"Sent to {user_id}")
        except Exception as e:
            print(f"Failed to send to {user_id}: {e}")

# SCHEDULER SETUP (இந்திய நேரம் இரவு 9:30 PM)
scheduler = BackgroundScheduler(timezone=ist)
scheduler.add_job(send_daily_notification, 'cron', hour=21, minute=30)
scheduler.start()

# TEST COMMAND (டெஸ்ட் முடிந்ததும் நீக்கவும்)
@bot.message_handler(commands=['test'])
def test_handler(message):
    print("Test command received")
    send_daily_notification()
    bot.reply_to(message, "Test notification sent!")

# இன்றைய புள்ளிவிவரங்களை (Stats) அட்மின் பார்க்கும் கமாண்ட் (/stats)
@bot.message_handler(commands=['stats'])
def stats_handler(message):
    if ADMIN_CHAT_ID and str(message.chat.id) != str(ADMIN_CHAT_ID):
        return
    today_date = datetime.now(ist).strftime('%Y-%m-%d')

    # பாட்டை ஸ்டார்ட் செய்தவர்கள்
    today_starts = users_collection.count_documents({'start_date': today_date})
    total_starts = users_collection.count_documents({})

    # புக் வாங்கியவர்கள் (லிங்க் அனுப்பப்பட்டவர்கள்)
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
    bot.reply_to(message, stats_msg)

# START COMMAND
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
    
    bot.send_photo(message.chat.id, 'https://i.postimg.cc/QxD4RZbJ/20261216-204455.jpg', caption=caption, reply_markup=markup)

# BUY NOW - QR GENERATION
@bot.callback_query_handler(func=lambda call: call.data == "buy_now")
def handle_buy_now(call):
    bot.answer_callback_query(call.id)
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
    
    bot.send_photo(call.message.chat.id, bio, caption=caption)

# TURN OFF REMINDERS பட்டனை அழுத்தும்போது நடப்பது
@bot.callback_query_handler(func=lambda call: call.data == "disable_reminder")
def handle_disable_reminder(call):
    chat_id_str = str(call.message.chat.id)
    users_collection.update_one(
        {'_id': chat_id_str},
        {'$set': {'reminder_disabled': True}},
        upsert=True
    )
    bot.answer_callback_query(call.id, "Reminders turned off!", show_alert=True)
    bot.send_message(call.message.chat.id, "🔕 தினசரி ரிமைண்டர்கள் நிறுத்தப்பட்டுள்ளன.\n(Daily reminders have been turned off.)")

# HANDLE PHOTO, SAVE BUYER, NOTIFY ADMIN & SEND DOWNLOAD LINK
@bot.message_handler(content_types=['photo'])
def handle_photo(message):
    chat_id_str = str(message.chat.id)
    today_date = datetime.now(ist).strftime('%Y-%m-%d')
    current_time = datetime.now(ist).strftime('%Y-%m-%d %H:%M:%S')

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
    bot.reply_to(message, reply_text)

    # அட்மின் ஐடிக்கு தகவல் அனுப்புதல்
    if ADMIN_CHAT_ID:
        try:
            username = f"@{message.from_user.username}" if message.from_user.username else "No Username"
            admin_msg = (
                f"🛒 New Book Purchase (Link Sent)!\n\n"
                f"🆔 User ID: `{chat_id_str}`\n"
                f"👤 Username: {username}\n"
                f"📅 Date & Time: {current_time}"
            )
            bot.send_message(ADMIN_CHAT_ID, admin_msg, parse_mode="Markdown")
        except Exception as e:
            print(f"Failed to notify admin: {e}")

if __name__ == '__main__':
    keep_alive()
    bot.remove_webhook()
    print("Bot is running...")
    bot.polling(none_stop=True)
