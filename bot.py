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

PAGE_SIZE = 10

def query(sql, args=()):
    with sqlite3.connect(DB) as db:
        return db.execute(sql, args).fetchall()

query("""CREATE TABLE IF NOT EXISTS products (
    id INTEGER PRIMARY KEY,
    name TEXT,
    price INTEGER,
    photo TEXT
)""")

columns = [r[1] for r in query("PRAGMA table_info(products)")]

if "photo" not in columns:
    query("ALTER TABLE products ADD COLUMN photo TEXT")

if "description" not in columns:
    query("ALTER TABLE products ADD COLUMN description TEXT")

query("""CREATE TABLE IF NOT EXISTS orders (
    id INTEGER PRIMARY KEY,
    user_id INTEGER,
    name TEXT,
    price INTEGER,
    status TEXT DEFAULT 'pending'
)""")

def money(cents):
    return f"{cents / 100:.2f} €"

def is_admin(m):
    return m.chat.type == "private" and m.from_user.id == ADMIN

def get_price(value):
    p = Decimal(value.strip().replace(",", "."))
    if not p.is_finite() or not 0 < p <= 100000:
        raise ValueError()
    cents = int(p * 100)
    if cents < 1 or p * 100 != cents:
        raise ValueError()
    return cents

def main_menu(uid):
    k = types.ReplyKeyboardMarkup(resize_keyboard=True)
    k.row("🛒 شراء المنتجات", "📦 طلباتي")
    k.row("🔥 العروض", "🎧 الدعم الفني")
    k.row("👤 حسابي", "💳 طريقة الدفع")
    if uid == ADMIN:
        k.row("⚙️ لوحة الإدارة")
    return k

def welcome(uid):
    bot.send_message(
        uid,
        "🛍 مرحباً بك في Karim Digital Shop\n\n"
        "💎 متجر الاشتراكات والمنتجات الرقمية\n\n"
        "👇 اختر الخدمة المطلوبة",
        reply_markup=main_menu(uid)
    )

@bot.message_handler(commands=["start"])
def start(m):
    if m.chat.type == "private":
        welcome(m.chat.id)

@bot.message_handler(commands=["admin"])
@bot.message_handler(func=lambda m: m.text == "⚙️ لوحة الإدارة")
def admin(m):
    if not is_admin(m):
        return
    bot.send_message(
        m.chat.id,
        "⚙️ لوحة الإدارة\n\n"
        "/add الاسم | السعر\n"
        "/price الرقم | السعر الجديد\n"
        "/desc الرقم | التفاصيل\n"
        "/delete الرقم\n"
        "/products عرض المنتجات\n"
        "/pending الطلبات المعلقة\n"
        "/approve رقم الطلب\n"
        "/deliver رقم الطلب | التسليم\n\n"
        "📸 أرسل صورة مع الوصف:\n"
        "الاسم | السعر | التفاصيل\n\n"
        "لتغيير الصورة أرسلها مع رقم المنتج فقط."
    )

@bot.message_handler(content_types=["photo"])
def add_photo(m):
    if not is_admin(m):
        return
    try:
        caption = (m.caption or "").strip()
        photo = m.photo[-1].file_id

        if caption.isdigit():
            pid = int(caption)
            rows = query(
                "UPDATE products SET photo=? WHERE id=? RETURNING id",
                (photo, pid)
            )
            if not rows:
                bot.reply_to(m, "❌ المنتج غير موجود")
                return
            bot.reply_to(m, "✅ تم تحديث الصورة")
            return

        parts = caption.split("|", 2)
        name = parts[0].strip()
        price = get_price(parts[1])
        desc = parts[2].strip() if len(parts) == 3 else ""

        if not name or len(name) > 200 or len(desc) > 650:
            raise ValueError()

        pid = query(
            "INSERT INTO products(name,price,photo,description) "
            "VALUES (?,?,?,?) RETURNING id",
            (name, price, photo, desc)
        )[0][0]

        bot.reply_to(
            m,
            f"✅ تم نشر المنتج\n\n"
            f"رقم المنتج: {pid}\n"
            f"{name}\n"
            f"💶 {money(price)}"
        )

    except Exception:
        bot.reply_to(
            m,
            "❌ الصيغة الصحيحة:\n"
            "اسم المنتج | السعر | التفاصيل"
        )

@bot.message_handler(commands=["add", "price", "delete", "desc"])
def manage(m):
    if not is_admin(m):
        return

    try:
        cmd, arg = m.text.split(" ", 1)

        if cmd == "/delete":
            rows = query(
                "DELETE FROM products WHERE id=? RETURNING id",
                (int(arg),)
            )

        elif cmd == "/desc":
            pid, desc = arg.split("|", 1)
            if len(desc.strip()) > 650:
                raise ValueError()
            rows = query(
                "UPDATE products SET description=? WHERE id=? RETURNING id",
                (desc.strip(), int(pid))
            )

        elif cmd == "/price":
            pid, value = arg.split("|", 1)
            rows = query(
                "UPDATE products SET price=? WHERE id=? RETURNING id",
                (get_price(value), int(pid))
            )

        else:
            parts = arg.split("|", 2)
            name = parts[0].strip()
            price = get_price(parts[1])
            desc = parts[2].strip() if len(parts) == 3 else ""

            if not name or len(name) > 200 or len(desc) > 650:
                raise ValueError()

            rows = query(
                "INSERT INTO products(name,price,description) "
                "VALUES (?,?,?) RETURNING id",
                (name, price, desc)
            )

        if not rows:
            bot.reply_to(m, "❌ المنتج غير موجود")
            return

        bot.reply_to(
            m,
            f"✅ تم حفظ التعديل\nرقم المنتج: {rows[0][0]}"
        )

    except Exception:
        bot.reply_to(m, "❌ تحقق من صيغة الأمر")

def show_shop(uid, page=0, message_id=None):
    total = query("SELECT COUNT(*) FROM products")[0][0]
    pages = max(1, (total + PAGE_SIZE - 1) // PAGE_SIZE)
    page = max(0, min(page, pages - 1))

    rows = query(
        "SELECT id,name,price FROM products "
        "ORDER BY id ASC LIMIT ? OFFSET ?",
        (PAGE_SIZE, page * PAGE_SIZE)
    )

    k = types.InlineKeyboardMarkup()

    for pid, name, price in rows:
        k.add(types.InlineKeyboardButton(
            f"{name[:45]} • {money(price)}",
            callback_data=f"product:{pid}:{page}"
        ))

    nav = []

    if page > 0:
        nav.append(types.InlineKeyboardButton(
            "⬅️ السابقة",
            callback_data=f"page:{page-1}"
        ))

    if page + 1 < pages:
        nav.append(types.InlineKeyboardButton(
            "التالية ➡️",
            callback_data=f"page:{page+1}"
        ))

    if nav:
        k.row(*nav)

    k.add(types.InlineKeyboardButton(
        "🏠 القائمة الرئيسية",
        callback_data="home"
    ))

    text = (
        "🛍 المنتجات المتاحة حالياً:\n\n"
        "اختر منتجاً لعرض التفاصيل والشراء 👇\n\n"
        f"📄 صفحة {page+1} من {pages}"
    )

    if not rows:
        text = "لا توجد منتجات حالياً"

    if message_id:
        try:
            bot.edit_message_text(
                text,
                uid,
                message_id,
                reply_markup=k
            )
            return
        except telebot.apihelper.ApiTelegramException:
            pass

    bot.send_message(uid, text, reply_markup=k)

@bot.message_handler(commands=["shop", "offers"])
@bot.message_handler(func=lambda m: m.text in [
    "🛒 شراء المنتجات", "🔥 العروض"
])
def shop(m):
    if m.chat.type == "private":
        show_shop(m.chat.id)

@bot.message_handler(commands=["products"])
def products(m):
    if not is_admin(m):
        return

    rows = query(
        "SELECT id,name,price FROM products ORDER BY id"
    )

    if not rows:
        bot.reply_to(m, "لا توجد منتجات")
        return

    for pid, name, price in rows:
        bot.send_message(
            m.chat.id,
            f"#{pid} - {name}\n💶 {money(price)}"
        )

@bot.callback_query_handler(func=lambda c: c.data and c.data.startswith("page:"))
def change_page(c):
    bot.answer_callback_query(c.id)
    if not c.message or c.message.chat.type != "private":
        return

    show_shop(
        c.from_user.id,
        int(c.data.split(":")[1]),
        c.message.message_id
    )

@bot.callback_query_handler(func=lambda c: c.data and c.data.startswith("product:"))
def product_details(c):
    bot.answer_callback_query(c.id)

    if not c.message or c.message.chat.type != "private":
        return

    _, pid, page = c.data.split(":")
    pid = int(pid)

    rows = query(
        "SELECT name,price,photo,description "
        "FROM products WHERE id=?",
        (pid,)
    )

    if not rows:
        bot.send_message(c.from_user.id, "❌ المنتج غير متوفر")
        return

    name, price, photo, desc = rows[0]

    text = (
        f"💎 {name}\n\n"
        f"{desc or ''}\n\n"
        f"💶 السعر: {money(price)}\n\n"
        "👇 اضغط على شراء الآن"
    )

    k = types.InlineKeyboardMarkup()

    k.add(types.InlineKeyboardButton(
        "🛒 شراء الآن",
        callback_data=f"buy:{pid}"
    ))

    k.add(types.InlineKeyboardButton(
        "🔙 الرجوع للمنتجات",
        callback_data=f"back:{page}"
    ))

    if photo:
        try:
            bot.send_photo(
                c.from_user.id,
                photo,
                caption=text,
                reply_markup=k
            )
            return
        except telebot.apihelper.ApiTelegramException:
            pass

    bot.send_message(
        c.from_user.id,
        text,
        reply_markup=k
    )

@bot.callback_query_handler(func=lambda c: c.data and c.data.startswith("back:"))
def back(c):
    bot.answer_callback_query(c.id)
    if not c.message or c.message.chat.type != "private":
        return
    show_shop(
        c.from_user.id,
        int(c.data.split(":")[1])
    )

@bot.callback_query_handler(func=lambda c: c.data == "home")
def home(c):
    bot.answer_callback_query(c.id)
    if c.message and c.message.chat.type == "private":
        welcome(c.from_user.id)

@bot.callback_query_handler(func=lambda c: c.data and c.data.startswith("buy:"))
def buy(c):
    bot.answer_callback_query(c.id)

    if not c.message or c.message.chat.type != "private":
        return

    pid = int(c.data.split(":")[1])

    rows = query(
        "SELECT name,price FROM products WHERE id=?",
        (pid,)
    )

    if not rows:
        bot.send_message(c.from_user.id, "المنتج غير متوفر")
        return

    name, price = rows[0]

    oid = query(
        "INSERT INTO orders(user_id,name,price) "
        "VALUES (?,?,?) RETURNING id",
        (c.from_user.id, name, price)
    )[0][0]

    bot.send_message(
        c.from_user.id,
        f"📦 طلب رقم {oid}\n\n"
        f"💎 {name}\n"
        f"💶 المبلغ: {money(price)}\n\n"
        f"💳 الدفع عبر PayPal:\n{PAYPAL}\n\n"
        f"أضف رقم الطلب {oid} في ملاحظة الدفع.\n\n"
        "⏳ سيتم تأكيد الطلب بعد التحقق من الدفع."
    )

    bot.send_message(
        ADMIN,
        f"🔔 طلب جديد #{oid}\n"
        f"{name}\n"
        f"{money(price)}\n"
        f"الزبون: {c.from_user.id}"
    )

@bot.message_handler(commands=["orders"])
@bot.message_handler(func=lambda m: m.text == "📦 طلباتي")
def orders(m):
    if m.chat.type != "private":
        return

    rows = query(
        "SELECT id,name,price,status FROM orders "
        "WHERE user_id=? ORDER BY id DESC",
        (m.from_user.id,)
    )

    states = {
        "pending": "⏳ في انتظار الدفع",
        "paid": "✅ تم تأكيد الدفع",
        "delivered": "🎁 تم التسليم"
    }

    if not rows:
        bot.reply_to(m, "لا توجد طلبات")
        return

    for oid, name, price, state in rows:
        bot.send_message(
            m.chat.id,
            f"#{oid} - {name}\n"
            f"{money(price)}\n"
            f"{states.get(state, state)}"
        )

@bot.message_handler(commands=["pending"])
def pending(m):
    if not is_admin(m):
        return

    rows = query(
        "SELECT id,name,price,user_id FROM orders "
        "WHERE status='pending'"
    )

    if not rows:
        bot.reply_to(m, "لا توجد طلبات معلقة")
        return

    for oid, name, price, uid in rows:
        bot.send_message(
            ADMIN,
            f"#{oid} - {name}\n"
            f"{money(price)}\n"
            f"الزبون: {uid}\n"
            f"/approve {oid}"
        )

@bot.message_handler(commands=["approve"])
def approve(m):
    if not is_admin(m):
        return

    try:
        oid = int(m.text.split()[1])

        rows = query(
            "UPDATE orders SET status='paid' "
            "WHERE id=? AND status='pending' "
            "RETURNING user_id",
            (oid,)
        )

        if not rows:
            bot.reply_to(m, "الطلب غير موجود أو مؤكد مسبقاً")
            return

        bot.send_message(
            rows[0][0],
            f"✅ تم تأكيد دفع الطلب #{oid}"
        )

        bot.reply_to(m, "✅ تم تأكيد الطلب")

    except Exception:
        bot.reply_to(m, "تحقق من رقم الطلب وحالته")

@bot.message_handler(commands=["deliver"])
def deliver(m):
    if not is_admin(m):
        return

    try:
        oid, content = m.text.split(" ", 1)[1].split("|", 1)
        oid = int(oid)

        rows = query(
            "SELECT user_id FROM orders "
            "WHERE id=? AND status='paid'",
            (oid,)
        )

        if not rows or not content.strip():
            bot.reply_to(m, "تحقق من الطلب وتأكيد الدفع")
            return

        bot.send_message(
            rows[0][0],
            f"🎁 طلبك رقم {oid}\n\n"
            f"{content.strip()}\n\n"
            "شكراً لثقتك في Karim Digital Shop ❤️"
        )

        query(
            "UPDATE orders SET status='delivered' WHERE id=?",
            (oid,)
        )

        bot.reply_to(m, "✅ تم التسليم")

    except Exception:
        bot.reply_to(m, "تعذر التسليم، تحقق من الطلب")

@bot.message_handler(func=lambda m: True)
def other(m):
    if m.chat.type != "private":
        return

    if m.text == "👤 حسابي":
        bot.reply_to(
            m,
            f"👤 رقم حسابك: {m.from_user.id}"
        )

    elif m.text == "/balance":
        bot.reply_to(m, "نظام الرصيد غير متاح حالياً")

    elif m.text == "💳 طريقة الدفع":
        bot.reply_to(m, "الدفع عبر PayPal بعد اختيار المنتج")

    elif m.text in ["🎧 الدعم الفني", "/support"]:
        bot.reply_to(
            m,
            "أرسل /support متبوعاً برسالتك"
        )

    elif m.text and m.text.startswith("/support "):
        bot.send_message(
            ADMIN,
            f"📩 رسالة دعم من {m.from_user.id}:\n"
            f"{m.text[9:]}"
        )
        bot.reply_to(m, "✅ تم إرسال رسالتك للإدارة")

    else:
        bot.reply_to(m, "اختر خدمة من القائمة /start")

bot.infinity_polling()
