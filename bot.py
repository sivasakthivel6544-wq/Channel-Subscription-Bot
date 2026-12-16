import os
import io
import telebot
from telebot.types import InlineKeyboardMarkup, InlineKeyboardButton
import qrcode
from flask import Flask
from threading import Thread

# RENDER KEEP-ALIVE SERVER
app = Flask(
    ''
)


@app.route('/')
def home():
  return "Bot is running healthy!"


def run_web():
  port = int(os.environ.get('PORT', 10000))
  app.run(host='0.0.0.0', port=port)


def keep_alive():
  Thread(target=run_web).start()


# CONFIGURATION (Render Environment Variables-இல் அமைக்கவும்)
BOT_TOKEN = os.getenv('BOT_TOKEN')
UPI_ID = os.getenv('UPI_ID', 'your_upi_id@upi')
CONTACT_USERNAME = os.getenv('CONTACT_USERNAME', 'your_username')  # @ இல்லாமல் போடவும்
WEBSITE_URL = os.getenv('WEBSITE_URL', 'https://yourwebsite.com')
BOOK_DOWNLOAD_LINK = os.getenv(
    'BOOK_DOWNLOAD_LINK', 'https://yourdownloadlink.com'
)

bot = telebot.TeleBot(BOT_TOKEN)


# START COMMAND
@bot.message_handler(commands=['start'])
def start_handler(message):
  markup = InlineKeyboardMarkup()
  markup.add(
      InlineKeyboardButton("Buy Now", callback_data="buy_now"),
      InlineKeyboardButton("Demo", url=WEBSITE_URL),
  )
  markup.add(
      InlineKeyboardButton(
          "Contact Admin", url=f"https://t.me/{CONTACT_USERNAME}"
      )
  )

  caption = (
      "உங்கள் புத்தகத் தலைப்பு மற்றும் விவரங்கள் இங்கே.\n\n"
      "சிறப்பம்சங்கள்:\n"
      "- எளிமையான விளக்கம்\n"
      "- முழுமையான பயிற்சி\n\n"
      "கட்டணம் செலுத்தி உடனடியாகத் தரவிறக்கம் செய்யுங்கள்."
  )

  bot.send_photo(
      message.chat.id,
      'https://via.placeholder.com/600x400?text=Your+Image+Here',
      caption=caption,
      reply_markup=markup,
  )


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
      f"QR கோடைப் பயன்படுத்தி பணம் செலுத்துங்கள்.\n"
      f"UPI ID: {UPI_ID}\n\n"
      f"பேமெண்ட் செய்த பிறகு அந்த ஸ்கிரீன்ஷாட்டையோ"
      f" அல்லது ஏதேனும் ஒரு புகைப்படத்தையோ இங்கே"
      f" அனுப்புங்கள். உடனடியாக டவுன்லோட் லிங்க் வரும்."
  )

  bot.send_photo(
      call.message.chat.id,
      bio,
      caption=caption,
  )


# HANDLE PHOTO & SEND DOWNLOAD LINK
@bot.message_handler(content_types=['photo'])
def handle_photo(message):
  reply_text = (
      f"நன்றி! உங்கள் கட்டணம் சரிபார்க்கப்பட்டது.\n\n"
      f"புத்தகத்தைத் தரவிறக்கம் செய்யக் கீழ்வரும் லிங்கைப்"
      f" பயன்படுத்துங்கள்:\n{BOOK_DOWNLOAD_LINK}"
  )
  bot.reply_to(message, reply_text)


if __name__ == '__main__':
  keep_alive()
  bot.remove_webhook()
  print("Bot is running...")
  bot.infinity_polling()
