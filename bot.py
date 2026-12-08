import os
import sqlite3
import telebot
from telebot import types
from decimal import Decimal

bot = telebot.TeleBot(os.environ["BOT_TOKEN"])
ADMIN = int(os.environ["ADMIN_ID"])
PAYPAL = os.environ["PAYPAL_EMAIL"]
DB = os.path.join(
    os.getenv("RAILWAY_VOLUME_MOUNT_PATH", "."),
    "shop.db"
)

def query(sql, args=()):
    with sqlite3.connect(DB) as db:
        cur = db.execute(sql, args)
        return cur.fetchall()

query("""CREATE TABLE IF NOT EXISTS products (
    id INTEGER PRIMARY KEY,
    name TEXT,
    price INTEGER
)""")

query("""CREATE TABLE IF NOT EXISTS orders (
    id INTEGER PRIMARY KEY,
    user_id INTEGER,
    name TEXT,
    price INTEGER,
    status TEXT DEFAULT 'pending'
)""")

def money(cents):
    return f"{cents / 100:.2f} EUR"

def is_admin(m):
    return m.chat.type == "private" and m.from_user.id == ADMIN

@bot.message_handler(commands=["start"])
def start(m):
    if m.chat.type != "private":
        return
    k = types.ReplyKeyboardMarkup(resize_keyboard=True)
    k.row("🛒 شراء المنتجات", "📦 طلباتي")
    k.row("🔥 العروض", "🎧 الدعم الفني")
    k.row("👤 حسابي", "💳 طريقة الدفع")
    if is_admin(m):
        k.row("⚙️ لوحة الإدارة")
    bot.send_message(
        m.chat.id,
        "🛍 مرحباً بك في Karim Digital Shop\n\nاختر الخدمة المطلوبة 👇",
        reply_markup=k
    )

@bot.message_handler(commands=["admin"])
@bot.message_handler(func=lambda m: m.text == "⚙️ لوحة الإدارة")
def admin(m):
    if not is_admin(m):
        return
    bot.send_message(m.chat.id,
        "⚙️ لوحة الإدارة\n\n"
        "/add اسم المنتج | السعر\n"
        "/price رقم المنتج | السعر الجديد\n"
        "/delete رقم المنتج\n"
        "/products عرض المنتجات\n"
        "/pending الطلبات المعلقة\n"
        "/approve رقم الطلب\n"
        "/deliver رقم الطلب | تفاصيل التسليم"
    )

@bot.message_handler(commands=["add", "price", "delete"])
def manage(m):
    if not is_admin(m):
        return
    try:
        cmd, arg = m.text.split(" ", 1)
        if cmd == "/delete":
            query("DELETE FROM products WHERE id=?", (int(arg),))
        else:
            name, value = arg.split("|", 1)
            price = Decimal(value.strip().replace(",", "."))
            if not price.is_finite() or not 0 < price <= 100000:
                raise ValueError()
            cents = int(price * 100)
            if cents < 1:
                raise ValueError()
            if cmd == "/add":
                if not name.strip() or len(name) > 200:
                    raise ValueError()
                query("INSERT INTO products(name,price) VALUES (?,?)",
                      (name.strip(), cents))
            else:
                query("UPDATE products SET price=? WHERE id=?",
                      (cents, int(name)))
        bot.reply_to(m, "✅ تم حفظ التعديل")
    except Exception:
        bot.reply_to(m, "❌ تحقق من صيغة الأمر")

@bot.message_handler(commands=["shop", "products", "offers"])
@bot.message_handler(func=lambda m: m.text in ["🛒 شراء المنتجات", "🔥 العروض"])
def shop(m):
    if m.chat.type != "private":
        return
    rows = query("SELECT id,name,price FROM products")
    if not rows:
        bot.reply_to(m, "لا توجد منتجات حالياً")
    for pid, name, price in rows:
        k = types.InlineKeyboardMarkup()
        k.add(types.InlineKeyboardButton(
            "🛒 طلب المنتج", callback_data=f"buy:{pid}"
        ))
        bot.send_message(m.chat.id,
            f"#{pid}\n{name}\n💶 {money(price)}",
            reply_markup=k)

@bot.callback_query_handler(func=lambda c: c.data.startswith("buy:"))
def buy(c):
    bot.answer_callback_query(c.id)
    if c.message.chat.type != "private":
        return
    rows = query("SELECT name,price FROM products WHERE id=?",
                 (int(c.data.split(":")[1]),))
    if not rows:
        bot.send_message(c.from_user.id, "المنتج غير متوفر")
        return
    name, price = rows[0]
    oid = query(
        "INSERT INTO orders(user_id,name,price) VALUES (?,?,?) RETURNING id",
        (c.from_user.id, name, price)
    )[0][0]
    bot.send_message(c.from_user.id,
        f"📦 طلب رقم {oid}\n{name}\n"
        f"المبلغ: {money(price)}\n\n"
        f"ادفع عبر PayPal إلى:\n{PAYPAL}\n\n"
        f"أضف رقم الطلب {oid} في ملاحظة الدفع.\n"
        "سيتم تأكيد الطلب بعد التحقق من وصول الدفع.")
    bot.send_message(ADMIN,
        f"🔔 طلب جديد #{oid}\n{name}\n"
        f"{money(price)}\n"
        f"الزبون: {c.from_user.id}")

@bot.message_handler(commands=["orders"])
@bot.message_handler(func=lambda m: m.text == "📦 طلباتي")
def orders(m):
    if m.chat.type != "private":
        return
    rows = query(
        "SELECT id,name,price,status FROM orders WHERE user_id=?",
        (m.from_user.id,)
    )
    status = {
        "pending": "في انتظار الدفع",
        "paid": "تم تأكيد الدفع",
        "delivered": "تم التسليم"
    }
    if not rows:
        bot.reply_to(m, "لا توجد طلبات")
    for oid, name, price, state in rows:
        bot.send_message(m.chat.id,
            f"#{oid} - {name}\n{money(price)}\n{status[state]}")

@bot.message_handler(commands=["pending"])
def pending(m):
    if not is_admin(m):
        return
    rows = query("SELECT id,name,price,user_id FROM orders WHERE status='pending'")
    if not rows:
        bot.reply_to(m, "لا توجد طلبات معلقة")
    for oid, name, price, uid in rows:
        bot.send_message(ADMIN,
            f"#{oid} - {name}\n{money(price)}\n"
            f"الزبون: {uid}\n/approve {oid}")

@bot.message_handler(commands=["approve"])
def approve(m):
    if not is_admin(m):
        return
    try:
        oid = int(m.text.split()[1])
        rows = query(
            "UPDATE orders SET status='paid' WHERE id=? AND status='pending' RETURNING user_id",
            (oid,)
        )
        if not rows:
            bot.reply_to(m, "الطلب غير موجود أو مؤكد مسبقاً")
            return
        bot.send_message(rows[0][0], f"✅ تم تأكيد دفع الطلب #{oid}")
        bot.reply_to(m, "تم تأكيد الطلب")
    except Exception:
        bot.reply_to(m, "تحقق من رقم الطلب وحالته")

@bot.message_handler(commands=["deliver"])
def deliver(m):
    if not is_admin(m):
        return
    try:
        oid, content = m.text.split(" ", 1)[1].split("|", 1)
        oid = int(oid)
        rows = query("SELECT user_id FROM orders WHERE id=? AND status='paid'", (oid,))
        if not rows or not content.strip():
            bot.reply_to(m, "تحقق من الطلب وتأكيد الدفع")
            return
        bot.send_message(rows[0][0],
            f"🎁 طلبك رقم {oid}\n{content.strip()}")
        query("UPDATE orders SET status='delivered' WHERE id=?", (oid,))
        bot.reply_to(m, "✅ تم التسليم")
    except Exception:
        bot.reply_to(m, "تعذر التسليم، تحقق من الطلب")

@bot.message_handler(func=lambda m: True)
def other(m):
    if m.chat.type != "private":
        return
    if m.text == "👤 حسابي":
        bot.reply_to(m, f"رقم حسابك: {m.from_user.id}")
    elif m.text == "💳 طريقة الدفع":
        bot.reply_to(m, "الدفع عبر PayPal بعد اختيار المنتج")
    elif m.text in ["🎧 الدعم الفني", "/support"]:
        bot.reply_to(m, "أرسل /support متبوعاً برسالتك")
    elif m.text and m.text.startswith("/support "):
        bot.send_message(ADMIN,
            f"رسالة دعم من {m.from_user.id}:\n{m.text[9:]}")
        bot.reply_to(m, "تم إرسال رسالتك للإدارة")
    else:
        bot.reply_to(m, "اختر خدمة من القائمة /start")

bot.infinity_polling()
