import logging
from datetime import datetime, timedelta, date
from aiogram import Bot, Dispatcher, types, executor
from aiogram.dispatcher import FSMContext
from aiogram.dispatcher.filters import Command
from aiogram.contrib.fsm_storage.memory import MemoryStorage
from aiogram.dispatcher.filters.state import State, StatesGroup
from sqlalchemy import func, and_, or_
import calendar
import json
import os

# ==================== НАСТРОЙКА ЛОГИРОВАНИЯ ====================
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s',
    handlers=[
        logging.FileHandler('bot_debug.log'),
        logging.StreamHandler()
    ]
)

logger = logging.getLogger(__name__)

# ==================== ИМПОРТ МОДУЛЕЙ ПРОЕКТА ====================
import config
from database import Session, User, UserRole, Employee, Operation, OperationLog, Payment, DailySummary, OperationStatus, OperationCategory
from keyboards import (
    get_keyboard_by_role,
    get_cancel_keyboard,
    get_back_keyboard,
    get_report_period_keyboard,
    get_management_keyboard,
    get_admin_management_keyboard,
    get_employee_operations_keyboard,
    get_calendar_keyboard,
    get_day_details_keyboard,
    get_edit_options_keyboard,
    get_operations_edit_keyboard,
    get_employees_edit_keyboard,
    get_continue_keyboard,
    get_yes_no_keyboard,
    get_categories_keyboard
)
from auth import (
    get_or_create_user,
    get_user_role,
    is_super_admin,
    is_admin,
    is_employee,
    get_user_employee,
    set_user_role,
    link_employee_to_user,
    can_edit_operation,
    can_delete_operation
)

# ==================== ИНИЦИАЛИЗАЦИЯ БОТА ====================
bot = Bot(token=config.BOT_TOKEN)
storage = MemoryStorage()
dp = Dispatcher(bot, storage=storage)

# ==================== КЛАССЫ СОСТОЯНИЙ FSM ====================
class WorkEntry(StatesGroup):
    """Состояния для внесения работы (админ)"""
    selecting_employee = State()
    selecting_category = State()  # Новая: выбор категории
    selecting_operation = State()
    entering_quantity = State()
    entering_date = State()
    confirming = State()

class EmployeeWorkEntry(StatesGroup):
    """Состояния для внесения работы сотрудником"""
    selecting_category = State()  # Новая: выбор категории
    selecting_operation = State()
    entering_quantity = State()
    confirming = State()
    adding_more = State()

class AddEmployee(StatesGroup):
    """Состояния для добавления сотрудника"""
    entering_name = State()
    entering_position = State()
    entering_hourly_rate = State()
    entering_telegram_id = State()
    entering_phone = State()
    confirming = State()

class AddOperation(StatesGroup):
    """Состояния для добавления операции"""
    selecting_category = State()  # Новая: выбор категории
    entering_name = State()
    entering_cost = State()
    entering_description = State()
    confirming = State()

class AddCategory(StatesGroup):
    """Состояния для добавления категории операций"""
    entering_name = State()
    entering_description = State()
    confirming = State()

class EditOperation(StatesGroup):
    """Состояния для изменения стоимости операции"""
    selecting_operation = State()
    entering_new_cost = State()
    confirming = State()

class PaymentState(StatesGroup):
    """Состояния для выплаты зарплаты"""
    selecting_employee = State()
    entering_amount = State()
    entering_comment = State()
    entering_payment_method = State()
    confirming = State()

class ReportState(StatesGroup):
    """Состояния для генерации отчетов"""
    selecting_type = State()
    selecting_period = State()

class AdminManagement(StatesGroup):
    """Состояния для управления администраторами"""
    selecting_action = State()
    entering_telegram_id = State()
    selecting_admin_to_remove = State()

class CalendarState(StatesGroup):
    """Состояния для работы с календарем"""
    viewing_calendar = State()
    viewing_day = State()
    selecting_view_type = State()

class EditOperationsState(StatesGroup):
    """Состояния для редактирования операций"""
    selecting_action = State()
    choosing_operation_action = State()
    finding_operation = State()
    selecting_operation_to_edit = State()
    editing_quantity = State()
    editing_date = State()
    confirming_edit = State()
    selecting_operation_to_delete = State()
    confirming_delete = State()

class EditEmployeesState(StatesGroup):
    """Состояния для редактирования сотрудников"""
    selecting_action = State()
    choosing_employee_action = State()
    finding_employee = State()
    selecting_employee_to_edit = State()
    editing_name = State()
    editing_rate = State()
    editing_position = State()
    editing_phone = State()
    editing_telegram_id = State()
    confirming_edit = State()
    selecting_employee_to_deactivate = State()
    confirming_deactivate = State()

class EditOperationTypeState(StatesGroup):
    """Состояния для редактирования типов операций"""
    selecting_action = State()
    selecting_category = State()  # Новая: выбор категории
    selecting_operation_type = State()
    editing_name = State()
    editing_cost = State()
    editing_category = State()  # Новая: изменение категории
    confirming_edit = State()
    selecting_to_delete = State()
    confirming_delete = State()

class DeleteEmployeeState(StatesGroup):
    """Состояния для удаления сотрудника"""
    confirming = State()

class DeleteOperationState(StatesGroup):
    """Состояния для удаления операции"""
    confirming = State()

# ==================== ВСПОМОГАТЕЛЬНЫЕ ФУНКЦИИ ====================
def calculate_balance(employee_id, end_date=None):
    """Рассчитывает баланс сотрудника"""
    with Session() as session:
        # Рассчитываем заработанное (только подтвержденные операции)
        earned_query = session.query(
            func.sum(
                func.coalesce(OperationLog.quantity * Operation.cost, 0) +
                func.coalesce(OperationLog.hourly_hours * Employee.hourly_rate, 0)
            )
        ).outerjoin(Operation, OperationLog.operation_id == Operation.id)\
         .join(Employee, OperationLog.employee_id == Employee.id)\
         .filter(OperationLog.employee_id == employee_id)\
         .filter(OperationLog.confirmed == 1)\
         .filter(OperationLog.status == OperationStatus.APPROVED)
        
        if end_date:
            earned_query = earned_query.filter(OperationLog.work_date <= end_date)
        
        earned = earned_query.scalar() or 0
        
        # Рассчитываем выплаченное
        paid_query = session.query(func.sum(Payment.amount)).filter(Payment.employee_id == employee_id)
        if end_date:
            paid_query = paid_query.filter(Payment.date <= end_date)
        
        paid = paid_query.scalar() or 0
        
        return {
            'earned': float(earned),
            'paid': float(paid),
            'balance': float(earned - paid)
        }

def get_period_dates(period):
    """Возвращает даты начала и конца периода"""
    now = datetime.now()
    today = date.today()
    
    if period == 'today':
        start_date = today
        end_date = today
    elif period == 'week':
        start_date = today - timedelta(days=today.weekday())
        end_date = today
    elif period == 'month':
        start_date = today.replace(day=1)
        end_date = today
    elif period == 'year':
        start_date = today.replace(month=1, day=1)
        end_date = today
    else:  # all
        start_date = None
        end_date = None
    
    return start_date, end_date

def format_date(date_obj):
    """Форматирует дату для отображения"""
    if isinstance(date_obj, str):
        try:
            date_obj = datetime.strptime(date_obj, '%Y-%m-%d').date()
        except:
            return date_obj
    
    return date_obj.strftime('%d.%m.%Y')

def get_day_summary(date_str):
    """Получает сводку за день"""
    with Session() as session:
        # Получаем все операции за день
        operations = session.query(OperationLog).filter(
            OperationLog.work_date == date_str,
            OperationLog.confirmed == 1,
            OperationLog.status == OperationStatus.APPROVED
        ).all()
        
        # Получаем сотрудников, которые работали в этот день
        employees = session.query(Employee).join(OperationLog).filter(
            OperationLog.work_date == date_str,
            OperationLog.confirmed == 1,
            OperationLog.status == OperationStatus.APPROVED
        ).distinct().all()
        
        # Считаем общую сумму
        total_amount = 0
        for op in operations:
            if op.is_hourly:
                total_amount += op.hourly_hours * op.employee.hourly_rate
            else:
                total_amount += op.quantity * op.operation.cost
        
        return {
            'date': date_str,
            'total_operations': len(operations),
            'total_employees': len(employees),
            'total_amount': total_amount,
            'operations': operations,
            'employees': employees
        }

async def save_daily_summary(employee_id, work_date, operations_data):
    """Сохраняет ежедневную сводку"""
    with Session() as session:
        # Проверяем, есть ли уже сводка за этот день
        summary = session.query(DailySummary).filter(
            DailySummary.employee_id == employee_id,
            DailySummary.date == work_date
        ).first()
        
        # Считаем общую сумму за день
        total_amount = 0
        hourly_hours = 0
        hourly_amount = 0
        operations_list = []
        
        for op in operations_data:
            if op.get('is_hourly'):
                hours = op.get('hours', 0)
                employee = session.query(Employee).filter(Employee.id == employee_id).first()
                amount = hours * (employee.hourly_rate or 0)
                hourly_hours += hours
                hourly_amount += amount
                total_amount += amount
                operations_list.append({
                    'type': 'hourly',
                    'hours': hours,
                    'amount': amount
                })
            else:
                operation = session.query(Operation).filter(Operation.id == op.get('operation_id')).first()
                if operation:
                    amount = op.get('quantity', 0) * operation.cost
                    total_amount += amount
                    operations_list.append({
                        'type': 'operation',
                        'operation_id': op.get('operation_id'),
                        'operation_name': operation.name,
                        'quantity': op.get('quantity', 0),
                        'amount': amount
                    })
        
        if summary:
            # Обновляем существующую сводку
            summary.total_amount = total_amount
            summary.total_operations = len(operations_data)
            summary.hourly_hours = hourly_hours
            summary.hourly_amount = hourly_amount
            summary.operations_json = json.dumps(operations_list, ensure_ascii=False)
            summary.updated_at = datetime.now()
        else:
            # Создаем новую сводку
            summary = DailySummary(
                employee_id=employee_id,
                date=work_date,
                total_amount=total_amount,
                total_operations=len(operations_data),
                hourly_hours=hourly_hours,
                hourly_amount=hourly_amount,
                operations_json=json.dumps(operations_list, ensure_ascii=False)
            )
            session.add(summary)
        
        session.commit()

def check_access_decorator(role_required=None):
    """Декоратор для проверки доступа"""
    def decorator(func):
        async def wrapper(message: types.Message, *args, **kwargs):
            telegram_id = str(message.from_user.id)
            
            # Получаем данные пользователя
            user_data = await get_or_create_user(
                telegram_id=telegram_id,
                username=message.from_user.username,
                first_name=message.from_user.first_name,
                last_name=message.from_user.last_name
            )
            
            # ДЛЯ ДИАГНОСТИКИ - выведем информацию о пользователе
            try:
                if hasattr(user_data, 'role'):  # Это объект User
                    role_info = user_data.role.value if isinstance(user_data.role, UserRole) else user_data.role
                else:  # Это словарь
                    role_info = user_data['role'].value if isinstance(user_data['role'], UserRole) else user_data['role']
                
                logger.info(f"User {telegram_id} role: {role_info}")
            except Exception as e:
                logger.error(f"Error getting role for user {telegram_id}: {e}")
            
            # Проверяем доступ
            if role_required:
                # Получаем роль, учитывая тип user_data
                if hasattr(user_data, 'role'):  # Объект User
                    if isinstance(user_data.role, UserRole):
                        user_role = user_data.role.value
                    else:
                        user_role = user_data.role
                else:  # Словарь
                    if isinstance(user_data['role'], UserRole):
                        user_role = user_data['role'].value
                    else:
                        user_role = user_data['role']
                
                # Если требуется роль employee, но пользователь не админ/суперадмин, проверяем привязку к сотруднику
                if role_required == "employee" and user_role != "employee":
                    # Проверяем, есть ли сотрудник с таким Telegram ID
                    employee = get_user_employee(telegram_id)
                    if employee:
                        # Обновляем роль пользователя
                        from auth import set_user_role
                        await set_user_role(telegram_id, "employee")
                        user_role = "employee"
                        logger.info(f"User {telegram_id} updated to employee (linked to {employee.name})")
                    else:
                        await message.answer(
                            "❌ Вы не привязаны к сотруднику.\n\n"
                            f"Ваш Telegram ID: {telegram_id}\n"
                            "Обратитесь к администратору для привязки."
                        )
                        return
                
                if role_required == "super_admin" and user_role != "super_admin":
                    await message.answer("❌ Только супер-админ имеет доступ к этой функции.")
                    return
                elif role_required == "admin" and user_role not in ["super_admin", "admin"]:
                    await message.answer("❌ Только администратор имеет доступ к этой функции.")
                    return
            
            # Передаем user_data в функцию
            kwargs['user_data'] = user_data
            
            # Определяем, какие аргументы может принять функция
            import inspect
            sig = inspect.signature(func)
            params = sig.parameters
            
            # Подготавливаем аргументы для вызова
            call_kwargs = {}
            
            # Проверяем, принимает ли функция state
            if 'state' in params and 'state' in kwargs:
                call_kwargs['state'] = kwargs['state']
            
            # Проверяем, принимает ли функцию user_data
            if 'user_data' in params:
                call_kwargs['user_data'] = user_data
            
            # Передаем message и остальные args
            return await func(message, *args, **call_kwargs)
        
        return wrapper
    return decorator

def get_role_from_user_data(user_data):
    """Универсальная функция для получения роли из user_data (словарь или объект)"""
    if isinstance(user_data, dict):
        # Это словарь
        role_value = user_data.get('role')
        if role_value is None:
            return "employee"  # значение по умолчанию
        elif hasattr(role_value, 'value'):
            return role_value.value
        else:
            return str(role_value)
    else:
        # Это объект User
        role_value = user_data.role
        if role_value is None:
            return "employee"  # значение по умолчанию
        elif hasattr(role_value, 'value'):
            return role_value.value
        else:
            return str(role_value)

# ==================== КОМАНДА /START ====================
@dp.message_handler(Command("start"))
async def cmd_start(message: types.Message):
    """Обработчик команды /start"""
    telegram_id = str(message.from_user.id)
    
    user_data = await get_or_create_user(
        telegram_id=telegram_id,
        username=message.from_user.username,
        first_name=message.from_user.first_name,
        last_name=message.from_user.last_name
    )
    
    # Проверяем, есть ли сотрудник с таким Telegram ID
    employee = get_user_employee(telegram_id)
    
    # Если сотрудник найден, обновляем роль пользователя
    if employee:
        from auth import set_user_role
        await set_user_role(telegram_id, "employee")
        user_data['role'] = "employee"
        role = "employee"
    else:
        role = user_data['role'] if isinstance(user_data['role'], str) else user_data['role'].value
    
    keyboard = get_keyboard_by_role(role)
    
    if role == "super_admin":
        greeting = "👑 Добро пожаловать, Супер-Админ!"
    elif role == "admin":
        greeting = "👨‍💼 Добро пожаловать, Администратор!"
    elif role == "employee" and employee:
        greeting = f"👤 Добро пожаловать, {employee.name}!"
    else:
        greeting = "👤 Добро пожаловать!"
    
    await message.answer(
        f"{greeting}\n\n"
        f"Ваш ID: {telegram_id}\n"
        f"Роль: {role}",
        reply_markup=keyboard
    )
    
    # Если сотрудник не привязан, показываем инструкцию
    if role not in ["super_admin", "admin"] and not employee:
        await message.answer(
            "⚠️ Ваш аккаунт не привязан к сотруднику.\n"
            "Для доступа к функциям сотрудника обратитесь к администратору.\n\n"
            f"Ваш Telegram ID для привязки: `{telegram_id}`\n\n"
            "Администратор должен использовать команду:\n"
            f"`/bind <id_сотрудника> {telegram_id}`",
            parse_mode="Markdown"
        )

# ==================== КАЛЕНДАРЬ - ИСПРАВЛЕННЫЙ ОБРАБОТЧИК ====================
@dp.message_handler(text="📅 Календарь")
async def show_calendar(message: types.Message):
    """Показ календаря"""
    now = datetime.now()
    keyboard = get_calendar_keyboard(now.year, now.month)
    await message.answer(
        "📅 Выберите дату для просмотра:",
        reply_markup=keyboard
    )

@dp.callback_query_handler(lambda c: c.data.startswith('calendar_'))
async def process_calendar(callback_query: types.CallbackQuery):
    """Обработка действий с календарем"""
    data = callback_query.data
    
    if data == 'calendar_close':
        await callback_query.message.delete()
        await callback_query.answer()
        return
    
    elif data == 'calendar_today':
        now = datetime.now()
        keyboard = get_calendar_keyboard(now.year, now.month)
        await callback_query.message.edit_reply_markup(reply_markup=keyboard)
    
    elif data.startswith('calendar_prev_'):
        _, _, year, month = data.split('_')
        year = int(year)
        month = int(month)
        
        if month == 1:
            month = 12
            year -= 1
        else:
            month -= 1
        
        keyboard = get_calendar_keyboard(year, month)
        await callback_query.message.edit_reply_markup(reply_markup=keyboard)
    
    elif data.startswith('calendar_next_'):
        _, _, year, month = data.split('_')
        year = int(year)
        month = int(month)
        
        if month == 12:
            month = 1
            year += 1
        else:
            month += 1
        
        keyboard = get_calendar_keyboard(year, month)
        await callback_query.message.edit_reply_markup(reply_markup=keyboard)
    
    elif data.startswith('calendar_day_'):
        _, _, date_str = data.split('_')
        
        telegram_id = str(callback_query.from_user.id)
        
        # Получаем роль пользователя напрямую из базы
        with Session() as session:
            user = session.query(User).filter(User.telegram_id == telegram_id).first()
            if not user:
                await callback_query.answer("❌ Пользователь не найден")
                return
            
            role = user.role.value if isinstance(user.role, UserRole) else user.role
        
        if role == UserRole.EMPLOYEE or role == 'employee':
            # Сотрудник видит только свои записи
            employee = get_user_employee(telegram_id)
            if employee:
                with Session() as session:
                    employee_operations = session.query(OperationLog).filter(
                        OperationLog.employee_id == employee.id,
                        OperationLog.work_date == date_str,
                        OperationLog.confirmed == 1,
                        OperationLog.status == OperationStatus.APPROVED
                    ).all()
                    
                    if employee_operations:
                        text = f"📅 Ваши операции за {format_date(date_str)}:\n\n"
                        total = 0
                        
                        for op in employee_operations:
                            if op.is_hourly:
                                amount = op.hourly_hours * op.employee.hourly_rate
                                text += f"⏰ Почасовая работа: {op.hourly_hours} ч. = {amount:.2f} руб.\n"
                                total += amount
                            else:
                                amount = op.quantity * op.operation.cost
                                text += f"⚙️ {op.operation.name}: {op.quantity} шт. = {amount:.2f} руб.\n"
                                total += amount
                        
                        text += f"\n💰 Итого за день: {total:.2f} руб."
                    else:
                        text = f"📅 За {format_date(date_str)} у вас нет записей."
            else:
                text = "❌ Ваш аккаунт не привязан к сотруднику."
            
            await callback_query.message.edit_text(text)
        
        else:
            # Админ или супер-админ видят все
            summary = get_day_summary(date_str)
            text = f"📅 Сводка за {format_date(date_str)}:\n\n"
            text += f"👥 Работало сотрудников: {summary['total_employees']}\n"
            text += f"⚙️ Всего операций: {summary['total_operations']}\n"
            text += f"💰 Общая сумма: {summary['total_amount']:.2f} руб.\n\n"
            
            if summary['employees']:
                text += "Сотрудники, которые работали:\n"
                for emp in summary['employees']:
                    text += f"• {emp.name}\n"
            
            keyboard = get_day_details_keyboard(date_str)
            await callback_query.message.edit_text(text, reply_markup=keyboard)
    
    elif data == 'calendar_back':
        now = datetime.now()
        keyboard = get_calendar_keyboard(now.year, now.month)
        await callback_query.message.edit_text(
            "📅 Выберите дату для просмотра:",
            reply_markup=keyboard
        )
    
    await callback_query.answer()

# ==================== РЕДАКТИРОВАНИЕ ЗАПИСЕЙ (ТОЛЬКО СУПЕР-АДМИН) ====================
@dp.message_handler(text="⚙️ Редактировать записи")
@check_access_decorator(role_required="super_admin")
async def edit_records_menu(message: types.Message, state: FSMContext, user_data: dict):
    """Меню редактирования записей"""
    await message.answer(
        "🔧 Выберите что хотите редактировать:",
        reply_markup=get_edit_options_keyboard()
    )
    await EditOperationsState.selecting_action.set()

@dp.message_handler(text="📝 Редактировать операции", state=EditOperationsState.selecting_action)
@check_access_decorator(role_required="super_admin")
async def edit_operations_start(message: types.Message, state: FSMContext, user_data: dict):
    """Начало редактирования операций"""
    await message.answer(
        "⚙️ Редактирование операций:\n"
        "Выберите действие:",
        reply_markup=get_operations_edit_keyboard()
    )
    await EditOperationsState.choosing_operation_action.set()

@dp.message_handler(text="👥 Редактировать сотрудников", state=EditOperationsState.selecting_action)
@check_access_decorator(role_required="super_admin")
async def edit_employees_start(message: types.Message, state: FSMContext, user_data: dict):
    """Начало редактирования сотрудников"""
    await message.answer(
        "👥 Редактирование сотрудников:\n"
        "Выберите действие:",
        reply_markup=get_employees_edit_keyboard()
    )
    await EditEmployeesState.choosing_employee_action.set()

@dp.message_handler(text="💰 Редактировать типы операций", state=EditOperationsState.selecting_action)
@check_access_decorator(role_required="super_admin")
async def edit_operation_types_start(message: types.Message, state: FSMContext, user_data: dict):
    """Начало редактирования типов операций"""
    keyboard = types.ReplyKeyboardMarkup(
        resize_keyboard=True,
        row_width=2
    )
    keyboard.add(
        types.KeyboardButton("✏️ Изменить стоимость"),
        types.KeyboardButton("➕ Добавить операцию"),
        types.KeyboardButton("➕ Добавить категорию"),
        types.KeyboardButton("✏️ Изменить название"),
        types.KeyboardButton("🗑️ Удалить операцию"),
        types.KeyboardButton("🔙 Назад")
    )
    
    await message.answer(
        "💰 Редактирование типов операций:\n"
        "Выберите действие:",
        reply_markup=keyboard
    )
    await EditOperationTypeState.selecting_action.set()

# ==================== ДОБАВЛЕНИЕ ОПЕРАЦИИ С КАТЕГОРИЯМИ ====================
@dp.message_handler(text="⚙️ Добавить операцию")
@check_access_decorator(role_required="admin")
async def add_operation_start(message: types.Message, state: FSMContext):
    """Начало добавления операции с выбором категории"""
    with Session() as session:
        categories = session.query(OperationCategory).filter(OperationCategory.is_active == True).all()
    
    if not categories:
        # Если нет категорий, создаем дефолтную
        with Session() as session:
            default_category = OperationCategory(name="Общие", description="Общие операции")
            session.add(default_category)
            session.commit()
            categories = [default_category]
    
    keyboard = get_categories_keyboard(categories)
    keyboard.add(types.KeyboardButton("❌ Отмена"))
    
    await message.answer("Выберите категорию операции:", reply_markup=keyboard)
    await AddOperation.selecting_category.set()

@dp.message_handler(state=AddOperation.selecting_category)
async def add_operation_category(message: types.Message, state: FSMContext):
    """Обработка выбора категории при добавлении операции"""
    if message.text == "❌ Отмена":
        await message.answer("❌ Действие отменено.", reply_markup=get_keyboard_by_role("admin"))
        await state.finish()
        return
    
    category_name = message.text.replace("📁 ", "")
    
    with Session() as session:
        category = session.query(OperationCategory).filter(
            OperationCategory.name == category_name,
            OperationCategory.is_active == True
        ).first()
    
    if not category:
        await message.answer("❌ Категория не найдена!")
        return
    
    await state.update_data(category_id=category.id, category_name=category_name)
    await message.answer("Введите название операции:", reply_markup=get_cancel_keyboard())
    await AddOperation.entering_name.set()

@dp.message_handler(state=AddOperation.entering_name)
async def add_operation_name(message: types.Message, state: FSMContext):
    """Ввод названия операции"""
    if message.text == "❌ Отмена":
        await message.answer("❌ Действие отменено.", reply_markup=get_keyboard_by_role("admin"))
        await state.finish()
        return
    
    await state.update_data(name=message.text)
    await message.answer("Введите стоимость операции:", reply_markup=get_cancel_keyboard())
    await AddOperation.entering_cost.set()

@dp.message_handler(state=AddOperation.entering_cost)
async def add_operation_cost(message: types.Message, state: FSMContext):
    """Ввод стоимости операции"""
    if message.text == "❌ Отмена":
        await message.answer("❌ Действие отменено.", reply_markup=get_keyboard_by_role("admin"))
        await state.finish()
        return
    
    try:
        cost = float(message.text.replace(",", "."))
        await state.update_data(cost=cost)
        await message.answer("Введите описание операции:", reply_markup=get_cancel_keyboard())
        await AddOperation.entering_description.set()
    except ValueError:
        await message.answer("❌ Пожалуйста, введите число:")

@dp.message_handler(state=AddOperation.entering_description)
async def add_operation_description(message: types.Message, state: FSMContext):
    """Ввод описания операции"""
    if message.text == "❌ Отмена":
        await message.answer("❌ Действие отменено.", reply_markup=get_keyboard_by_role("admin"))
        await state.finish()
        return
    
    description = message.text.strip()
    if description == '':
        description = None
    
    data = await state.get_data()
    
    summary = (
        f"📋 Подтвердите данные операции:\n\n"
        f"📁 Категория: {data['category_name']}\n"
        f"⚙️ Название: {data['name']}\n"
        f"💰 Стоимость: {data['cost']} руб.\n"
        f"📝 Описание: {description or 'нет'}"
    )
    
    await state.update_data(description=description)
    
    keyboard = types.ReplyKeyboardMarkup(resize_keyboard=True, row_width=2)
    keyboard.add(
        types.KeyboardButton("✅ Подтвердить"),
        types.KeyboardButton("✏️ Изменить"),
        types.KeyboardButton("❌ Отмена")
    )
    
    await message.answer(summary, reply_markup=keyboard)
    await AddOperation.confirming.set()

@dp.message_handler(state=AddOperation.confirming)
async def confirm_add_operation(message: types.Message, state: FSMContext):
    """Подтверждение добавления операции"""
    if message.text == "❌ Отмена":
        await message.answer("❌ Действие отменено.", reply_markup=get_keyboard_by_role("admin"))
        await state.finish()
        return
    
    if message.text == "✏️ Изменить":
        await message.answer("Введите название операции:", reply_markup=get_cancel_keyboard())
        await AddOperation.entering_name.set()
        return
    
    if message.text == "✅ Подтвердить":
        data = await state.get_data()
        
        try:
            with Session() as session:
                operation = Operation(
                    name=data['name'],
                    cost=data['cost'],
                    description=data['description'],
                    category_id=data['category_id'],
                    is_active=True
                )
                session.add(operation)
                session.commit()
            
            await message.answer(
                f"✅ Операция '{data['name']}' добавлена в категорию '{data['category_name']}' с стоимостью {data['cost']} руб.!",
                reply_markup=get_keyboard_by_role("admin")
            )
            
        except Exception as e:
            await message.answer(f"❌ Ошибка сохранения: {str(e)}", reply_markup=get_keyboard_by_role("admin"))
        
        await state.finish()
    
    else:
        await message.answer("❌ Пожалуйста, выберите действие:", reply_markup=types.ReplyKeyboardMarkup(
            resize_keyboard=True, row_width=2
        ).add("✅ Подтвердить").add("✏️ Изменить").add("❌ Отмена"))

# ==================== ДОБАВЛЕНИЕ КАТЕГОРИИ ====================
@dp.message_handler(text="➕ Добавить категорию", state=EditOperationTypeState.selecting_action)
async def add_category_start(message: types.Message, state: FSMContext):
    """Начало добавления категории"""
    await message.answer("Введите название категории:", reply_markup=get_cancel_keyboard())
    await AddCategory.entering_name.set()

@dp.message_handler(state=AddCategory.entering_name)
async def add_category_name(message: types.Message, state: FSMContext):
    """Ввод названия категории"""
    if message.text == "❌ Отмена":
        await message.answer("❌ Действие отменено.", reply_markup=get_keyboard_by_role("super_admin"))
        await state.finish()
        return
    
    await state.update_data(name=message.text)
    await message.answer("Введите описание категории:", reply_markup=get_cancel_keyboard())
    await AddCategory.entering_description.set()

@dp.message_handler(state=AddCategory.entering_description)
async def add_category_description(message: types.Message, state: FSMContext):
    """Ввод описания категории"""
    if message.text == "❌ Отмена":
        await message.answer("❌ Действие отменено.", reply_markup=get_keyboard_by_role("super_admin"))
        await state.finish()
        return
    
    description = message.text.strip()
    if description == '':
        description = None
    
    data = await state.get_data()
    
    summary = (
        f"📋 Подтвердите данные категории:\n\n"
        f"📁 Название: {data['name']}\n"
        f"📝 Описание: {description or 'нет'}"
    )
    
    await state.update_data(description=description)
    
    keyboard = types.ReplyKeyboardMarkup(resize_keyboard=True, row_width=2)
    keyboard.add(
        types.KeyboardButton("✅ Подтвердить"),
        types.KeyboardButton("✏️ Изменить"),
        types.KeyboardButton("❌ Отмена")
    )
    
    await message.answer(summary, reply_markup=keyboard)
    await AddCategory.confirming.set()

@dp.message_handler(state=AddCategory.confirming)
async def confirm_add_category(message: types.Message, state: FSMContext):
    """Подтверждение добавления категории"""
    if message.text == "❌ Отмена":
        await message.answer("❌ Действие отменено.", reply_markup=get_keyboard_by_role("super_admin"))
        await state.finish()
        return
    
    if message.text == "✏️ Изменить":
        await message.answer("Введите название категории:", reply_markup=get_cancel_keyboard())
        await AddCategory.entering_name.set()
        return
    
    if message.text == "✅ Подтвердить":
        data = await state.get_data()
        
        try:
            with Session() as session:
                category = OperationCategory(
                    name=data['name'],
                    description=data['description'],
                    is_active=True
                )
                session.add(category)
                session.commit()
            
            await message.answer(
                f"✅ Категория '{data['name']}' добавлена!",
                reply_markup=get_keyboard_by_role("super_admin")
            )
            
        except Exception as e:
            await message.answer(f"❌ Ошибка сохранения: {str(e)}", reply_markup=get_keyboard_by_role("super_admin"))
        
        await state.finish()
    
    else:
        await message.answer("❌ Пожалуйста, выберите действие:", reply_markup=types.ReplyKeyboardMarkup(
            resize_keyboard=True, row_width=2
        ).add("✅ Подтвердить").add("✏️ Изменить").add("❌ Отмена"))

# ==================== ВНЕСЕНИЕ РАБОТЫ С КАТЕГОРИЯМИ ====================
@dp.message_handler(text="📝 Внести работу")
@check_access_decorator(role_required="admin")
async def enter_work_admin(message: types.Message, user_data: dict):
    """Внесение работы администратором"""
    with Session() as session:
        employees = session.query(Employee).filter(Employee.is_active == True).all()
    
    if not employees:
        await message.answer("❌ Нет активных сотрудников.")
        return
    
    keyboard = types.ReplyKeyboardMarkup(resize_keyboard=True, row_width=2)
    for employee in employees:
        keyboard.add(types.KeyboardButton(f"👤 {employee.name}"))
    keyboard.add(types.KeyboardButton("❌ Отмена"))
    
    await message.answer("Выберите сотрудника:", reply_markup=keyboard)
    await WorkEntry.selecting_employee.set()

@dp.message_handler(state=WorkEntry.selecting_employee)
async def select_work_employee_admin(message: types.Message, state: FSMContext):
    """Обработка выбора сотрудника для работы (админ)"""
    if message.text == "❌ Отмена":
        await message.answer("❌ Действие отменено.", reply_markup=get_keyboard_by_role("admin"))
        await state.finish()
        return
    
    employee_name = message.text.replace("👤 ", "")
    
    with Session() as session:
        employee = session.query(Employee).filter(Employee.name == employee_name, Employee.is_active == True).first()
    
    if not employee:
        await message.answer("❌ Сотрудник не найден!")
        await state.finish()
        return
    
    await state.update_data(employee_id=employee.id, employee_name=employee.name)
    
    # Теперь выбираем категорию
    with Session() as session:
        categories = session.query(OperationCategory).filter(OperationCategory.is_active == True).all()
    
    if not categories:
        await message.answer("❌ Нет доступных категорий операций.")
        await state.finish()
        return
    
    keyboard = get_categories_keyboard(categories)
    keyboard.add(types.KeyboardButton("⏰ Почасовая работа"))
    keyboard.add(types.KeyboardButton("❌ Отмена"))
    
    await message.answer(f"Сотрудник: {employee.name}\nВыберите категорию операции:", reply_markup=keyboard)
    await WorkEntry.selecting_category.set()

@dp.message_handler(state=WorkEntry.selecting_category)
async def select_work_category_admin(message: types.Message, state: FSMContext):
    """Обработка выбора категории (админ)"""
    if message.text == "❌ Отмена":
        await message.answer("❌ Действие отменено.", reply_markup=get_keyboard_by_role("admin"))
        await state.finish()
        return
    
    if message.text == "⏰ Почасовая работа":
        await state.update_data(is_hourly=True, category_id=None, operation_id=None, operation_name="Почасовая работа")
        await message.answer("Введите количество часов:", reply_markup=get_cancel_keyboard())
        await WorkEntry.entering_quantity.set()
        return
    
    # Выбрана категория, теперь показываем операции из этой категории
    category_name = message.text.replace("📁 ", "")
    
    with Session() as session:
        category = session.query(OperationCategory).filter(
            OperationCategory.name == category_name,
            OperationCategory.is_active == True
        ).first()
        
        if not category:
            await message.answer("❌ Категория не найдена!")
            await state.finish()
            return
        
        operations = session.query(Operation).filter(
            Operation.category_id == category.id,
            Operation.is_active == True
        ).all()
    
    if not operations:
        await message.answer("❌ В этой категории нет операций.")
        await state.finish()
        return
    
    await state.update_data(category_id=category.id, category_name=category_name, is_hourly=False)
    
    keyboard = types.ReplyKeyboardMarkup(resize_keyboard=True, row_width=2)
    for operation in operations:
        keyboard.add(types.KeyboardButton(f"⚙️ {operation.name}"))
    keyboard.add(types.KeyboardButton("❌ Отмена"))
    
    await message.answer(f"Категория: {category_name}\nВыберите операцию:", reply_markup=keyboard)
    await WorkEntry.selecting_operation.set()

# ==================== РЕДАКТИРОВАНИЕ СОТРУДНИКОВ - ИСПРАВЛЕННЫЙ ====================
@dp.message_handler(text="✏️ Изменить сотрудника", state=EditEmployeesState.choosing_employee_action)
async def edit_employee_select(message: types.Message, state: FSMContext):
    """Выбор сотрудника для редактирования"""
    await message.answer(
        "Введите ID сотрудника для редактирования:\n"
        "ID можно узнать через '🔍 Найти сотрудника' или командой /employees",
        reply_markup=get_cancel_keyboard()
    )
    await EditEmployeesState.selecting_employee_to_edit.set()

@dp.message_handler(state=EditEmployeesState.selecting_employee_to_edit)
async def process_employee_to_edit(message: types.Message, state: FSMContext):
    """Обработка выбора сотрудника для редактирования"""
    if message.text == "❌ Отмена":
        await message.answer("❌ Действие отменено.", reply_markup=get_employees_edit_keyboard())
        await EditEmployeesState.choosing_employee_action.set()
        return
    
    try:
        employee_id = int(message.text)
        
        with Session() as session:
            employee = session.query(Employee).filter(Employee.id == employee_id, Employee.is_active == True).first()
            
            if not employee:
                await message.answer("❌ Сотрудник не найден.")
                return
            
            await state.update_data(employee_id=employee_id)
            
            text = f"👤 Редактирование сотрудника:\n\n"
            text += f"ID: {employee.id}\n"
            text += f"Имя: {employee.name}\n"
            text += f"Должность: {employee.position or 'не указана'}\n"
            text += f"Ставка: {employee.hourly_rate or 0} руб.\n"
            text += f"Telegram ID: {employee.telegram_id or 'не привязан'}\n"
            text += f"Телефон: {employee.phone or 'не указан'}\n\n"
            text += "Что вы хотите изменить?"
            
            keyboard = types.ReplyKeyboardMarkup(resize_keyboard=True, row_width=2)
            keyboard.add(
                types.KeyboardButton("📝 Изменить имя"),
                types.KeyboardButton("💼 Изменить должность"),
                types.KeyboardButton("💰 Изменить ставку"),
                types.KeyboardButton("📞 Изменить телефон"),
                types.KeyboardButton("🆔 Изменить Telegram ID"),
                types.KeyboardButton("❌ Отмена")
            )
            
            await message.answer(text, reply_markup=keyboard)
            await EditEmployeesState.editing_name.set()
            
    except ValueError:
        await message.answer("❌ Неверный формат ID. Введите число:", reply_markup=get_cancel_keyboard())
    except Exception as e:
        await message.answer(f"❌ Ошибка: {str(e)}", reply_markup=get_cancel_keyboard())

@dp.message_handler(text="📝 Изменить имя", state=EditEmployeesState.editing_name)
async def edit_employee_name_start(message: types.Message, state: FSMContext):
    """Начало изменения имени сотрудника"""
    await message.answer("Введите новое имя сотрудника:", reply_markup=get_cancel_keyboard())
    await EditEmployeesState.editing_name.set()

@dp.message_handler(lambda message: message.text not in [
    "📝 Изменить имя", "💼 Изменить должность", "💰 Изменить ставку", 
    "📞 Изменить телефон", "🆔 Изменить Telegram ID", "❌ Отмена"
], state=EditEmployeesState.editing_name)
async def edit_employee_name_process(message: types.Message, state: FSMContext):
    """Обработка изменения имени сотрудника"""
    if message.text == "❌ Отмена":
        await message.answer("❌ Действие отменено.", reply_markup=get_employees_edit_keyboard())
        await EditEmployeesState.choosing_employee_action.set()
        return
    
    new_name = message.text.strip()
    data = await state.get_data()
    
    try:
        with Session() as session:
            employee = session.query(Employee).filter(Employee.id == data['employee_id']).first()
            if employee:
                old_name = employee.name
                employee.name = new_name
                session.commit()
                
                await message.answer(
                    f"✅ Имя сотрудника изменено!\n"
                    f"Было: {old_name}\n"
                    f"Стало: {new_name}",
                    reply_markup=get_employees_edit_keyboard()
                )
            else:
                await message.answer("❌ Сотрудник не найден.", reply_markup=get_employees_edit_keyboard())
        
        await EditEmployeesState.choosing_employee_action.set()
        
    except Exception as e:
        await message.answer(f"❌ Ошибка: {str(e)}", reply_markup=get_employees_edit_keyboard())

# Аналогично добавьте обработчики для других полей (должность, ставка, телефон, Telegram ID)

# ==================== УДАЛЕНИЕ ОПЕРАЦИИ - ИСПРАВЛЕННЫЙ ====================
@dp.message_handler(Command("delete_operation"))
@check_access_decorator(role_required="super_admin")
async def delete_operation_command(message: types.Message, state: FSMContext, user_data: dict):
    """Удаление операции"""
    args = message.text.split()[1:] if len(message.text.split()) > 1 else []
    
    if len(args) != 1:
        await message.answer(
            "🗑️ Удаление операции:\n\n"
            "📝 Использование: /delete_operation <id_операции>\n"
            "Пример: /delete_operation 1\n\n"
            "⚠️ Внимание: операция будет полностью удалена из базы данных!\n\n"
            "📋 Последние операции (команда /operations):"
        )
        return
    
    try:
        operation_id = int(args[0])
        
        with Session() as session:
            operation = session.query(OperationLog).filter(OperationLog.id == operation_id).first()
            
            if not operation:
                await message.answer("❌ Операция не найдена.")
                return
            
            # Сохраняем данные в state
            await state.update_data(
                operation_id=operation_id,
                operation_type="почасовая" if operation.is_hourly else "стандартная",
                employee_name=operation.employee.name,
                operation_name="Почасовая работа" if operation.is_hourly else operation.operation.name,
                quantity=operation.hourly_hours if operation.is_hourly else operation.quantity,
                date=operation.work_date,
                amount=operation.hourly_hours * operation.employee.hourly_rate if operation.is_hourly else operation.quantity * operation.operation.cost
            )
            
            keyboard = types.ReplyKeyboardMarkup(resize_keyboard=True, row_width=2)
            keyboard.add(
                types.KeyboardButton("✅ Да, удалить навсегда"),
                types.KeyboardButton("❌ Нет, отменить")
            )
            
            warning_text = f"⚠️ ⚠️ ⚠️ ВНИМАНИЕ! ⚠️ ⚠️ ⚠️\n\n"
            warning_text += f"Вы собираетесь УДАЛИТЬ операцию БЕЗ ВОЗМОЖНОСТИ ВОССТАНОВЛЕНИЯ!\n\n"
            warning_text += f"📋 Данные операции:\n"
            warning_text += f"   ID: {operation_id}\n"
            warning_text += f"   👤 Сотрудник: {operation.employee.name}\n"
            
            if operation.is_hourly:
                warning_text += f"   ⏰ Тип: Почасовая работа\n"
                warning_text += f"   ⏱️ Часов: {operation.hourly_hours}\n"
                warning_text += f"   💰 Сумма: {operation.hourly_hours * operation.employee.hourly_rate:.2f} руб.\n"
            else:
                warning_text += f"   ⚙️ Операция: {operation.operation.name}\n"
                warning_text += f"   📦 Количество: {operation.quantity}\n"
                warning_text += f"   💰 Сумма: {operation.quantity * operation.operation.cost:.2f} руб.\n"
            
            warning_text += f"   📅 Дата: {operation.work_date.strftime('%d.%m.%Y')}\n\n"
            warning_text += f"❗ Это действие НЕОБРАТИМО! ❗\n\n"
            warning_text += f"Вы уверены, что хотите удалить эту операцию?"
            
            await message.answer(warning_text, reply_markup=keyboard)
            await DeleteOperationState.confirming.set()
            
    except ValueError:
        await message.answer("❌ Неверный формат. ID операции должно быть числом.")
    except Exception as e:
        await message.answer(f"❌ Ошибка: {str(e)}")

@dp.message_handler(state=DeleteOperationState.confirming)
async def confirm_delete_operation(message: types.Message, state: FSMContext):
    """Подтверждение удаления операции"""
    if message.text == "❌ Нет, отменить":
        await message.answer("❌ Действие отменено.", reply_markup=get_keyboard_by_role("super_admin"))
        await state.finish()
        return
    
    if message.text == "✅ Да, удалить навсегда":
        data = await state.get_data()
        
        try:
            with Session() as session:
                operation = session.query(OperationLog).filter(OperationLog.id == data['operation_id']).first()
                
                if not operation:
                    await message.answer("❌ Операция не найдена.")
                    await state.finish()
                    return
                
                # Сохраняем информацию для отчета
                operation_info = {
                    'employee': operation.employee.name,
                    'type': "почасовая" if operation.is_hourly else "стандартная",
                    'name': "Почасовая работа" if operation.is_hourly else operation.operation.name,
                    'quantity': operation.hourly_hours if operation.is_hourly else operation.quantity,
                    'date': operation.work_date,
                    'amount': operation.hourly_hours * operation.employee.hourly_rate if operation.is_hourly else operation.quantity * operation.operation.cost
                }
                
                # Удаляем операцию
                session.delete(operation)
                session.commit()
                
                await message.answer(
                    f"🗑️ Операция успешно удалена!\n\n"
                    f"📋 Удаленные данные:\n"
                    f"   ID: {data['operation_id']}\n"
                    f"   👤 Сотрудник: {operation_info['employee']}\n"
                    f"   📅 Дата: {operation_info['date'].strftime('%d.%m.%Y')}\n"
                    f"   📦 Тип: {operation_info['type']}\n"
                    f"   ⚙️ Операция: {operation_info['name']}\n"
                    f"   🔢 Количество: {operation_info['quantity']}\n"
                    f"   💰 Сумма: {operation_info['amount']:.2f} руб.\n\n"
                    f"⚠️ Операция удалена без возможности восстановления!",
                    reply_markup=get_keyboard_by_role("super_admin")
                )
                
        except Exception as e:
            await message.answer(f"❌ Ошибка при удалении: {str(e)}", reply_markup=get_keyboard_by_role("super_admin"))
        
        await state.finish()
    else:
        await message.answer("❌ Пожалуйста, выберите действие:", reply_markup=types.ReplyKeyboardMarkup(
            resize_keyboard=True, row_width=2
        ).add("✅ Да, удалить навсегда").add("❌ Нет, отменить"))

# ==================== ОСТАЛЬНЫЕ ОБРАБОТЧИКИ (сохраняем из исходного кода) ====================

# ... (все остальные обработчики остаются без изменений, кроме тех, что указаны выше)

@dp.message_handler(Command("help"))
async def cmd_help(message: types.Message):
    """Справка по командам"""
    telegram_id = str(message.from_user.id)
    user_data = await get_or_create_user(telegram_id=telegram_id)
    role = get_role_from_user_data(user_data)
    
    help_text = "📖 Доступные команды:\n\n"
    
    # Общие команды
    help_text += "👤 Общие команды:\n"
    help_text += "  /start - Начать работу с ботом\n"
    help_text += "  /help - Показать эту справку\n"
    help_text += "  /check - Проверить привязку аккаунта\n"
    
    # Для сотрудников
    if role == "employee":
        help_text += "\n👤 Команды для сотрудников:\n"
        help_text += "  /start - Главное меню\n"
        help_text += "  /check - Проверить привязку\n"
    
    # Для администраторов
    if role in ["admin", "super_admin"]:
        help_text += "\n👨‍💼 Команды для администраторов:\n"
        help_text += "  /employees - Список сотрудников с ID\n"
        help_text += "  /delete_employee <id> - Удалить сотрудника\n"
        help_text += "  /bind <id_сотрудника> <telegram_id> - Привязать сотрудника\n"
        
        if role == "super_admin":
            help_text += "\n👑 Команды для супер-админов:\n"
            help_text += "  /operations - Список операций с ID\n"
            help_text += "  /delete_operation <id> - Удалить операцию\n"
    
    await message.answer(help_text)

@dp.message_handler(Command("operations"))
@check_access_decorator(role_required="super_admin")
async def list_all_operations(message: types.Message, user_data: dict):
    """Показать последние операции с ID"""
    with Session() as session:
        operations = session.query(OperationLog).order_by(OperationLog.id.desc()).limit(20).all()
    
    if not operations:
        await message.answer("❌ Операций не найдено.")
        return
    
    text = "📋 Последние операции (ID для редактирования):\n\n"
    
    for op in operations:
        if op.is_hourly:
            text += f"ID: {op.id} | ⏰ {op.employee.name} | {op.work_date.strftime('%d.%m.%Y')} | {op.hourly_hours} ч.\n"
        else:
            text += f"ID: {op.id} | ⚙️ {op.employee.name} | {op.work_date.strftime('%d.%m.%Y')} | {op.operation.name} x{op.quantity}\n"
    
    await message.answer(text)

@dp.message_handler(Command("employees"))
@check_access_decorator(role_required="admin")
async def list_all_employees(message: types.Message, user_data: dict):
    """Показать всех сотрудников с ID"""
    with Session() as session:
        employees = session.query(Employee).filter(Employee.is_active == True).all()
    
    if not employees:
        await message.answer("❌ Сотрудников не найдено.")
        return
    
    text = "👥 Список сотрудников (ID для редактирования):\n\n"
    
    for emp in employees:
        text += f"ID: {emp.id} | 👤 {emp.name} | 💼 {emp.position or 'нет'} | 💰 {emp.hourly_rate or 0} руб.\n"
    
    await message.answer(text)

# ==================== ЗАПУСК БОТА ====================
if __name__ == "__main__":
    print("=" * 60)
    print("🚀 БОТ ЗАПУЩЕН С РАСШИРЕННЫМ ФУНКЦИОНАЛОМ")
    print("=" * 60)
    print("👑 Уровни доступа:")
    print("   - Супер-Админ: полный доступ + управление админами")
    print("   - Админ: управление сотрудниками, операциями, выплатами")
    print("   - Сотрудник: внесение своей работы, просмотр баланса")
    print("=" * 60)
    print("📅 Календарь: просмотр работы за любой день")
    print("📝 Множественные операции: несколько операций за день")
    print("📁 Категории операций: удобная группировка операций")
    print("⚙️ Редактирование: супер-админ может редактировать все записи")
    print("=" * 60)
    print(f"👑 Супер-админ ID: {config.SUPER_ADMIN_ID}")
    print("=" * 60)
    
    try:
        executor.start_polling(dp, skip_updates=True)
    except Exception as e:
        logger.error(f"Ошибка запуска бота: {e}")
        print(f"❌ Ошибка запуска бота: {e}")