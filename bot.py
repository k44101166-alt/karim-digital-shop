import os
import telebot
from telebot import types

bot = telebot.TeleBot(os.environ["BOT_TOKEN"])

@bot.message_handler(commands=["start"])
def start(message):
    menu = types.ReplyKeyboardMarkup(resize_keyboard=True)
    menu.row("🛒 شراء المنتجات", "💳 شحن الرصيد")
    menu.row("💰 رصيدي", "📦 طلباتي")
    menu.row("🔥 العروض", "🎧 الدعم الفني")
    menu.row("👤 حسابي", "🌐 تغيير اللغة")

    bot.send_message(
        message.chat.id,
        "🛍️ مرحباً بك في Karim Digital Shop\n\n"
        "اختر الخدمة المطلوبة 👇",
        reply_markup=menu
    )

@bot.message_handler(func=lambda message: True)
def reply(message):
    bot.reply_to(message, "⏳ الخدمة قيد التجهيز")

bot.infinity_polling()
