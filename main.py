import telebot
import config
import classes
import sqlite3
from telebot.types import InlineKeyboardMarkup, InlineKeyboardButton
from classes import *

bot = telebot.TeleBot(config.TOKEN)
registration_sessions = {}

def init_db():
    conn = sqlite3.connect(config.DATABASE_LOC)
    cur = conn.cursor()
    cur.execute(
        '''
        CREATE TABLE IF NOT EXISTS users (
            id INTEGER PRIMARY KEY,
            name TEXT,
            group_id TEXT,
            admin BOOL
        )
        '''
    )
    cur.execute(
        """
        CREATE TABLE IF NOT EXISTS games (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            round_number INTEGER NOT NULL,
            game_number INTEGER NOT NULL,
            player_one_id INTEGER,
            player_one_name TEXT,
            player_two_id INTEGER,
            player_two_name TEXT,
            winner_id INTEGER,
            winner_name TEXT,
            next_game_id INTEGER,
            active BOOL NOT NULL DEFAULT 1,
            status TEXT NOT NULL DEFAULT 'pending'
        )
        """
    )
    conn.commit()
    conn.close()


init_db()

conn = None
cur = None

 
@bot.message_handler(commands = ['start'])
def start_message(message):
    bot.send_message(message.chat.id, "Добро пожаловать на турнир по бильярду, зарегистрируйся пожалуйста!");
    reg_start(message)


# -------- reg section -------

def get_registration_session(chat_id: int) -> dict:
    return registration_sessions.setdefault(
        int(chat_id),
        {
            "chat_id": int(chat_id),
            "name": "",
            "group_id": "",
        },
    )


def clear_registration_session(chat_id: int) -> None:
    registration_sessions.pop(int(chat_id), None)

@bot.message_handler(commands=['register'])
def reg_start(message):
    session = get_registration_session(message.chat.id)
    session["name"] = ""
    session["group_id"] = ""
    bot.send_message(message.chat.id, "Введите пожалуйста Фамилию и Имя")
    bot.register_next_step_handler(message, reg_name_handler)


def reg_check_data(message):
    session = registration_sessions.get(int(message.chat.id))
    if session is None:
        bot.send_message(message.chat.id, "Регистрация сбросилась, давай начнем заново через /register")
        return

    reg_check_markup = InlineKeyboardMarkup()
    reg_check_markup.row_width = 2
    reg_check_markup.add(InlineKeyboardButton("Да, все супех!", callback_data="reg:ok"),
                InlineKeyboardButton("Не, давай переделаем(", callback_data="reg:redo"))

    bot.send_message(
        message.chat.id,
        (
            "Давай проверим все ли правильно:\n"
            f"Тебя зовут: {session['name']}\n"
            f"Твоя группа: {session['group_id']}"
        ),
        reply_markup=reg_check_markup,
    )

def reg_name_handler(message):
    session = get_registration_session(message.chat.id)
    session["name"] = message.text

    bot.send_message(message.chat.id, "Введите группу в формате 25.Б12-пу")
    bot.register_next_step_handler(message, reg_group_handler)
    

def reg_group_handler(message):
    session = get_registration_session(message.chat.id)
    session["group_id"] = message.text
    reg_check_data(message)


@bot.callback_query_handler(func=lambda call: call.data in ['reg:ok', 'reg:redo'])
def reg_callback_handler(call):
    session = registration_sessions.get(int(call.message.chat.id))
    if session is None or session["name"] == "":
        bot.answer_callback_query(call.id, "UNF")
        bot.edit_message_reply_markup(
            chat_id=call.message.chat.id,
            message_id=call.message.message_id,
            reply_markup=None,
        )
        return
    
    if call.data == "reg:ok":
        User(
            chat_id=session["chat_id"],
            name=session["name"],
            group_id=session["group_id"],
            admin=False,
        ).write_user(cur, conn)
        bot.answer_callback_query(call.id, "fine")
        clear_registration_session(call.message.chat.id)
        bot.edit_message_text(chat_id=call.message.chat.id, message_id=call.message.id, text="Ура, вы зарегистрированы!")
        menu(call.message)

    elif call.data == "reg:redo":
        session["name"] = ""
        session["group_id"] = ""
        bot.edit_message_text(chat_id=call.message.chat.id, message_id=call.message.id, text="Хорошо, давай еще раз\nВведите пожалуйста Фамилию и Имя")
        bot.register_next_step_handler(call.message, reg_name_handler)
        


# -------- Menu -------

def build_player_menu_markup(user: User) -> InlineKeyboardMarkup:
    menu_markup = InlineKeyboardMarkup()
    menu_markup.row_width = 2
    menu_markup.add(
        InlineKeyboardButton("Обновить", callback_data="menu:refresh"),
        InlineKeyboardButton("Сняться с игры", callback_data="menu:giveup"),
    )

    if user.admin:
        menu_markup.add(InlineKeyboardButton("Админка", callback_data="menu:admin"))

    return menu_markup


def render_player_menu_text(user: User) -> str:
    active_game = game_service.get_player_active_game(user.chat_id)

    lines = [
        "Главное меню",
        "",
        f"Вы: {user.name}",
        f"Группа: {user.group_id}",
        f"Статус: {'админ' if user.admin else 'игрок'}",
        "",
    ]

    if active_game is None:
        lines.append("Текущая игра: пока не назначена")
    else:
        if active_game.player_one_id == user.chat_id:
            opponent_name = active_game.player_two_name or "ожидается соперник"
        else:
            opponent_name = active_game.player_one_name or "ожидается соперник"

        lines.append(
            f"Текущая игра: раунд {active_game.round_number}, игра {active_game.game_number}"
        )
        lines.append(f"Соперник: {opponent_name}")
        lines.append(f"Матч: {active_game.player_one_name or '-'} vs {active_game.player_two_name or '-'}")

    return "\n".join(lines)

@bot.message_handler(commands=['menu'])
def menu(message):
    us = User().get_user(message.chat.id)
    if us is None:
        bot.send_message(message.chat.id, "Сначала зарегистрируйтесь через /register")
        return

    bot.send_message(
        message.chat.id,
        render_player_menu_text(us),
        reply_markup=build_player_menu_markup(us),
    )


@bot.callback_query_handler(func=lambda call: call.data.startswith("menu:"))
def menu_query_handler(call):
    us = User().get_user(call.message.chat.id)
    if us is None:
        bot.answer_callback_query(call.id, "Сначала зарегистрируйтесь")
        return

    if call.data == "menu:refresh":
        bot.edit_message_text(
            text=render_player_menu_text(us),
            chat_id=call.message.chat.id,
            message_id=call.message.message_id,
            reply_markup=build_player_menu_markup(us),
        )
        bot.answer_callback_query(call.id, "Меню обновлено")
        return

    if call.data == "menu:admin":
        bot.answer_callback_query(call.id, "Открываю админку")
        admin(call.message)
        return

    if call.data == "menu:giveup":
        try:
            game, opponent_id, opponent_name, next_game = game_service.give_up_player(us.chat_id)
        except ValueError as e:
            bot.answer_callback_query(call.id, str(e))
            return

        if opponent_id is not None:
            try:
                bot.send_message(
                    opponent_id,
                    (
                        "Ваш соперник снялся с игры.\n"
                        f"Победа в игре {game.game_number} раунда {game.round_number} "
                        "засчитана вам автоматически."
                    ),
                )
            except Exception:
                pass

        if next_game is not None:
            notify_next_game_players(next_game)

        bot.edit_message_text(
            text=render_player_menu_text(us),
            chat_id=call.message.chat.id,
            message_id=call.message.message_id,
            reply_markup=build_player_menu_markup(us),
        )
        if opponent_name is not None:
            bot.answer_callback_query(call.id, f"Вы снялись с игры против {opponent_name}")
        else:
            bot.answer_callback_query(call.id, "Вы снялись с игры")
        return



# -------- admin --------
@bot.message_handler(commands=['admin'])
def admin(message):
    us = User().get_user(message.chat.id)

    if us.admin == True:
        admin_markup = InlineKeyboardMarkup()
        admin_markup.row_width = 2
        admin_markup.add(InlineKeyboardButton("Создать турнирную сетку", callback_data="admin:create_bracket"),
                        InlineKeyboardButton("Активные игры", callback_data="admin:active_games"),
                        InlineKeyboardButton("Законченные игры", callback_data="admin:finished_games"),
                        InlineKeyboardButton("Назначит победителя", callback_data="admin:set_winner"),
                        InlineKeyboardButton("Удалить игры", callback_data="admin:delete_games"),
                        InlineKeyboardButton("Добавить админа", callback_data="admin:add_admin"))

        bot.send_message(message.chat.id, text="Админка", reply_markup=admin_markup)


@bot.callback_query_handler(func=lambda call: "admin:" in call.data)
def admin_query_handler(call):
    if call.data == "admin:create_bracket":
        game_service.build_bracket_from_users(include_admins=True)
        bot.send_message(call.message.chat.id, game_service.render_active_games_text())

    if call.data == "admin:finished_games":
        bot.send_message(call.message.chat.id, game_service.render_finished_games_text())

    if call.data == "admin:active_games":
        bot.send_message(call.message.chat.id, game_service.render_active_games_text())
    
    if call.data == "admin:set_winner":
        bot.send_message(call.message.chat.id, "Активные игры:")
        bot.send_message(call.message.chat.id, game_service.render_active_games_text())
        bot.send_message(call.message.chat.id, "Укажите ID игры, победителя которой хотите назначит")
        bot.register_next_step_handler(call.message, admin_set_winner)

    if call.data == "admin:add_admin":
        bot.send_message(call.message.chat.id, "Введите chat_id пользователя, которого нужно сделать админом")
        bot.register_next_step_handler(call.message, admin_add_admin)

    elif "admin:set_winner:" in call.data:
        tmp = call.data.split(":")
        game_service.set_winner(int(tmp[2]), int(tmp[3]))
        next_game = game_service.get_next_ready_game(int(tmp[2]))
        if next_game is not None:
            notify_next_game_players(next_game)
        bot.edit_message_text(chat_id=call.message.chat.id,message_id=call.message.id, text="Победитель назначен")

    if call.data == "admin:delete_games":
        game_service.clear_games()
        bot.send_message(call.message.chat.id, "Все игры удалены")
        admin(call.message)

def admin_set_winner(message):
    game_id = int(message.text)

    cur_game = game_service.get_game(game_id)

    set_winner_markup = InlineKeyboardMarkup()
    set_winner_markup.add(InlineKeyboardButton(cur_game.player_one_name, callback_data=f"admin:set_winner:{cur_game.id}:{cur_game.player_one_id}"),
                        InlineKeyboardButton(cur_game.player_two_name, callback_data=f"admin:set_winner:{cur_game.id}:{cur_game.player_two_id}"))

    bot.send_message(message.chat.id, "Выбирите победителя:", reply_markup=set_winner_markup)


def admin_add_admin(message):
    try:
        user_id = int(message.text.strip())
    except ValueError:
        bot.send_message(message.chat.id, "Нужен числовой chat_id")
        return

    user = User.get_user(user_id)
    if user is None:
        bot.send_message(message.chat.id, "Пользователь не найден. Пусть сначала зарегистрируется через /register")
        return

    if user.admin:
        bot.send_message(message.chat.id, f"{user.name} уже админ")
        return

    if not User.set_admin(user_id, True):
        bot.send_message(message.chat.id, "Не удалось назначить админа")
        return

    bot.send_message(message.chat.id, f"{user.name} теперь админ")

bot.infinity_polling()
