import asyncio
import sqlite3
import logging
from datetime import datetime
from aiogram import Bot, Dispatcher, types, F
from aiogram.filters import Command
from aiogram.types import ChatJoinRequest, InlineKeyboardMarkup, InlineKeyboardButton
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.fsm.storage.memory import MemoryStorage

# --- НАСТРОЙКИ ---
API_TOKEN = '8342203444:AAH1zcRfA3gOpSS22SlC7tHc93T3ZtheH7g'
ADMIN_ID = 1178979444  # ЗАМЕНИ НА СВОЙ ID (цифрами)

# Инициализация бота и диспетчера
bot = Bot(token=API_TOKEN)
dp = Dispatcher(storage=MemoryStorage())
logging.basicConfig(level=logging.INFO)

# Состояния для ввода текста (чтобы бот понимал, что мы сейчас пишем)
class Form(StatesGroup):
    waiting_for_broadcast = State()
    waiting_for_welcome_text = State()

# --- БАЗА ДАННЫХ ---
db = sqlite3.connect("bot_panel.db")
cur = db.cursor()
cur.execute("CREATE TABLE IF NOT EXISTS users (user_id INTEGER UNIQUE, join_date TEXT)")
cur.execute("CREATE TABLE IF NOT EXISTS settings (key TEXT UNIQUE, value TEXT)")
cur.execute("INSERT OR IGNORE INTO settings (key, value) VALUES ('welcome_text', 'Привет! Твоя заявка принята.')")
db.commit()

# --- КЛАВИАТУРА АДМИНА ---
def admin_kb():
    buttons = [
        [InlineKeyboardButton(text="📊 Статистика", callback_data="stats")],
        [InlineKeyboardButton(text="📝 Изменить приветствие", callback_data="edit_welcome")],
        [InlineKeyboardButton(text="📢 Сделать рассылку", callback_data="start_broadcast")]
    ]
    return InlineKeyboardMarkup(inline_keyboard=buttons)

# --- ОБРАБОТКА КОМАНД АДМИНА ---

@dp.message(Command("admin"), F.from_user.id == ADMIN_ID)
async def admin_panel(message: types.Message):
    await message.answer("🛠 **Админ-панель**\nВыберите действие:", reply_markup=admin_kb())

# Кнопка: Статистика
@dp.callback_query(F.data == "stats", F.from_user.id == ADMIN_ID)
async def callback_stats(callback: types.CallbackQuery):
    cur.execute("SELECT COUNT(*) FROM users")
    total = cur.fetchone()[0]
    cur.execute("SELECT value FROM settings WHERE key = 'welcome_text'")
    w_text = cur.fetchone()[0]
    
    text = (f"📈 **Данные бота**\n\n"
            f"• Всего пользователей: {total}\n"
            f"• Текущее приветствие:\n\n{w_text}")
    
    await callback.message.edit_text(text, reply_markup=admin_kb())
    await callback.answer()

# Кнопка: Начать изменение текста
@dp.callback_query(F.data == "edit_welcome", F.from_user.id == ADMIN_ID)
async def callback_edit_welcome(callback: types.CallbackQuery, state: FSMContext):
    await callback.message.answer("📝 Пришлите новый текст приветствия.\nДля отмены напишите /cancel")
    await state.set_state(Form.waiting_for_welcome_text)
    await callback.answer()

# Кнопка: Начать рассылку
@dp.callback_query(F.data == "start_broadcast", F.from_user.id == ADMIN_ID)
async def callback_broadcast(callback: types.CallbackQuery, state: FSMContext):
    await callback.message.answer("📢 Пришлите текст для рассылки всем пользователям.\nДля отмены напишите /cancel")
    await state.set_state(Form.waiting_for_broadcast)
    await callback.answer()

# --- ЛОГИКА ВВОДА ТЕКСТА (FSM) ---

@dp.message(F.text == "/cancel")
async def cancel_handler(message: types.Message, state: FSMContext):
    await state.clear()
    await message.answer("Действие отменено.", reply_markup=admin_kb())

# Сохранение нового приветствия
@dp.message(Form.waiting_for_welcome_text, F.from_user.id == ADMIN_ID)
async def update_welcome_text(message: types.Message, state: FSMContext):
    cur.execute("UPDATE settings SET value = ? WHERE key = 'welcome_text'", (message.text,))
    db.commit()
    await state.clear()
    await message.answer(f"✅ Текст приветствия обновлен!", reply_markup=admin_kb())

# Выполнение рассылки
@dp.message(Form.waiting_for_broadcast, F.from_user.id == ADMIN_ID)
async def perform_broadcast(message: types.Message, state: FSMContext):
    cur.execute("SELECT user_id FROM users")
    users = cur.fetchall()
    
    await message.answer(f"🚀 Начинаю рассылку для {len(users)} чел...")
    count = 0
    for user in users:
        try:
            await bot.send_message(user[0], message.text)
            count += 1
            await asyncio.sleep(0.05) # Защита от флуд-фильтра
        except:
            continue
    
    await state.clear()
    await message.answer(f"📢 Рассылка завершена!\nУспешно отправлено: {count}", reply_markup=admin_kb())

# --- ПРИЕМ ЗАЯВОК (ГЛАВНАЯ ФУНКЦИЯ) ---

@dp.chat_join_request()
async def join_handler(update: ChatJoinRequest):
    user_id = update.from_user.id
    
    # Сохраняем пользователя в БД
    try:
        cur.execute("INSERT INTO users (user_id, join_date) VALUES (?, ?)", 
                    (user_id, datetime.now().strftime("%Y-%m-%d")))
        db.commit()
    except sqlite3.IntegrityError:
        pass # Пользователь уже был в базе

    # Получаем приветствие из настроек
    cur.execute("SELECT value FROM settings WHERE key = 'welcome_text'")
    welcome = cur.fetchone()[0]
    
    # Пишем в личку
    try:
        await bot.send_message(user_id, welcome)
    except Exception as e:
        logging.error(f"Не удалось написать пользователю {user_id}: {e}")

    # Одобряем заявку в канал
    await update.approve()

# Получение ID при старте
@dp.message(Command("start"))
async def cmd_start(message: types.Message):
    if message.from_user.id == ADMIN_ID:
        await message.answer("Вы администратор. Используйте /admin для управления.")
    else:
        await message.answer(f"Привет! Твой ID: `{message.from_user.id}`.\nЧтобы бот работал, подай заявку в канал.")

# Запуск
async def main():
    print("Бот успешно запущен!")
    await dp.start_polling(bot)

if __name__ == "__main__":
    try:
        asyncio.run(main())
    except (KeyboardInterrupt, SystemExit):
        logging.info("Бот остановлен")
