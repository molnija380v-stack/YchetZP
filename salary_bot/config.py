import os
from dotenv import load_dotenv

# Загружаем переменные окружения из файла .env
load_dotenv()

# Токен бота из переменных окружения
BOT_TOKEN = os.getenv('BOT_TOKEN')

# ID супер-администратора (ваш Telegram ID)
SUPER_ADMIN_ID = os.getenv('SUPER_ADMIN_ID', '')

# Путь к файлу базы данных
DATABASE_URL = 'sqlite:///salary_bot.db'

# Настройки логирования
LOG_LEVEL = os.getenv('LOG_LEVEL', 'INFO')
LOG_FILE = 'bot_debug.log'

# Настройки Excel отчетов
EXCEL_REPORTS_DIR = 'reports'

# Проверка обязательных переменных
if not BOT_TOKEN:
    raise ValueError("❌ BOT_TOKEN не найден в переменных окружения. Укажите его в файле .env")

if not SUPER_ADMIN_ID:
    print("⚠️ ВНИМАНИЕ: SUPER_ADMIN_ID не указан. Укажите его в файле .env")
    print("📝 Чтобы узнать свой Telegram ID:")
    print("1. Напишите боту @userinfobot")
    print("2. Или используйте команду /start в этом боте (он покажет ваш ID)")
    print("3. Затем добавьте в .env строку: SUPER_ADMIN_ID=ваш_id")

# Создаем директорию для отчетов, если она не существует
if not os.path.exists(EXCEL_REPORTS_DIR):
    os.makedirs(EXCEL_REPORTS_DIR)

# Настройки для разных ролей (можно расширять)
ROLE_PERMISSIONS = {
    'super_admin': {
        'can_manage_admins': True,
        'can_edit_all': True,
        'can_delete_all': True,
        'can_view_reports': True,
        'can_make_payments': True,
        'can_add_employees': True,
        'can_add_operations': True,
    },
    'admin': {
        'can_manage_admins': False,
        'can_edit_all': False,
        'can_delete_all': False,
        'can_view_reports': True,
        'can_make_payments': True,
        'can_add_employees': True,
        'can_add_operations': True,
    },
    'employee': {
        'can_manage_admins': False,
        'can_edit_all': False,
        'can_delete_all': False,
        'can_view_reports': False,
        'can_make_payments': False,
        'can_add_employees': False,
        'can_add_operations': False,
    }
}

# Настройки календаря
CALENDAR_SETTINGS = {
    'firstweekday': 0,  # 0 = понедельник, 6 = воскресенье
    'locale': 'ru_RU',
}

# Настройки форматирования дат
DATE_FORMATS = {
    'display': '%d.%m.%Y',
    'display_with_time': '%d.%m.%Y %H:%M',
    'filename': '%Y%m%d_%H%M%S',
    'database': '%Y-%m-%d',
}

# Настройки операций
OPERATION_SETTINGS = {
    'default_hourly_rate': 500,
    'min_quantity': 0.01,
    'max_quantity': 1000,
}

# Настройки отчетов
REPORT_SETTINGS = {
    'max_days_period': 365,  # Максимальный период для отчета в днях
    'default_period': 'month',  # По умолчанию отчет за месяц
}

# Настройки выплат
PAYMENT_SETTINGS = {
    'min_payment_amount': 1,
    'max_payment_amount': 1000000,
}

# Проверяем наличие необходимых директорий
def check_directories():
    """Создает необходимые директории, если они не существуют"""
    directories = [
        EXCEL_REPORTS_DIR,
        'logs',
        'backups'
    ]
    
    for directory in directories:
        if not os.path.exists(directory):
            os.makedirs(directory)
            print(f"✅ Создана директория: {directory}")

# Выполняем проверку директорий при импорте
check_directories()

# Вывод информации о конфигурации при запуске
def print_config_info():
    """Выводит информацию о конфигурации"""
    print("=" * 50)
    print("⚙️  КОНФИГУРАЦИЯ БОТА")
    print("=" * 50)
    print(f"🤖 Бот: {'✅ Активирован' if BOT_TOKEN else '❌ Не активен'}")
    print(f"👑 Супер-админ ID: {SUPER_ADMIN_ID if SUPER_ADMIN_ID else '❌ Не указан'}")
    print(f"💾 База данных: {DATABASE_URL}")
    print(f"📊 Отчеты: {EXCEL_REPORTS_DIR}")
    print(f"📝 Логи: {LOG_FILE}")
    print("=" * 50)

# Функция для валидации конфигурации
def validate_config():
    """Проверяет корректность конфигурации"""
    errors = []
    
    if not BOT_TOKEN:
        errors.append("❌ BOT_TOKEN не указан")
    
    if not SUPER_ADMIN_ID:
        errors.append("⚠️ SUPER_ADMIN_ID не указан (некоторые функции могут не работать)")
    
    try:
        # Проверяем, что SUPER_ADMIN_ID - это число
        if SUPER_ADMIN_ID and not SUPER_ADMIN_ID.isdigit():
            errors.append("❌ SUPER_ADMIN_ID должен содержать только цифры")
    except:
        pass
    
    return errors

# При импорте модуля выводим информацию о конфигурации
if __name__ != "__main__":
    errors = validate_config()
    if errors:
        print("⚠️  ВНИМАНИЕ: Обнаружены проблемы в конфигурации:")
        for error in errors:
            print(f"   {error}")
    
    # Выводим информацию о конфигурации (только один раз)
    print_config_info()

# Если файл запущен напрямую, показываем справку
if __name__ == "__main__":
    print("📋 Файл конфигурации бота учета зарплаты")
    print()
    print("Для настройки бота создайте файл .env в той же директории:")
    print()
    print("Содержимое .env файла:")
    print("=" * 40)
    print("BOT_TOKEN=ваш_токен_бота_от_BotFather")
    print("SUPER_ADMIN_ID=ваш_telegram_id")
    print("LOG_LEVEL=INFO  # или DEBUG, WARNING, ERROR")
    print("=" * 40)
    print()
    print("Как получить Telegram ID:")
    print("1. Напишите боту @userinfobot")
    print("2. Или используйте команду /start в этом боте")
    print()
    
    errors = validate_config()
    if errors:
        print("❌ Обнаружены ошибки конфигурации:")
        for error in errors:
            print(f"   {error}")
    else:
        print("✅ Конфигурация в порядке!")