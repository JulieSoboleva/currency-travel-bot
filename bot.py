"""
Telegram-бот: кошелёк путешественника, api.exchangerate.host/convert, SQLite.
"""
from __future__ import annotations

import os
import re
import telebot
from telebot import types
from telebot.custom_filters import StateFilter
from telebot.states import State, StatesGroup
from telebot.storage import StateMemoryStorage
from dotenv import load_dotenv

import current_api
import db
from country_mapping import currency_ru_name, resolve_country_to_currency

load_dotenv()
TOKEN = os.getenv("TELEGRAM_BOT_TOKEN", "").strip()
if not TOKEN:
    raise SystemExit("Задайте TELEGRAM_BOT_TOKEN в .env")

state_storage = StateMemoryStorage()
bot = telebot.TeleBot(TOKEN, state_storage=state_storage)
bot.add_custom_filter(StateFilter(bot))

PENDING_EXPENSE: dict[int, dict] = {}


class NewTrip(StatesGroup):
    departure = State()
    destination = State()
    rate_confirm = State()
    manual_rate = State()
    initial_amount = State()


class SetRateFlow(StatesGroup):
    waiting = State()


def parse_amount(s: str) -> float | None:
    if s is None or not str(s).strip():
        return None
    t = "".join(str(s).replace("\u00a0", " ").split())
    if t.count(",") == 1 and "." not in t:
        t = t.replace(",", ".", 1)
    else:
        t = t.replace(",", "")
    try:
        v = float(t)
    except ValueError:
        return None
    if v != v or v < 0:  # nan
        return None
    return v


def is_only_number(s: str) -> bool:
    t = "".join(s.strip().split())
    if not t or len(t) > 30:
        return False
    if re.fullmatch(r"^-?(\d+([.,]\d+)?|\d*[.,]\d+)$", t) is None:
        return False
    return parse_amount(s) is not None


def fmt_amount(x: float) -> str:
    ax = float(x)
    if abs(ax - int(round(ax))) < 1e-6:
        s = f"{int(round(ax)):,}".replace(",", " ")
    else:
        s = f"{ax:,.2f}".replace(",", " ")
    return s


def fmt_rate(x: float) -> str:
    """Сколько единиц валюты назначения в 1 ед. домашней (1 RUB = … CNY)."""
    v = float(x)
    if v != v:  # nan
        return "0.0000"
    if abs(v) < 1e-30:
        return "0.0000"
    if 0 < abs(v) < 0.0001:
        return f"{v:.6f}"
    return f"{v:.4f}"


def main_menu_kb() -> types.InlineKeyboardMarkup:
    kb = types.InlineKeyboardMarkup()
    kb.row(
        types.InlineKeyboardButton("➕ Создать новое путешествие", callback_data="m:new"),
    )
    kb.row(
        types.InlineKeyboardButton("🧳 Мои путешествия", callback_data="m:trips"),
        types.InlineKeyboardButton("💰 Баланс", callback_data="m:bal"),
    )
    kb.row(
        types.InlineKeyboardButton("📝 История расходов", callback_data="m:hist"),
        types.InlineKeyboardButton("⚙ Изменить курс", callback_data="m:rate"),
    )
    return kb


def _cancel_kb() -> types.InlineKeyboardMarkup:
    k = types.InlineKeyboardMarkup()
    k.add(types.InlineKeyboardButton("❌ Отмена", callback_data="c:cl"))
    return k


@bot.message_handler(commands=["start", "help"])
def cmd_start(message: types.Message) -> None:
    db.ensure_user(message.from_user.id)
    text = (
        "Привет! Я *кошелёк путешественника*: валютная пара, курс (с API или вручную) "
        "и баланс в *двух* валютах. *Одно число* в чате — размер покупки "
        "в валюте *пребывания* (активного путешествия).\n\n"
        "Создайте путешествие через меню или /newtrip."
    )
    bot.send_message(
        message.chat.id,
        text,
        parse_mode="Markdown",
        reply_markup=main_menu_kb(),
    )


def _reset_state(tg: int, chat: int) -> None:
    with bot.retrieve_data(tg, chat) as d:
        d.clear()
    bot.delete_state(tg, chat)


def _start_new_trip(tg: int, chat: int) -> None:
    bot.set_state(tg, NewTrip.departure, chat)
    bot.send_message(
        chat,
        "🌍 *Создаём путешествие*\n\nУкажите страну *отправления* (дом). "
        "Напишите, например, *Россия*.",
        parse_mode="Markdown",
        reply_markup=_cancel_kb(),
    )


@bot.message_handler(commands=["newtrip"])
def cmd_newtrip(message: types.Message) -> None:
    _start_new_trip(message.from_user.id, message.chat.id)


@bot.callback_query_handler(func=lambda c: c.data == "m:new")
def cb_new(call: types.CallbackQuery) -> None:
    bot.answer_callback_query(call.id)
    _start_new_trip(call.from_user.id, call.message.chat.id)


@bot.callback_query_handler(func=lambda c: c.data == "c:cl")
def cb_cancel(call: types.CallbackQuery) -> None:
    bot.answer_callback_query(call.id)
    _reset_state(call.from_user.id, call.message.chat.id)
    bot.send_message(
        call.message.chat.id, "Ок, отменено.", reply_markup=main_menu_kb()
    )


# --- FSM: новая поездка ---

@bot.message_handler(state=NewTrip.departure, content_types=["text"])
def on_departure(message: types.Message) -> None:
    ccy, err = resolve_country_to_currency(message.text)
    if err or not ccy:
        bot.send_message(message.chat.id, err or "Попробуйте ещё раз.")
        return
    with bot.retrieve_data(message.from_user.id, message.chat.id) as d:
        d["home_ccy"] = ccy
        d["label_departure"] = message.text.strip()[:50]
        label_h = d["label_departure"]
    ccy_n = currency_ru_name(ccy)
    bot.set_state(message.from_user.id, NewTrip.destination, message.chat.id)
    bot.send_message(
        message.chat.id,
        f"✅ *Домашняя страна:* {label_h}\n"
        f"💰 *Валюта:* {ccy} ({ccy_n})\n\n"
        f"Теперь укажите *страну назначения* (где будут траты).",
        parse_mode="Markdown",
        reply_markup=_cancel_kb(),
    )


@bot.message_handler(state=NewTrip.destination, content_types=["text"])
def on_destination(message: types.Message) -> None:
    ccy, err = resolve_country_to_currency(message.text)
    if err or not ccy:
        bot.send_message(message.chat.id, err or "Повторите ввод.")
        return
    with bot.retrieve_data(message.from_user.id, message.chat.id) as d:
        d["dest_ccy"] = ccy
        d["label_dest"] = message.text.strip()[:50]
        home = d.get("home_ccy")

    if not home:
        bot.send_message(message.chat.id, "Сессия сброшена. /newtrip")
        return
    if home.upper() == ccy.upper():
        with bot.retrieve_data(message.from_user.id, message.chat.id) as d:
            d["api_rate"] = 1.0
            d["rate"] = 1.0
            d["init_via_api"] = True
            label_d = d.get("label_dest", "—")
        ccy_n = currency_ru_name(ccy)
        bot.set_state(
            message.from_user.id, NewTrip.initial_amount, message.chat.id
        )
        bot.send_message(
            message.chat.id,
            f"🌍 *Страна назначения:* {label_d}\n"
            f"💰 *Валюта:* {ccy} ({ccy_n})\n"
            f"💸 *Текущий курс по данным API:* 1 {home} = 1.0000 {ccy}\n\n"
            f"Введите *стартовую сумму* в {ccy} (сколько взяли с собой):",
            parse_mode="Markdown",
            reply_markup=_cancel_kb(),
        )
        return

    R, terr = current_api.get_rate_dest_to_home(ccy, home)
    if R is None:
        bot.send_message(
            message.chat.id,
            f"Не удалось получить курс: {terr}",
        )
        return
    with bot.retrieve_data(message.from_user.id, message.chat.id) as d:
        d["api_rate"] = R
        label_d = d.get("label_dest", "—")
    if abs(R) < 1e-30:
        bot.send_message(
            message.chat.id,
            "API вернул нулевой курс. Повторите или укажите валюты вручную (другой маршрут).",
        )
        return
    one_home_to_dest = 1.0 / R
    kb = types.InlineKeyboardMarkup()
    kb.row(
        types.InlineKeyboardButton("✅ Да, подходит", callback_data="r:ok"),
        types.InlineKeyboardButton("✍ Нет, ввести вручную", callback_data="r:no"),
    )
    ccy_n = currency_ru_name(ccy)
    msg = (
        f"🌍 *Страна назначения:* {label_d}\n"
        f"💰 *Валюта:* {ccy} ({ccy_n})\n"
        f"💸 *Текущий курс по данным API:* 1 {home} = *{fmt_rate(one_home_to_dest)}* {ccy}\n\n"
        f"По *этому курсу* (или введённому вручную) будут идти расчёты в кошельке. "
        f"Подходит?"
    )
    bot.set_state(
        message.from_user.id, NewTrip.rate_confirm, message.chat.id
    )
    bot.send_message(
        message.chat.id, msg, parse_mode="Markdown", reply_markup=kb
    )


@bot.message_handler(state=NewTrip.rate_confirm, content_types=["text"])
def on_rate_conf_text(message: types.Message) -> None:
    bot.send_message(
        message.chat.id,
        "Сначала нажмите *Да, подходит* / *Нет, ввести вручную* у кнопок, или *Отмена*.",
        parse_mode="Markdown",
    )


@bot.callback_query_handler(func=lambda c: c.data in ("r:ok", "r:no"))
def on_rate_decision(call: types.CallbackQuery) -> None:
    st = bot.get_state(call.from_user.id, call.message.chat.id)
    if st != NewTrip.rate_confirm.name:
        bot.answer_callback_query(call.id, "Сначала пройдите /newtrip", show_alert=True)
        return
    h = "?"
    with bot.retrieve_data(call.from_user.id, call.message.chat.id) as d:
        h = d.get("home_ccy", "?")
        if call.data == "r:ok":
            d["rate"] = d.get("api_rate", 0)
            d["init_via_api"] = True
        else:
            d["init_via_api"] = False
    bot.answer_callback_query(call.id)
    if call.data == "r:ok":
        bot.set_state(
            call.from_user.id, NewTrip.initial_amount, call.message.chat.id
        )
        bot.send_message(
            call.message.chat.id,
            f"Введите *стартовую сумму в {h}* (сумма, которую взяли с собой, положительное число):",
            parse_mode="Markdown",
            reply_markup=_cancel_kb(),
        )
    else:
        with bot.retrieve_data(call.from_user.id, call.message.chat.id) as d2:
            home = d2.get("home_ccy", "")
            dest = d2.get("dest_ccy", "")
        bot.set_state(
            call.from_user.id, NewTrip.manual_rate, call.message.chat.id
        )
        bot.send_message(
            call.message.chat.id,
            f"Вручную: введите, *сколько {home}* за *1* *{dest}* "
            f"(курс обменника, положительное число).",
            parse_mode="Markdown",
            reply_markup=_cancel_kb(),
        )


@bot.message_handler(state=NewTrip.manual_rate, content_types=["text"])
def on_manual_rate(message: types.Message) -> None:
    v = parse_amount(message.text)
    if v is None or v <= 0:
        bot.send_message(message.chat.id, "Введите одно положительное число (курс).")
        return
    with bot.retrieve_data(message.from_user.id, message.chat.id) as d:
        d["rate"] = v
    with bot.retrieve_data(message.from_user.id, message.chat.id) as d:
        h = d.get("home_ccy", "?")
    bot.set_state(
        message.from_user.id, NewTrip.initial_amount, message.chat.id
    )
    bot.send_message(
        message.chat.id,
        f"Введите *стартовую сумму в {h}* (сумма из дому, положительное число):",
        parse_mode="Markdown",
        reply_markup=_cancel_kb(),
    )


@bot.message_handler(state=NewTrip.initial_amount, content_types=["text"])
def on_initial_amount(message: types.Message) -> None:
    H = parse_amount(message.text)
    if H is None or H <= 0:
        bot.send_message(
            message.chat.id,
            "Введите *положительное число* — *старт* в *домашней* валюте.",
            parse_mode="Markdown",
        )
        return
    with bot.retrieve_data(message.from_user.id, message.chat.id) as d:
        home = d.get("home_ccy")
        dest = d.get("dest_ccy")
        rate = d.get("rate")
        fr = d.get("label_departure", "из")
        to = d.get("label_dest", "в")
        init_api = d.get("init_via_api", True)
    if not home or not dest or rate is None:
        bot.send_message(message.chat.id, "Сессия устарела. /newtrip")
        return
    title = f"{fr} → {to}"[:120]

    if home.upper() == dest.upper():
        b_home, b_dest, rate = H, H, 1.0
    elif init_api:
        conv, err = current_api.convert_currency(H, home, dest)
        if conv is None:
            bot.send_message(
                message.chat.id, f"Не вышло пересчитать старт: {err}"
            )
            return
        b_home = H
        b_dest = float(conv)
        if b_dest and abs(b_dest) > 1e-20:
            rate = b_home / b_dest
    else:
        b_home = H
        b_dest = H / float(rate)
        if b_dest and abs(b_dest) > 1e-20:
            rate = b_home / b_dest

    trip_id = db.add_trip(
        message.from_user.id,
        title=title,
        home_ccy=home,
        dest_ccy=dest,
        rate=float(rate),
        balance_home=b_home,
        balance_dest=b_dest,
    )
    with bot.retrieve_data(message.from_user.id, message.chat.id) as d2:
        d2.clear()
    _reset_state(message.from_user.id, message.chat.id)
    bot.send_message(
        message.chat.id,
        f"Путешествие создано, *активно* (№{trip_id}).\n"
        f"Старт: {fmt_amount(b_dest)} {dest} ≈ {fmt_amount(b_home)} {home}.\n\n"
        f"Пишите число — *расход* в {dest}. Меню: баланс, история.",
        parse_mode="Markdown",
        reply_markup=main_menu_kb(),
    )


def _format_balance(t: dict) -> str:
    return (
        f"*{t.get('title', '—')}*\n"
        f"Остаток: {fmt_amount(t['balance_dest'])} {t['dest_ccy']} = "
        f"{fmt_amount(t['balance_home'])} {t['home_ccy']}\n"
        f"Курс: 1 {t['dest_ccy']} = {fmt_amount(t['rate'])} {t['home_ccy']}"
    )


def _show_balance(telegram_id: int, chat_id: int) -> None:
    t = db.get_active_trip(telegram_id)
    if not t:
        bot.send_message(
            chat_id,
            "Пока нет активного путешествия. Создайте или откройте *Мои путешествия* / /switch.",
            parse_mode="Markdown",
            reply_markup=main_menu_kb(),
        )
        return
    bot.send_message(
        chat_id, _format_balance(t), parse_mode="Markdown", reply_markup=main_menu_kb()
    )


@bot.message_handler(commands=["balance"])
def h_balance(m: types.Message) -> None:
    _show_balance(m.from_user.id, m.chat.id)


@bot.callback_query_handler(func=lambda c: c.data == "m:bal")
def cb_m_bal(c: types.CallbackQuery) -> None:
    bot.answer_callback_query(c.id)
    _show_balance(c.from_user.id, c.message.chat.id)


@bot.callback_query_handler(func=lambda c: c.data and c.data.startswith("sw:"))
def cb_switch(call: types.CallbackQuery) -> None:
    bot.answer_callback_query(call.id)
    try:
        tid = int(call.data.split(":")[1])
    except (IndexError, ValueError):
        return
    if db.set_active_trip(call.from_user.id, tid):
        t = db.get_trip(call.from_user.id, tid)
        if t:
            bot.send_message(
                call.message.chat.id,
                f"Активно: {t.get('title', '—')}. {fmt_amount(t['balance_dest'])} {t['dest_ccy']} / "
                f"{fmt_amount(t['balance_home'])} {t['home_ccy']}.",
                parse_mode="Markdown",
                reply_markup=main_menu_kb(),
            )
    else:
        bot.send_message(
            call.message.chat.id, "Путешествие не найдено.", reply_markup=main_menu_kb()
        )


def _list_trips(telegram_id: int, chat_id: int) -> None:
    trips = db.list_trips(telegram_id)
    if not trips:
        bot.send_message(
            chat_id, "Путешествий пока нет — *Создать новое путешествие*.", parse_mode="Markdown", reply_markup=main_menu_kb()
        )
        return
    kb = types.InlineKeyboardMarkup()
    for tr in sorted(trips, key=lambda x: -x["id"]):
        mark = "•" if tr.get("is_active") else " "
        tlabel = (tr.get("title") or "—")[:28]
        kb.add(
            types.InlineKeyboardButton(
                f"[{mark}] {tlabel}  id{tr['id']}"[:50],
                callback_data=f"sw:{tr['id']}",
            )
        )
    kb.add(types.InlineKeyboardButton("◀ Меню", callback_data="m:menu"))
    bot.send_message(
        chat_id, "Список. Нажмите — сделать путешествие *активным*:", parse_mode="Markdown", reply_markup=kb
    )


@bot.message_handler(commands=["switch"])
def h_switch(m: types.Message) -> None:
    _list_trips(m.from_user.id, m.chat.id)


@bot.callback_query_handler(func=lambda c: c.data == "m:trips")
def cb_m_trips(c: types.CallbackQuery) -> None:
    bot.answer_callback_query(c.id)
    _list_trips(c.from_user.id, c.message.chat.id)


@bot.callback_query_handler(func=lambda c: c.data == "m:menu")
def cb_menu(c: types.CallbackQuery) -> None:
    bot.answer_callback_query(c.id)
    bot.send_message(c.message.chat.id, "Меню:", reply_markup=main_menu_kb())


def _do_history(telegram_id: int, chat_id: int) -> None:
    t = db.get_active_trip(telegram_id)
    if not t:
        bot.send_message(chat_id, "Нет активного путешествия.", reply_markup=main_menu_kb())
        return
    ex = db.get_expense_history(telegram_id, t["id"], 20)
    if not ex:
        bot.send_message(chat_id, "Расходов ещё нет.", reply_markup=main_menu_kb())
        return
    lines = [
        f"− {fmt_amount(e['amount_dest'])} {t['dest_ccy']} ≈ "
        f"{fmt_amount(e['amount_home'])} {t['home_ccy']}"
        for e in ex
    ]
    bot.send_message(
        chat_id, "История (последние):\n" + "\n".join(lines), reply_markup=main_menu_kb()
    )


@bot.message_handler(commands=["history"])
def h_hist(m: types.Message) -> None:
    _do_history(m.from_user.id, m.chat.id)


@bot.callback_query_handler(func=lambda c: c.data == "m:hist")
def cb_m_hist(c: types.CallbackQuery) -> None:
    bot.answer_callback_query(c.id)
    _do_history(c.from_user.id, c.message.chat.id)


def _start_set_rate(telegram_id: int, chat_id: int) -> None:
    t = db.get_active_trip(telegram_id)
    if not t:
        bot.send_message(
            chat_id, "Нет активного путешествия.", reply_markup=main_menu_kb()
        )
        return
    bot.set_state(telegram_id, SetRateFlow.waiting, chat_id)
    bot.send_message(
        chat_id,
        f"Сейчас: 1 {t['dest_ccy']} = {fmt_amount(t['rate'])} {t['home_ccy']}.\n"
        f"Введите *новый* курс: **{t['home_ccy']} за 1** {t['dest_ccy']} (положительное число). /cancel",
        parse_mode="Markdown",
        reply_markup=_cancel_kb(),
    )


@bot.message_handler(commands=["setrate"])
def h_setrate(m: types.Message) -> None:
    _start_set_rate(m.from_user.id, m.chat.id)


@bot.callback_query_handler(func=lambda c: c.data == "m:rate")
def cb_m_rate(c: types.CallbackQuery) -> None:
    bot.answer_callback_query(c.id)
    _start_set_rate(c.from_user.id, c.message.chat.id)


@bot.message_handler(commands=["cancel"])
def cmd_cancel(m: types.Message) -> None:
    if bot.get_state(m.from_user.id, m.chat.id) is not None:
        _reset_state(m.from_user.id, m.chat.id)
        bot.send_message(m.chat.id, "Сброшено.", reply_markup=main_menu_kb())
    else:
        bot.send_message(m.chat.id, "Меню:", reply_markup=main_menu_kb())


@bot.message_handler(state=SetRateFlow.waiting, content_types=["text"])
def on_new_rate(m: types.Message) -> None:
    v = parse_amount(m.text)
    if v is None or v <= 0:
        bot.send_message(m.chat.id, "Нужно положительное число, напр. 12,8")
        return
    t = db.get_active_trip(m.from_user.id)
    if not t:
        _reset_state(m.from_user.id, m.chat.id)
        return
    if not db.update_trip_rate(m.from_user.id, t["id"], v):
        bot.send_message(m.chat.id, "Не обновилось — попробуйте снова.")
        return
    _reset_state(m.from_user.id, m.chat.id)
    t2 = db.get_trip(m.from_user.id, t["id"])
    if not t2:
        return
    bot.send_message(
        m.chat.id, _format_balance(t2), parse_mode="Markdown", reply_markup=main_menu_kb()
    )


@bot.message_handler(
    content_types=["text"],
    func=lambda m: m.text
    and m.text.strip() not in ("/start", "/help", "/newtrip", "/switch", "/balance", "/history", "/setrate", "/cancel")
    and bot.get_state(m.from_user.id, m.chat.id) is None
    and is_only_number(m.text)
    and m.text and not m.text.strip().startswith("/"),
)
def on_expense_input(message: types.Message) -> None:
    t = db.get_active_trip(message.from_user.id)
    if not t:
        bot.send_message(
            message.chat.id,
            "Нет *активного* путешествия. Создайте или *Мои путешествия* / /switch.",
            parse_mode="Markdown",
            reply_markup=main_menu_kb(),
        )
        return
    amt = parse_amount(message.text)
    if amt is None or amt <= 0:
        bot.send_message(
            message.chat.id, "Введите *положительное* число расхода.", parse_mode="Markdown", reply_markup=main_menu_kb()
        )
        return
    dest, home = t["dest_ccy"], t["home_ccy"]
    h_show, err = current_api.convert_currency(amt, dest, home)
    if h_show is None:
        h_show = amt * float(t["rate"])
        line = (
            f"*{fmt_amount(amt)} {dest}* ≈ *{fmt_amount(h_show)}* {home} (по *курсу* кошелька). "
            f"(API: {err})"
        )
    else:
        line = f"*{fmt_amount(amt)} {dest}* = *{fmt_amount(h_show)}* {home} (по API *convert*)."
    PENDING_EXPENSE[message.from_user.id] = {
        "trip_id": t["id"],
        "amount_dest": amt,
    }
    kb = types.InlineKeyboardMarkup()
    kb.row(
        types.InlineKeyboardButton("Учесть как расход? ✅ Да", callback_data="e:yes"),
        types.InlineKeyboardButton("❌ Нет", callback_data="e:no"),
    )
    bot.send_message(message.chat.id, line, parse_mode="Markdown", reply_markup=kb)


@bot.callback_query_handler(func=lambda c: c.data in ("e:yes", "e:no"))
def on_expense_confirm(c: types.CallbackQuery) -> None:
    p = PENDING_EXPENSE.pop(c.from_user.id, None)
    bot.answer_callback_query(c.id)
    if p is None:
        bot.send_message(
            c.message.chat.id, "Сообщение устарело. Введите *число* снова.", parse_mode="Markdown", reply_markup=main_menu_kb()
        )
        return
    t = db.get_trip(c.from_user.id, p["trip_id"])
    if t is None:
        bot.send_message(
            c.message.chat.id, "Путешествие не найдено.", reply_markup=main_menu_kb()
        )
        return
    if c.data == "e:no":
        bot.send_message(
            c.message.chat.id, "Понял, *не* вычитал. Меню:", parse_mode="Markdown", reply_markup=main_menu_kb()
        )
        return
    if not db.apply_expense(c.from_user.id, p["trip_id"], p["amount_dest"]):
        bot.send_message(
            c.message.chat.id, "Средств *не хватает* (или путевка не ваша) — **не** записываю.",
            parse_mode="Markdown", reply_markup=main_menu_kb()
        )
        return
    t2 = db.get_trip(c.from_user.id, p["trip_id"])
    if not t2:
        return
    bot.send_message(
        c.message.chat.id,
        f"Списал. { _format_balance(t2) }", parse_mode="Markdown", reply_markup=main_menu_kb()
    )


def main() -> None:
    db.init_db()
    print("Кошелёк: long polling…")
    bot.infinity_polling(timeout=60, skip_pending=True)


if __name__ == "__main__":
    main()
