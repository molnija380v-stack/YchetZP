from aiogram.types import ReplyKeyboardMarkup, KeyboardButton, InlineKeyboardMarkup, InlineKeyboardButton
from datetime import datetime, timedelta
import calendar

from aiogram import types
from database import OperationCategory

def get_categories_keyboard(categories):
    """Клавиатура с категориями операций"""
    keyboard = types.ReplyKeyboardMarkup(resize_keyboard=True, row_width=2)
    
    for category in categories:
        keyboard.add(types.KeyboardButton(f"📁 {category.name}"))
    
    return keyboard

# ==================== КЛАВИАТУРЫ ДЛЯ РАЗНЫХ РОЛЕЙ ====================

def get_keyboard_by_role(role):
    """Возвращает клавиатуру в зависимости от роли"""
    if role == "super_admin":
        return get_super_admin_keyboard()
    elif role == "admin":
        return get_admin_keyboard()
    else:  # employee
        return get_employee_keyboard()

def get_super_admin_keyboard():
    """Клавиатура супер-админа"""
    keyboard = ReplyKeyboardMarkup(resize_keyboard=True, row_width=2)
    
    keyboard.add(
        KeyboardButton("📝 Внести работу"),
        KeyboardButton("👥 Добавить сотрудника"),
        KeyboardButton("⚙️ Добавить операцию"),
        KeyboardButton("💰 Изменить стоимость")
    )
    
    keyboard.add(
        KeyboardButton("💸 Выплатить зарплату"),
        KeyboardButton("📊 Отчеты"),
        KeyboardButton("📋 Балансы"),
        KeyboardButton("📥 Выгрузить в Excel")
    )
    
    keyboard.add(
        # KeyboardButton("🗓️ Календарь"),
        KeyboardButton("👑 Управление админами"),
        KeyboardButton("🔧 Управление данными"),
        KeyboardButton("⚙️ Редактировать записи")
    )
    
    # ДОБАВИТЬ ЭТУ СТРОКУ:
    keyboard.add(KeyboardButton("🔄 Сброс данных"))
    
    keyboard.add(KeyboardButton("👤 Мой профиль"))
    
    return keyboard

def get_categories_keyboard(categories):
    """Клавиатура с категориями операций"""
    keyboard = types.ReplyKeyboardMarkup(resize_keyboard=True, row_width=2)
    
    for category in categories:
        keyboard.add(types.KeyboardButton(f"📁 {category.name}"))
    
    return keyboard

def get_admin_keyboard():
    """Клавиатура администратора"""
    keyboard = ReplyKeyboardMarkup(resize_keyboard=True, row_width=2)
    
    keyboard.add(
        KeyboardButton("📝 Внести работу"),
        KeyboardButton("👥 Добавить сотрудника"),
        KeyboardButton("⚙️ Добавить операцию"),
        KeyboardButton("💰 Изменить стоимость")
    )
    
    keyboard.add(
        KeyboardButton("💸 Выплатить зарплату"),
        KeyboardButton("📊 Отчеты"),
        KeyboardButton("📋 Балансы"),
        KeyboardButton("📥 Выгрузить в Excel")
    )
    
    keyboard.add(
        # KeyboardButton("🗓️ Календарь"),
        KeyboardButton("🔧 Управление данными"),
        KeyboardButton("👤 Мой профиль")
    )
    
    return keyboard

def get_employee_keyboard():
    """Клавиатура сотрудника"""
    keyboard = ReplyKeyboardMarkup(resize_keyboard=True, row_width=2)
    
    keyboard.add(
        KeyboardButton("📝 Внести свою работу"),
        KeyboardButton("📝 Добавить еще операцию"),
        KeyboardButton("💰 Мой баланс"),
        KeyboardButton("📊 Мои отчеты")
    )
    
    keyboard.add(
        # KeyboardButton("🗓️ Мой календарь"),
        KeyboardButton("👤 Мой профиль")
    )
    
    return keyboard

# ==================== КЛАВИАТУРЫ КАЛЕНДАРЯ ====================

def get_calendar_keyboard(year=None, month=None):
    """Клавиатура календаря"""
    now = datetime.now()
    if not year:
        year = now.year
    if not month:
        month = now.month
    
    keyboard = InlineKeyboardMarkup(row_width=7)
    
    # Месяц и год
    month_name = calendar.month_name[month]
    keyboard.row(
        InlineKeyboardButton("◀️", callback_data=f"calendar_prev_{year}_{month}"),
        InlineKeyboardButton(f"{month_name} {year}", callback_data="ignore"),
        InlineKeyboardButton("▶️", callback_data=f"calendar_next_{year}_{month}")
    )
    
    # Дни недели
    week_days = ["Пн", "Вт", "Ср", "Чт", "Пт", "Сб", "Вс"]
    keyboard.row(*[InlineKeyboardButton(day, callback_data="ignore") for day in week_days])
    
    # Дни месяца
    month_calendar = calendar.monthcalendar(year, month)
    for week in month_calendar:
        row = []
        for day in week:
            if day == 0:
                row.append(InlineKeyboardButton(" ", callback_data="ignore"))
            else:
                date_str = f"{year}-{month:02d}-{day:02d}"
                row.append(InlineKeyboardButton(str(day), callback_data=f"calendar_day_{date_str}"))
        keyboard.row(*row)
    
    # Навигация
    keyboard.row(
        InlineKeyboardButton("📅 Сегодня", callback_data="calendar_today"),
        InlineKeyboardButton("❌ Закрыть", callback_data="calendar_close")
    )
    
    return keyboard

def get_day_details_keyboard(date_str):
    """Клавиатура для просмотра деталей дня"""
    keyboard = InlineKeyboardMarkup(row_width=2)
    
    keyboard.add(
        InlineKeyboardButton("👥 По сотрудникам", callback_data=f"day_employees_{date_str}"),
        InlineKeyboardButton("⚙️ По операциям", callback_data=f"day_operations_{date_str}"),
        InlineKeyboardButton("📊 Сводка", callback_data=f"day_summary_{date_str}"),
        InlineKeyboardButton("🔙 Назад к календарю", callback_data="calendar_back")
    )
    
    return keyboard

# ==================== КЛАВИАТУРЫ ДЛЯ РЕДАКТИРОВАНИЯ ====================

def get_edit_options_keyboard():
    """Клавиатура для выбора редактирования"""
    keyboard = ReplyKeyboardMarkup(resize_keyboard=True, row_width=2)
    
    keyboard.add(
        KeyboardButton("📝 Редактировать операции"),
        KeyboardButton("👥 Редактировать сотрудников"),
        KeyboardButton("⚙️ Редактировать типы операций"),
        KeyboardButton("📋 Редактировать выплаты")
    )
    
    keyboard.add(KeyboardButton("🔙 Назад"))
    
    return keyboard

def get_operations_edit_keyboard():
    """Клавиатура для редактирования операций"""
    keyboard = ReplyKeyboardMarkup(resize_keyboard=True, row_width=2)
    
    keyboard.add(
        KeyboardButton("🔍 Найти операцию"),
        KeyboardButton("✏️ Изменить операцию"),
        KeyboardButton("🗑️ Удалить операцию"),
        KeyboardButton("📋 Список операций")
    )
    
    keyboard.add(KeyboardButton("🔙 Назад"))
    
    return keyboard

def get_employees_edit_keyboard():
    """Клавиатура для редактирования сотрудников"""
    keyboard = ReplyKeyboardMarkup(resize_keyboard=True, row_width=2)
    
    keyboard.add(
        KeyboardButton("🔍 Найти сотрудника"),
        KeyboardButton("✏️ Изменить данные"),
        KeyboardButton("🗑️ Удалить сотрудника"),
        KeyboardButton("📋 Список сотрудников")
    )
    
    keyboard.add(KeyboardButton("🔙 Назад"))
    
    return keyboard

# ==================== ВСПОМОГАТЕЛЬНЫЕ КЛАВИАТУРЫ ====================

def get_cancel_keyboard():
    """Клавиатура с кнопкой отмены"""
    keyboard = ReplyKeyboardMarkup(resize_keyboard=True)
    keyboard.add(KeyboardButton("❌ Отмена"))
    return keyboard

def get_back_keyboard():
    """Клавиатура с кнопкой возврата"""
    keyboard = ReplyKeyboardMarkup(resize_keyboard=True)
    keyboard.add(KeyboardButton("🔙 Назад"))
    return keyboard

def get_yes_no_keyboard():
    """Клавиатура с Да/Нет"""
    keyboard = ReplyKeyboardMarkup(resize_keyboard=True, row_width=2)
    keyboard.add(
        KeyboardButton("✅ Да"),
        KeyboardButton("❌ Нет")
    )
    return keyboard

def get_report_period_keyboard():
    """Клавиатура для выбора периода отчетов"""
    keyboard = ReplyKeyboardMarkup(resize_keyboard=True, row_width=2)
    
    keyboard.add(
        KeyboardButton("📅 Сегодня"),
        KeyboardButton("📅 Неделя"),
        KeyboardButton("📅 Месяц"),
        KeyboardButton("📅 Год"),
        KeyboardButton("📅 Все время"),
        KeyboardButton("📅 Выбрать период")
    )
    
    return keyboard

def get_management_keyboard():
    """Клавиатура для управления данными"""
    keyboard = ReplyKeyboardMarkup(resize_keyboard=True, row_width=2)
    
    keyboard.add(
        KeyboardButton("👥 Список сотрудников"),
        KeyboardButton("⚙️ Список операций"),
        KeyboardButton("👥 Список пользователей"),
        KeyboardButton("📋 Активность системы")
    )
    
    keyboard.add(KeyboardButton("🔙 Назад"))
    
    return keyboard

def get_admin_management_keyboard():
    """Клавиатура для управления администраторами"""
    keyboard = ReplyKeyboardMarkup(resize_keyboard=True, row_width=2)
    
    keyboard.add(
        KeyboardButton("👑 Добавить админа"),
        KeyboardButton("🗑️ Удалить админа"),
        KeyboardButton("📋 Список админов"),
        KeyboardButton("🔄 Изменить роль")
    )
    
    keyboard.add(KeyboardButton("🔙 Назад"))
    
    return keyboard

def get_employee_operations_keyboard(operations, show_hourly=True):
    """Клавиатура операций для сотрудника"""
    keyboard = types.ReplyKeyboardMarkup(resize_keyboard=True, row_width=2)
    
    if show_hourly:
        keyboard.add(types.KeyboardButton("⏰ Почасовая работа"))
    
    for operation in operations:
        keyboard.add(types.KeyboardButton(f"⚙️ {operation.name}"))
    
    keyboard.add(
        types.KeyboardButton("✅ Завершить день"),
        types.KeyboardButton("❌ Отмена")
    )
    
    return keyboard

def get_continue_keyboard():
    """Клавиатура для продолжения добавления операций"""
    keyboard = ReplyKeyboardMarkup(resize_keyboard=True, row_width=2)
    keyboard.add(
        KeyboardButton("➕ Добавить еще операцию"),
        KeyboardButton("⏰ Добавить часовую работу"),
        KeyboardButton("✅ Завершить день"),
        KeyboardButton("❌ Отмена")
    )
    return keyboard

def get_categories_for_employee_keyboard(categories):
    """Клавиатура категорий для сотрудника"""
    keyboard = types.ReplyKeyboardMarkup(resize_keyboard=True, row_width=2)
    
    for category in categories:
        keyboard.add(types.KeyboardButton(f"📁 {category.name}"))
    
    keyboard.add(
        types.KeyboardButton("⏰ Почасовая работа"),
        types.KeyboardButton("❌ Отмена")
    )
    
    return keyboard

def get_categories_keyboard_management():
    """Клавиатура для управления категориями"""
    keyboard = ReplyKeyboardMarkup(resize_keyboard=True, row_width=2)
    
    keyboard.add(
        KeyboardButton("📁 Список категорий"),
        KeyboardButton("➕ Добавить категорию"),
        KeyboardButton("✏️ Изменить категорию"),
        KeyboardButton("🗑️ Удалить категорию"),
        KeyboardButton("⚙️ Операции по категориям"),
        KeyboardButton("🔙 Назад")
    )
    
    return keyboard

def get_categories_selection_keyboard(categories, include_back=True):
    """Клавиатура для выбора категории"""
    keyboard = ReplyKeyboardMarkup(resize_keyboard=True, row_width=2)
    
    for category in categories:
        keyboard.add(KeyboardButton(f"📁 {category.name}"))
    
    if include_back:
        keyboard.add(KeyboardButton("🔙 Назад"))
    
    return keyboard

# ==================== СТАРЫЕ ФУНКЦИИ ДЛЯ ОБРАТНОЙ СОВМЕСТИМОСТИ ====================

def get_main_keyboard():
    """Старшая функция для обратной совместимости"""
    return get_keyboard_by_role("admin")

def get_confirm_keyboard():
    """Старшая функция для обратной совместимости"""
    keyboard = ReplyKeyboardMarkup(resize_keyboard=True, row_width=2)
    keyboard.add(
        KeyboardButton("✅ Подтвердить"),
        KeyboardButton("❌ Отмена")
    )
    return keyboard

def get_period_keyboard():
    """Старшая функция для обратной совместимости"""
    return get_report_period_keyboard()

def get_report_type_keyboard():
    """Старшая функция для обратной совместимости"""
    keyboard = ReplyKeyboardMarkup(resize_keyboard=True, row_width=2)
    keyboard.add(
        KeyboardButton("📋 Отчет по сотрудникам"),
        KeyboardButton("⚙️ Отчет по операциям"),
        KeyboardButton("🔙 Назад")
    )
    return keyboard

def get_operations_keyboard(operations, prefix="work_operation"):
    """Старшая функция для обратной совместимости"""
    keyboard = ReplyKeyboardMarkup(resize_keyboard=True, row_width=2)
    
    keyboard.add(KeyboardButton("⏰ Почасовая работа"))
    
    for operation in operations:
        keyboard.add(KeyboardButton(f"⚙️ {operation.name}"))
    
    keyboard.add(KeyboardButton("❌ Отмена"))
    
    return keyboard

def get_employees_keyboard(employees, prefix="work_employee"):
    """Старшая функция для обратной совместимости"""
    keyboard = ReplyKeyboardMarkup(resize_keyboard=True, row_width=2)
    
    for employee in employees:
        keyboard.add(KeyboardButton(f"👤 {employee.name}"))
    
    keyboard.add(KeyboardButton("❌ Отмена"))
    
    return keyboard

# Добавим в конец файла:

def get_categories_keyboard_management():
    """Клавиатура для управления категориями"""
    keyboard = ReplyKeyboardMarkup(resize_keyboard=True, row_width=2)
    
    keyboard.add(
        KeyboardButton("📁 Список категорий"),
        KeyboardButton("➕ Добавить категорию"),
        KeyboardButton("✏️ Изменить категорию"),
        KeyboardButton("🗑️ Удалить категорию"),
        KeyboardButton("⚙️ Операции по категориям"),
        KeyboardButton("🔙 Назад")
    )
    
    return keyboard

def get_categories_selection_keyboard(categories, include_back=True):
    """Клавиатура для выбора категории"""
    keyboard = ReplyKeyboardMarkup(resize_keyboard=True, row_width=2)
    
    for category in categories:
        keyboard.add(KeyboardButton(f"📁 {category.name}"))
    
    if include_back:
        keyboard.add(KeyboardButton("🔙 Назад"))
    
    return keyboard