import logging
import json
import os  # Добавлено для работы с переменными окружения
import requests  # Добавлено для отправки HTTP-запросов
from datetime import datetime
from telegram import (
    Update,
    ReplyKeyboardMarkup,
    ReplyKeyboardRemove,
)
from telegram.ext import (
    Application,
    CommandHandler,
    MessageHandler,
    ContextTypes,
    ConversationHandler,
    filters,
)

# Настройка логирования событий и ошибок
logging.basicConfig(
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s',
    level=logging.INFO,
    filename=os.getenv('BOT_LOG_FILE', 'bot.log')
)
logger = logging.getLogger(__name__)
logging.getLogger('httpx').setLevel(logging.WARNING)
logging.getLogger('httpcore').setLevel(logging.WARNING)

# Определение состояний для ConversationHandler
(
    NAME,
    SERVICE_TYPE,
    PHONE,
    ADDITIONAL_INFO,
    CONFIRMATION,
    MODIFY_DATA,
) = range(6)

# Файл для сохранения заявок
ORDERS_FILE = os.getenv('ORDERS_FILE', 'orders.log')

# Получаем переменные окружения
notification_token = os.getenv('NOTIFICATION_BOT_TOKEN') or os.getenv('BOT_TOKEN', '')
bot_api_url = f'https://api.telegram.org/bot{notification_token}/sendMessage'
chat_id = os.getenv('TELEGRAM_CHAT_ID', '')

# Команда /start
async def start(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    """Начало диалога с пользователем."""
    user = update.message.from_user
    logger.info("Пользователь %s начал диалог.", user.first_name)

    # Приветствие и инструкция
    await update.message.reply_text(
        "Здравствуйте! Я помогу вам оформить заявку на услуги грузчиков или разнорабочих.\n"
        "Пожалуйста, укажите ваше имя.",
        reply_markup=ReplyKeyboardRemove()
    )
    return NAME

# Получение имени пользователя
async def get_name(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    """Сохранение имени пользователя."""
    name = update.message.text.strip()
    context.user_data['name'] = name
    logger.info("Имя пользователя: %s", name)

    # Кнопки для выбора типа услуги
    reply_keyboard = [['Грузчики', 'Разнорабочие', 'Другое']]
    await update.message.reply_text(
        "Выберите, кто вам нужен:",
        reply_markup=ReplyKeyboardMarkup(reply_keyboard, one_time_keyboard=True, resize_keyboard=True)
    )
    return SERVICE_TYPE

# Получение типа услуги
async def get_service_type(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    """Сохранение выбранного типа услуги."""
    service_type = update.message.text.strip()
    if service_type not in ['Грузчики', 'Разнорабочие', 'Другое']:
        await update.message.reply_text(
            "Пожалуйста, выберите вариант, используя кнопки ниже.",
            reply_markup=ReplyKeyboardMarkup(
                [['Грузчики', 'Разнорабочие', 'Другое']], one_time_keyboard=True, resize_keyboard=True
            )
        )
        return SERVICE_TYPE
    context.user_data['service_type'] = service_type
    logger.info("Тип услуги: %s", service_type)

    # Запрос номера телефона без кнопок (не всё должно быть кнопками)
    await update.message.reply_text(
        "Пожалуйста, введите ваш номер телефона для обратной связи (5-15 цифр).",
        reply_markup=ReplyKeyboardRemove()
    )
    return PHONE

# Получение номера телефона
async def get_phone(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    """Сохранение и проверка номера телефона."""
    phone_number = update.message.text.strip()

    # Убираем возможные символы '+' и пробелы
    phone_number = phone_number.replace('+', '').replace(' ', '')

    if phone_number.isdigit() and 5 <= len(phone_number) <= 15:
        context.user_data['phone'] = phone_number
        logger.info("Номер телефона для связи оператора: %s", phone_number)

        # Запрос дополнительной информации
        await update.message.reply_text(
            "Добавьте дополнительные пожелания или информацию по вашему заказу.\n"
            "Если дополнительных пожеланий нет, отправьте 'Нет'."
        )
        return ADDITIONAL_INFO
    else:
        # Повторный запрос номера телефона
        await update.message.reply_text(
            "Пожалуйста, введите корректный номер телефона (только цифры, 5-15 цифр)."
        )
        return PHONE

# Получение дополнительной информации
async def get_additional_info(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    """Сохранение дополнительной информации."""
    additional_info = update.message.text.strip()
    if additional_info.lower() == 'нет':
        additional_info = ''
    context.user_data['additional_info'] = additional_info
    logger.info("Дополнительная информация: %s", additional_info)

    # Подтверждение введенных данных с использованием кнопок
    await confirm_data(update, context)
    return CONFIRMATION

# Подтверждение введенных данных
async def confirm_data(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Отправка пользователю собранной информации для подтверждения."""
    user_data = context.user_data
    additional_info = user_data['additional_info'] if user_data['additional_info'] else 'Нет'
    message = (
        "Проверьте, пожалуйста, введённые данные:\n"
        f"Имя: {user_data['name']}\n"
        f"Кто нужен: {user_data['service_type']}\n"
        f"Телефон для связи: {user_data['phone']}\n"
        f"Дополнительная информация: {additional_info}\n\n"
        "Если всё верно, нажмите 'Подтвердить'. Если нужно что-то изменить, выберите 'Изменить данные'."
    )
    reply_keyboard = [['Подтвердить', 'Изменить данные']]
    await update.message.reply_text(
        message,
        reply_markup=ReplyKeyboardMarkup(reply_keyboard, one_time_keyboard=True, resize_keyboard=True)
    )

# Обработка подтверждения или изменения данных
async def confirmation(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    """Сохранение заявки или предоставление возможности изменить данные."""
    user_response = update.message.text.strip()
    if user_response == 'Подтвердить':
        # Сохранение заявки
        await save_order(context.user_data)
        await update.message.reply_text(
            "Спасибо! Ваша заявка принята. Мы свяжемся с вами в ближайшее время.",
            reply_markup=ReplyKeyboardRemove()
        )
        logger.info("Заявка сохранена: %s", context.user_data)
        return ConversationHandler.END
    elif user_response == 'Изменить данные':
        # Предоставление возможности изменить данные
        reply_keyboard = [
            ['Имя', 'Тип услуги'],
            ['Телефон', 'Доп. информация'],
            ['Отменить']
        ]
        await update.message.reply_text(
            "Что вы хотите изменить?",
            reply_markup=ReplyKeyboardMarkup(reply_keyboard, one_time_keyboard=True, resize_keyboard=True)
        )
        return MODIFY_DATA
    else:
        # Некорректный ввод на этапе подтверждения
        await update.message.reply_text(
            "Пожалуйста, выберите один из вариантов, используя кнопки ниже."
        )
        return CONFIRMATION

# Обработка изменения данных
async def modify_data(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    """Обработка выбора изменения данных."""
    choice = update.message.text.strip()
    if choice == 'Имя':
        await update.message.reply_text(
            "Пожалуйста, введите ваше имя.",
            reply_markup=ReplyKeyboardRemove()
        )
        return NAME
    elif choice == 'Тип услуги':
        reply_keyboard = [['Грузчики', 'Разнорабочие', 'Другое']]
        await update.message.reply_text(
            "Выберите, кто вам нужен:",
            reply_markup=ReplyKeyboardMarkup(reply_keyboard, one_time_keyboard=True, resize_keyboard=True)
        )
        return SERVICE_TYPE
    elif choice == 'Телефон':
        await update.message.reply_text(
            "Пожалуйста, введите ваш номер телефона для обратной связи (5-15 цифр).",
            reply_markup=ReplyKeyboardRemove()
        )
        return PHONE
    elif choice == 'Доп. информация':
        await update.message.reply_text(
            "Добавьте дополнительные пожелания или информацию по вашему заказу.\n"
            "Если дополнительных пожеланий нет, отправьте 'Нет'.",
            reply_markup=ReplyKeyboardRemove()
        )
        return ADDITIONAL_INFO
    elif choice == 'Отменить':
        await cancel(update, context)
        return ConversationHandler.END
    else:
        # Некорректный выбор
        reply_keyboard = [
            ['Имя', 'Тип услуги'],
            ['Телефон', 'Доп. информация'],
            ['Отменить']
        ]
        await update.message.reply_text(
            "Пожалуйста, выберите один из вариантов, используя кнопки ниже.",
            reply_markup=ReplyKeyboardMarkup(reply_keyboard, one_time_keyboard=True, resize_keyboard=True)
        )
        return MODIFY_DATA

# Сохранение заявки в лог-файл и отправка сообщения в чат
async def save_order(user_data: dict) -> None:
    """Сохранение заявки и отправка сообщения в указанный чат."""
    order = {
        'name': user_data['name'],
        'service_type': user_data['service_type'],
        'phone': user_data['phone'],
        'additional_info': user_data.get('additional_info', ''),
        'timestamp': datetime.now().isoformat()
    }
    try:
        with open(ORDERS_FILE, 'a', encoding='utf-8') as file:
            json.dump(order, file, ensure_ascii=False)
            file.write('\n')
    except Exception as e:
        logger.error("Ошибка при сохранении заявки: %s", e)

    # Отправка сообщения в указанный чат
    try:
        message_text = (
            f"Новая заявка от {order['name']}:\n"
            f"Кто нужен: {order['service_type']}\n"
            f"Телефон: {order['phone']}\n"
            f"Доп. информация: {order['additional_info'] or 'Нет'}"
        )
        payload = {
            'chat_id': chat_id,
            'text': message_text
        }
        response = requests.post(bot_api_url, data=payload, timeout=30)
        if response.status_code != 200:
            logger.error("Ошибка при отправке сообщения в чат: %s", response.text)
    except Exception as e:
        logger.error("Ошибка при отправке сообщения в чат: %s", type(e).__name__)

# Команда /cancel
async def cancel(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    """Отмена диалога."""
    user = update.message.from_user
    await update.message.reply_text(
        "Оформление заявки отменено. Если захотите начать заново, отправьте /start.",
        reply_markup=ReplyKeyboardRemove()
    )
    logger.info("Пользователь %s отменил диалог.", user.first_name)
    return ConversationHandler.END

# Обработка неизвестных сообщений
async def unknown(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Ответ на неизвестные команды или сообщения."""
    await update.message.reply_text(
        "Извините, я не понимаю эту команду. Пожалуйста, используйте /start для начала оформления заявки."
    )

# Основная функция запуска бота
def main() -> None:
    """Запуск бота."""
    # Укажите здесь токен вашего бота
    TOKEN = os.getenv('BOT_TOKEN', '')
    if not TOKEN or not chat_id:
        raise ValueError('Задайте BOT_TOKEN и TELEGRAM_CHAT_ID')

    # Создание приложения бота
    application = Application.builder().token(TOKEN).build()

    # Определение обработчика диалога
    conv_handler = ConversationHandler(
        entry_points=[CommandHandler('start', start)],
        states={
            NAME: [MessageHandler(filters.TEXT & ~filters.COMMAND, get_name)],
            SERVICE_TYPE: [MessageHandler(filters.TEXT & ~filters.COMMAND, get_service_type)],
            PHONE: [MessageHandler(filters.TEXT & ~filters.COMMAND, get_phone)],
            ADDITIONAL_INFO: [MessageHandler(filters.TEXT & ~filters.COMMAND, get_additional_info)],
            CONFIRMATION: [MessageHandler(filters.TEXT & ~filters.COMMAND, confirmation)],
            MODIFY_DATA: [MessageHandler(filters.TEXT & ~filters.COMMAND, modify_data)],
        },
        fallbacks=[CommandHandler('cancel', cancel)],
    )

    # Добавление обработчиков в приложение
    application.add_handler(conv_handler)
    application.add_handler(MessageHandler(filters.COMMAND, unknown))

    # Запуск бота
    application.run_polling()

if __name__ == '__main__':
    main()
