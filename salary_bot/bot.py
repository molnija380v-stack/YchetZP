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
from database import Session, User, Employee, Operation, OperationLog, Payment, DailySummary, OperationStatus, OperationCategory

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
    # Добавим отсутствующие функции
    get_categories_keyboard_management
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
# УДАЛИМ ДУБЛИРУЮЩИЕСЯ ОПРЕДЕЛЕНИЯ И ОСТАВИМ ТОЛЬКО ОДИН НАБОР

class UserRole:
    SUPER_ADMIN = 'super_admin'
    ADMIN = 'admin'
    EMPLOYEE = 'employee'

class WorkEntry(StatesGroup):
    """Состояния для внесения работы (админ)"""
    selecting_employee = State()
    selecting_category = State()
    selecting_operation = State()
    entering_quantity = State()
    entering_date = State()
    confirming = State()

class EmployeeWorkEntry(StatesGroup):
    """Состояния для внесения работы сотрудником"""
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
    selecting_category = State()
    entering_name = State()
    entering_cost = State()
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
    confirming_edit = State()
    selecting_employee_to_deactivate = State()
    confirming_deactivate = State()

class EditOperationTypeState(StatesGroup):
    """Состояния для редактирования типов операций"""
    selecting_action = State()
    selecting_operation_type = State()
    editing_name = State()
    editing_cost = State()
    confirming_edit = State()
    selecting_to_delete = State()
    confirming_delete = State()

class DeleteEmployeeState(StatesGroup):
    """Состояния для удаления сотрудника"""
    confirming = State()

class DeleteOperationState(StatesGroup):
    """Состояния для удаления операции"""
    confirming = State()

class CategoryManagement(StatesGroup):
    """Состояния для управления категориями"""
    selecting_action = State()
    entering_category_name = State()
    entering_category_description = State()
    selecting_category = State()
    confirming_delete = State()
    selecting_operation_for_category = State()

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
        # Преобразуем строку в datetime
        try:
            if isinstance(date_str, str):
                work_date = datetime.strptime(date_str, '%Y-%m-%d').date()
            else:
                work_date = date_str
            
            # Получаем все операции за день
            operations = session.query(OperationLog).filter(
                OperationLog.work_date == work_date,
                OperationLog.confirmed == 1,
                OperationLog.status == OperationStatus.APPROVED
            ).all()
            
            # Получаем сотрудников, которые работали в этот день
            employees = session.query(Employee).join(OperationLog).filter(
                OperationLog.work_date == work_date,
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
                'date': work_date,
                'total_operations': len(operations),
                'total_employees': len(employees),
                'total_amount': total_amount,
                'operations': operations,
                'employees': employees
            }
            
        except Exception as e:
            logger.error(f"Ошибка в get_day_summary: {e}")
            return {
                'date': date_str,
                'total_operations': 0,
                'total_employees': 0,
                'total_amount': 0,
                'operations': [],
                'employees': []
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
            # Исправляем: безопасно получаем роль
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
                            "Обратитесь к Косте Ноксвилу для привязки."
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
            
            # Проверяем, принимает ли функция user_data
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
            "Для доступа к функциям сотрудника обратитесь к Косте Ноксвилу.\n\n"
            f"Ваш Telegram ID для привязки: `{telegram_id}`\n\n"
            "Администратор должен использовать команду:\n"
            f"`/bind <id_сотрудника> {telegram_id}`",
            parse_mode="Markdown"
        )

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

# После функции list_all_employees ДОБАВЬТЕ:

@dp.message_handler(Command("delete_employee"))
@check_access_decorator(role_required="admin")
async def delete_employee_command(message: types.Message, state: FSMContext):
    """Удаление сотрудника"""
    args = message.text.split()[1:] if len(message.text.split()) > 1 else []
    
    if len(args) != 1:
        await message.answer(
            "🗑️ Удаление сотрудника:\n\n"
            "📝 Использование: /delete_employee <id_сотрудника>\n"
            "Пример: /delete_employee 1\n\n"
            "⚠️ Внимание: сотрудник будет деактивирован (помечен как неактивный), а не удален из базы.\n\n"
            "📋 Список сотрудников:"
        )
        
        with Session() as session:
            employees = session.query(Employee).filter(Employee.is_active == True).all()
            for emp in employees:
                await message.answer(
                    f"ID: {emp.id} | Имя: {emp.name} | Должность: {emp.position}"
                )
        return
    
    try:
        employee_id = int(args[0])
        
        with Session() as session:
            employee = session.query(Employee).filter(Employee.id == employee_id).first()
            
            if not employee:
                await message.answer("❌ Сотрудник не найден.")
                return
            
            # Проверяем, есть ли у сотрудника операции
            operations_count = session.query(OperationLog).filter(
                OperationLog.employee_id == employee_id
            ).count()
            
            payments_count = session.query(Payment).filter(
                Payment.employee_id == employee_id
            ).count()
            
            # Сохраняем данные в state для подтверждения
            await state.update_data(
                employee_id=employee_id,
                employee_name=employee.name,
                operations_count=operations_count,
                payments_count=payments_count
            )
            
            keyboard = types.ReplyKeyboardMarkup(resize_keyboard=True, row_width=2)
            keyboard.add(
                types.KeyboardButton("✅ Да, деактивировать"),
                types.KeyboardButton("❌ Нет, отменить")
            )
            
            warning_text = f"⚠️ Внимание! Вы собираетесь деактивировать сотрудника:\n\n"
            warning_text += f"👤 Имя: {employee.name}\n"
            warning_text += f"💼 Должность: {employee.position}\n"
            warning_text += f"📊 Операций у сотрудника: {operations_count}\n"
            warning_text += f"💰 Выплат сотруднику: {payments_count}\n\n"
            
            if operations_count > 0 or payments_count > 0:
                warning_text += "❗ У сотрудника есть записи в истории.\n"
                warning_text += "Сотрудник будет помечен как неактивный, но записи останутся.\n\n"
            
            warning_text += "Вы уверены, что хотите деактивировать этого сотрудника?"
            
            await message.answer(warning_text, reply_markup=keyboard)
            await DeleteEmployeeState.confirming.set()
            
    except ValueError:
        await message.answer("❌ Неверный формат. ID сотрудника должно быть числом.")
    except Exception as e:
        await message.answer(f"❌ Ошибка: {str(e)}")

@dp.message_handler(text="📁 Управление категориями", state=EditOperationTypeState.selecting_action)
@check_access_decorator(role_required="super_admin")
async def manage_categories_start(message: types.Message, state: FSMContext, user_data: dict):
    """Начало управления категориями"""
    await message.answer(
        "📁 Управление категориями операций:\n"
        "Выберите действие:",
        reply_markup=get_categories_keyboard_management()
    )
    await CategoryManagement.selecting_action.set()

@dp.message_handler(text="📁 Список категорий", state=CategoryManagement.selecting_action)
async def list_categories(message: types.Message):
    """Показать список категорий"""
    from categories import get_categories_with_operations
    
    categories = get_categories_with_operations()
    
    if not categories:
        await message.answer("❌ Категорий пока нет.")
        return
    
    text = "📁 Список категорий операций:\n\n"
    
    for category_data in categories:
        category = category_data[0]
        operation_count = category_data[1]
        
        text += f"📁 {category.name}\n"
        text += f"   📝 Описание: {category.description or 'нет'}\n"
        text += f"   ⚙️ Операций: {operation_count}\n"
        text += f"   📅 Создана: {category.created_at.strftime('%d.%m.%Y')}\n\n"
    
    await message.answer(text)

@dp.message_handler(text="➕ Добавить категорию", state=CategoryManagement.selecting_action)
async def add_category_start(message: types.Message):
    """Начало добавления категории"""
    await message.answer("Введите название новой категории:", reply_markup=get_cancel_keyboard())
    await CategoryManagement.entering_category_name.set()

@dp.message_handler(state=CategoryManagement.entering_category_name)
async def add_category_name(message: types.Message, state: FSMContext):
    """Ввод названия категории"""
    if message.text == "❌ Отмена":
        await message.answer("❌ Действие отменено.", reply_markup=get_categories_keyboard_management())
        await CategoryManagement.selecting_action.set()
        return
    
    await state.update_data(category_name=message.text)
    await message.answer("Введите описание категории (можно оставить пустым):", reply_markup=get_cancel_keyboard())
    await CategoryManagement.entering_category_description.set()

@dp.message_handler(state=CategoryManagement.entering_category_description)
async def add_category_description(message: types.Message, state: FSMContext):
    """Ввод описания категории"""
    if message.text == "❌ Отмена":
        await message.answer("❌ Действие отменено.", reply_markup=get_categories_keyboard_management())
        await CategoryManagement.selecting_action.set()
        return
    
    data = await state.get_data()
    description = message.text.strip() if message.text.strip() else None
    
    from categories import create_category
    
    try:
        category = create_category(data['category_name'], description)
        
        await message.answer(
            f"✅ Категория '{category.name}' успешно создана!",
            reply_markup=get_categories_keyboard_management()
        )
        await CategoryManagement.selecting_action.set()
        
    except Exception as e:
        await message.answer(f"❌ Ошибка создания категории: {str(e)}", reply_markup=get_categories_keyboard_management())
        await CategoryManagement.selecting_action.set()

@dp.message_handler(state=DeleteEmployeeState.confirming)
async def confirm_delete_employee(message: types.Message, state: FSMContext):
    """Подтверждение удаления сотрудника"""
    if message.text == "❌ Нет, отменить":
        await message.answer("❌ Действие отменено.", reply_markup=get_keyboard_by_role("admin"))
        await state.finish()
        return
    
    if message.text == "✅ Да, деактивировать":
        data = await state.get_data()
        
        # Проверяем, что данные есть в state
        if 'employee_id' not in data:
            await message.answer(
                "❌ Ошибка: данные сессии утеряны. Пожалуйста, начните удаление заново командой /delete_employee.",
                reply_markup=get_keyboard_by_role("admin")
            )
            await state.finish()
            return
        
        try:
            employee_id = data['employee_id']
            
            with Session() as session:
                employee = session.query(Employee).filter(Employee.id == employee_id).first()
                
                if not employee:
                    await message.answer("❌ Сотрудник не найден.")
                    await state.finish()
                    return
                
                # Деактивируем сотрудника (мягкое удаление)
                employee.is_active = False
                
                # Также отвязываем Telegram ID
                if employee.telegram_id:
                    user = session.query(User).filter(User.telegram_id == employee.telegram_id).first()
                    if user:
                        user.role = UserRole.EMPLOYEE  # Оставляем роль сотрудника, но без привязки
                        user.employee_id = None
                
                session.commit()
                
                await message.answer(
                    f"✅ Сотрудник успешно деактивирован!\n\n"
                    f"👤 Имя: {employee.name}\n"
                    f"💼 Должность: {employee.position}\n"
                    f"📊 Операций в истории: {data.get('operations_count', 0)}\n"
                    f"💰 Выплат в истории: {data.get('payments_count', 0)}\n\n"
                    f"Сотрудник больше не будет отображаться в списках и не сможет вносить работу.",
                    reply_markup=get_keyboard_by_role("admin")
                )
                
        except Exception as e:
            await message.answer(f"❌ Ошибка при деактивации: {str(e)}", reply_markup=get_keyboard_by_role("admin"))
        
        await state.finish()
    else:
        await message.answer("❌ Пожалуйста, выберите действие:", reply_markup=types.ReplyKeyboardMarkup(
            resize_keyboard=True, row_width=2
        ).add("✅ Да, деактивировать").add("❌ Нет, отменить"))

@dp.message_handler(Command("delete_operation"))
@check_access_decorator(role_required="super_admin")
async def delete_operation_command(message: types.Message, state: FSMContext):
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
            
            # Сохраняем данные в state для подтверждения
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
                types.KeyboardButton("✅ Да, удалить"),
                types.KeyboardButton("❌ Нет, отменить")
            )
            
            warning_text = f"⚠️ ВНИМАНИЕ! Удаление операции\n\n"
            warning_text += f"📋 Данные операции:\n"
            warning_text += f"ID: {operation_id}\n"
            warning_text += f"👤 Сотрудник: {operation.employee.name}\n"
            
            if operation.is_hourly:
                warning_text += f"⏰ Тип: Почасовая работа\n"
                warning_text += f"⏱️ Часов: {operation.hourly_hours}\n"
                warning_text += f"💰 Сумма: {operation.hourly_hours * operation.employee.hourly_rate:.2f} руб.\n"
            else:
                warning_text += f"⚙️ Операция: {operation.operation.name}\n"
                warning_text += f"📦 Количество: {operation.quantity}\n"
                warning_text += f"💰 Сумма: {operation.quantity * operation.operation.cost:.2f} руб.\n"
            
            warning_text += f"📅 Дата: {operation.work_date.strftime('%d.%m.%Y')}\n\n"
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
    
    if message.text == "✅ Да, удалить":
        data = await state.get_data()
        
        try:
            operation_id = data['operation_id']
            
            with Session() as session:
                operation = session.query(OperationLog).filter(OperationLog.id == operation_id).first()
                
                if not operation:
                    await message.answer("❌ Операция не найдена.")
                    await state.finish()
                    return
                
                # Сохраняем информацию для отчета
                if operation.is_hourly:
                    operation_info = {
                        'employee': operation.employee.name,
                        'type': "почасовая",
                        'name': "Почасовая работа",
                        'quantity': operation.hourly_hours,
                        'date': operation.work_date,
                        'amount': operation.hourly_hours * operation.employee.hourly_rate
                    }
                else:
                    operation_info = {
                        'employee': operation.employee.name,
                        'type': "стандартная",
                        'name': operation.operation.name,
                        'quantity': operation.quantity,
                        'date': operation.work_date,
                        'amount': operation.quantity * operation.operation.cost
                    }
                
                # Удаляем операцию
                session.delete(operation)
                session.commit()
                
                await message.answer(
                    f"✅ Операция удалена!\n\n"
                    f"📋 Удаленные данные:\n"
                    f"ID: {operation_id}\n"
                    f"👤 Сотрудник: {operation_info['employee']}\n"
                    f"📅 Дата: {operation_info['date'].strftime('%d.%m.%Y')}\n"
                    f"📦 Тип: {operation_info['type']}\n"
                    f"⚙️ Операция: {operation_info['name']}\n"
                    f"🔢 Количество: {operation_info['quantity']}\n"
                    f"💰 Сумма: {operation_info['amount']:.2f} руб.",
                    reply_markup=get_keyboard_by_role("super_admin")
                )
                
        except Exception as e:
            await message.answer(f"❌ Ошибка при удалении: {str(e)}", reply_markup=get_keyboard_by_role("super_admin"))
        
        await state.finish()
    else:
        await message.answer("❌ Пожалуйста, выберите действие:", reply_markup=types.ReplyKeyboardMarkup(
            resize_keyboard=True, row_width=2
        ).add("✅ Да, удалить").add("❌ Нет, отменить"))

# Обработчик для кнопки "🗑️ Удалить сотрудника" в меню
@dp.message_handler(text="🗑️ Удалить сотрудника", state=EditEmployeesState.choosing_employee_action)
async def delete_employee_from_menu(message: types.Message, state: FSMContext):
    """Удаление сотрудника из меню"""
    await message.answer(
        "Введите ID сотрудника для удаления:",
        reply_markup=get_cancel_keyboard()
    )
    await DeleteEmployeeState.confirming.set()

# Обработчик для кнопки "🗑️ Удалить операцию" в меню
@dp.message_handler(text="🗑️ Удалить операцию", state=EditOperationsState.choosing_operation_action)
async def delete_operation_from_menu(message: types.Message, state: FSMContext):
    """Удаление операции из меню"""
    await message.answer(
        "Введите ID операции для удаления:",
        reply_markup=get_cancel_keyboard()
    )
    await DeleteOperationState.confirming.set()

# ==================== КАЛЕНДАРЬ ====================
# Обработчики календаря БЕЗ состояния
@dp.callback_query_handler(lambda c: c.data.startswith('calendar_'))
async def process_calendar(callback_query: types.CallbackQuery, state: FSMContext):
    """Обработка действий с календарем"""
    data = callback_query.data
    
    if data == 'calendar_close':
        await callback_query.message.delete()
        await state.finish()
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
        user_obj = await get_or_create_user(telegram_id=telegram_id)
        
        if user_obj.get('role') == UserRole.EMPLOYEE or user_obj.get('role') == 'employee':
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

@dp.callback_query_handler(lambda c: c.data.startswith('day_'))
async def process_day_details(callback_query: types.CallbackQuery):
    """Обработка деталей дня"""
    data = callback_query.data
    
    if data.startswith('day_employees_'):
        _, _, date_str = data.split('_')
        await show_day_employees(callback_query, date_str)
    
    elif data.startswith('day_operations_'):
        _, _, date_str = data.split('_')
        await show_day_operations(callback_query, date_str)
    
    elif data.startswith('day_summary_'):
        _, _, date_str = data.split('_')
        await show_day_summary(callback_query, date_str)
    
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
    keyboard = types.ReplyKeyboardMarkup(resize_keyboard=True, row_width=2)
    keyboard.add(
        types.KeyboardButton("✏️ Изменить стоимость"),
        types.KeyboardButton("➕ Добавить тип операции"),
        types.KeyboardButton("📁 Управление категориями"),
        types.KeyboardButton("🗑️ Удалить тип операции"),
        types.KeyboardButton("🔙 Назад")
    )
    
    await message.answer(
        "💰 Редактирование типов операций:\n"
        "Выберите действие:",
        reply_markup=keyboard
    )
    await EditOperationTypeState.selecting_action.set()

@dp.message_handler(text="🔙 Назад", state=[EditOperationsState.selecting_action, 
                                           EditEmployeesState.selecting_action,
                                           EditOperationTypeState.selecting_action])
async def back_from_edit_menu(message: types.Message, state: FSMContext):
    """Возврат из меню редактирования"""
    telegram_id = str(message.from_user.id)
    user = await get_or_create_user(telegram_id=telegram_id)
    role = user.role.value if hasattr(user.role, 'value') else user.role
    
    await state.finish()
    await message.answer(
        "🔙 Возврат в главное меню:",
        reply_markup=get_keyboard_by_role(role)
    )

# ==================== РЕДАКТИРОВАНИЕ ОПЕРАЦИЙ ====================

@dp.message_handler(text="✏️ Изменить операцию", state=EditOperationsState.choosing_operation_action)
async def edit_operation_select(message: types.Message, state: FSMContext):
    """Выбор операции для редактирования"""
    await message.answer(
        "Введите ID операции для редактирования:\n"
        "ID можно узнать через '🔍 Найти операцию' или командой /operations",
        reply_markup=get_cancel_keyboard()
    )
    await EditOperationsState.selecting_operation_to_edit.set()

@dp.message_handler(text="🗑️ Удалить операцию", state=EditOperationsState.choosing_operation_action)
async def delete_operation_select(message: types.Message, state: FSMContext):
    """Выбор операции для удаления"""
    await message.answer(
        "Введите ID операции для удаления:\n"
        "ID можно узнать через '🔍 Найти операцию' или командой /operations",
        reply_markup=get_cancel_keyboard()
    )
    await EditOperationsState.selecting_operation_to_delete.set()

@dp.message_handler(text="🔍 Найти операцию", state=EditOperationsState.choosing_operation_action)
async def find_operation_from_menu(message: types.Message, state: FSMContext):
    """Поиск операции из меню редактирования"""
    await find_operation_start(message, state)

@dp.message_handler(text="🔙 Назад", state=EditOperationsState.choosing_operation_action)
async def back_from_operations_edit(message: types.Message, state: FSMContext):
    """Возврат из меню редактирования операций"""
    # Не передаем user_data - декоратор сам его добавит
    await edit_records_menu(message, state)

@dp.message_handler(state=EditOperationsState.selecting_operation_to_edit)
async def process_operation_to_edit(message: types.Message, state: FSMContext):
    """Обработка выбора операции для редактирования"""
    if message.text == "❌ Отмена":
        await message.answer("❌ Действие отменено.", reply_markup=get_operations_edit_keyboard())
        await EditOperationsState.choosing_operation_action.set()
        return
    
    try:
        operation_id = int(message.text)
        
        with Session() as session:
            operation = session.query(OperationLog).filter(OperationLog.id == operation_id).first()
            
            if not operation:
                await message.answer("❌ Операция не найдена.")
                return
            
            # Сохраняем данные операции
            await state.update_data(
                operation_id=operation_id,
                is_hourly=operation.is_hourly
            )
            
            # Формируем информацию об операции
            if operation.is_hourly:
                text = f"⏰ Почасовая работа\n"
                text += f"ID: {operation.id}\n"
                text += f"Сотрудник: {operation.employee.name}\n"
                text += f"Часы: {operation.hourly_hours}\n"
                text += f"Дата: {operation.work_date.strftime('%d.%m.%Y')}\n"
                amount = operation.hourly_hours * operation.employee.hourly_rate
                text += f"Сумма: {amount:.2f} руб.\n\n"
            else:
                text = f"⚙️ {operation.operation.name}\n"
                text += f"ID: {operation.id}\n"
                text += f"Сотрудник: {operation.employee.name}\n"
                text += f"Количество: {operation.quantity}\n"
                text += f"Дата: {operation.work_date.strftime('%d.%m.%Y')}\n"
                amount = operation.quantity * operation.operation.cost
                text += f"Сумма: {amount:.2f} руб.\n\n"
            
            text += "Что вы хотите изменить?"
            
            keyboard = types.ReplyKeyboardMarkup(resize_keyboard=True, row_width=2)
            if operation.is_hourly:
                keyboard.add(types.KeyboardButton("⏱️ Изменить часы"))
            else:
                keyboard.add(types.KeyboardButton("📦 Изменить количество"))
            keyboard.add(types.KeyboardButton("📅 Изменить дату"))
            keyboard.add(types.KeyboardButton("❌ Отмена"))
            
            await message.answer(text, reply_markup=keyboard)
            await EditOperationsState.editing_quantity.set()
            
    except ValueError:
        await message.answer("❌ Неверный формат ID. Введите число:", reply_markup=get_cancel_keyboard())
    except Exception as e:
        await message.answer(f"❌ Ошибка: {str(e)}", reply_markup=get_cancel_keyboard())


@dp.message_handler(text=["📦 Изменить количество", "⏱️ Изменить часы"], state=EditOperationsState.editing_quantity)
async def edit_operation_quantity_start(message: types.Message, state: FSMContext):
    """Начало изменения количества/часов"""
    data = await state.get_data()
    
    with Session() as session:
        operation = session.query(OperationLog).filter(OperationLog.id == data['operation_id']).first()
        
        if not operation:
            await message.answer("❌ Операция не найдена.")
            await state.finish()
            return
    
    if operation.is_hourly:
        await message.answer(f"Текущее количество часов: {operation.hourly_hours}\nВведите новое количество часов:", reply_markup=get_cancel_keyboard())
    else:
        await message.answer(f"Текущее количество: {operation.quantity}\nВведите новое количество:", reply_markup=get_cancel_keyboard())
    
    await state.update_data(editing_field="quantity")
    await EditOperationsState.editing_quantity.set()

@dp.message_handler(state=EditOperationsState.editing_quantity)
async def edit_operation_quantity_process(message: types.Message, state: FSMContext):
    """Обработка изменения количества/часов"""
    if message.text == "❌ Отмена":
        await message.answer("❌ Действие отменено.", reply_markup=get_keyboard_by_role("super_admin"))
        await state.finish()
        return
    
    try:
        new_value = float(message.text.replace(",", "."))
        
        if new_value <= 0:
            await message.answer("❌ Значение должно быть больше 0. Введите снова:")
            return
        
        data = await state.get_data()
        
        with Session() as session:
            operation = session.query(OperationLog).filter(OperationLog.id == data['operation_id']).first()
            
            if not operation:
                await message.answer("❌ Операция не найдена.")
                await state.finish()
                return
            
            if operation.is_hourly:
                old_value = operation.hourly_hours
                operation.hourly_hours = new_value
            else:
                old_value = operation.quantity
                operation.quantity = new_value
            
            session.commit()
            
            await message.answer(
                f"✅ Операция успешно обновлена!\n\n"
                f"ID операции: {data['operation_id']}\n"
                f"Старое значение: {old_value}\n"
                f"Новое значение: {new_value}",
                reply_markup=get_keyboard_by_role("super_admin")
            )
            
        await state.finish()
        
    except ValueError:
        await message.answer("❌ Пожалуйста, введите число:", reply_markup=get_cancel_keyboard())

@dp.message_handler(text="🔍 Найти операцию", state="*")
@check_access_decorator(role_required="super_admin")
async def find_operation_start(message: types.Message, state: FSMContext):
    """Начало поиска операции"""
    await message.answer(
        "🔍 Поиск операции:\n"
        "Введите ID сотрудника, дату (ДД.ММ.ГГГГ) или часть названия операции:",
        reply_markup=get_cancel_keyboard()
    )
    await EditOperationsState.finding_operation.set()

@dp.message_handler(state=EditOperationsState.finding_operation)
async def find_operation_process(message: types.Message, state: FSMContext):
    """Обработка поиска операции"""
    if message.text == "❌ Отмена":
        await message.answer("❌ Действие отменено.", reply_markup=get_keyboard_by_role("super_admin"))
        await state.finish()
        return
    
    search_term = message.text.strip()
    
    with Session() as session:
        try:
            # Пробуем найти по ID сотрудника
            employee_id = int(search_term)
            operations = session.query(OperationLog).filter(
                OperationLog.employee_id == employee_id
            ).order_by(OperationLog.work_date.desc()).limit(20).all()
        except ValueError:
            # Пробуем найти по дате
            try:
                search_date = datetime.strptime(search_term, '%d.%m.%Y').date()
                operations = session.query(OperationLog).filter(
                    OperationLog.work_date == search_date
                ).order_by(OperationLog.employee_id).limit(20).all()
            except ValueError:
                # Ищем по названию операции
                operations = session.query(OperationLog).join(Operation).filter(
                    Operation.name.ilike(f'%{search_term}%')
                ).order_by(OperationLog.work_date.desc()).limit(20).all()
    
    if not operations:
        await message.answer("❌ Операции не найдены.")
        return
    
    text = "🔍 Найденные операции:\n\n"
    for i, op in enumerate(operations, 1):
        employee_name = op.employee.name
        operation_name = "Почасовая работа" if op.is_hourly else op.operation.name
        amount = op.hourly_hours * op.employee.hourly_rate if op.is_hourly else op.quantity * op.operation.cost
        
        text += f"{i}. ID: {op.id}\n"
        text += f"   👤 {employee_name}\n"
        text += f"   ⚙️ {operation_name}\n"
        text += f"   📅 {op.work_date.strftime('%d.%m.%Y')}\n"
        text += f"   💰 {amount:.2f} руб.\n\n"
    
    await message.answer(text)
    
    # Сохраняем найденные операции для дальнейшего редактирования
    await state.update_data(found_operations=[op.id for op in operations])
    
    keyboard = types.ReplyKeyboardMarkup(resize_keyboard=True, row_width=2)
    keyboard.add(
        types.KeyboardButton("✏️ Изменить операцию"),
        types.KeyboardButton("🗑️ Удалить операцию"),
        types.KeyboardButton("🔙 Назад")
    )
    
    await message.answer("Выберите действие:", reply_markup=keyboard)
@dp.message_handler(text="📅 Изменить дату", state=EditOperationsState.editing_quantity)
async def edit_operation_date_start(message: types.Message, state: FSMContext):
    """Начало изменения даты"""
    data = await state.get_data()
    
    with Session() as session:
        operation = session.query(OperationLog).filter(OperationLog.id == data['operation_id']).first()
        
        if not operation:
            await message.answer("❌ Операция не найдена.")
            await state.finish()
            return
    
    await message.answer(
        f"Текущая дата: {operation.work_date.strftime('%d.%m.%Y')}\n"
        f"Введите новую дату (ДД.ММ.ГГГГ):",
        reply_markup=get_cancel_keyboard()
    )
    await state.update_data(editing_field="date")
    await EditOperationsState.editing_quantity.set()

@dp.message_handler(lambda message: message.text not in ["📦 Изменить количество", "⏱️ Изменить часы", "📅 Изменить дату", "❌ Отмена"], state=EditOperationsState.editing_quantity)
async def edit_operation_date_process(message: types.Message, state: FSMContext):
    """Обработка изменения даты"""
    if message.text == "❌ Отмена":
        await message.answer("❌ Действие отменено.", reply_markup=get_keyboard_by_role("super_admin"))
        await state.finish()
        return
    
    try:
        new_date = datetime.strptime(message.text, '%d.%m.%Y').date()
        
        data = await state.get_data()
        
        with Session() as session:
            operation = session.query(OperationLog).filter(OperationLog.id == data['operation_id']).first()
            
            if not operation:
                await message.answer("❌ Операция не найдена.")
                await state.finish()
                return
            
            old_date = operation.work_date
            operation.work_date = new_date
            session.commit()
            
            await message.answer(
                f"✅ Дата операции успешно обновлена!\n\n"
                f"ID операции: {data['operation_id']}\n"
                f"Старая дата: {old_date.strftime('%d.%m.%Y')}\n"
                f"Новая дата: {new_date.strftime('%d.%m.%Y')}",
                reply_markup=get_keyboard_by_role("super_admin")
            )
            
        await state.finish()
        
    except ValueError:
        await message.answer("❌ Неверный формат даты. Введите дату в формате ДД.ММ.ГГГГ:")

# ==================== ВНЕСЕНИЕ РАБОТЫ (РАЗНЫЕ ВЕРСИИ) ====================

# Для администраторов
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
    
    # Показываем сразу операции без категорий (для обратной совместимости)
    with Session() as session:
        operations = session.query(Operation).filter(Operation.is_active == True).all()
    
    if not operations:
        await message.answer("❌ Нет доступных операций.")
        await state.finish()
        return
    
    keyboard = types.ReplyKeyboardMarkup(resize_keyboard=True, row_width=2)
    
    if employee.hourly_rate and employee.hourly_rate > 0:
        keyboard.add(types.KeyboardButton("⏰ Почасовая работа"))
    
    for operation in operations:
        keyboard.add(types.KeyboardButton(f"⚙️ {operation.name}"))
    
    keyboard.add(types.KeyboardButton("❌ Отмена"))
    
    await message.answer(f"Сотрудник: {employee.name}\nВыберите операцию:", reply_markup=keyboard)
    await WorkEntry.selecting_operation.set()  # Пропускаем выбор категории для совместимости

@dp.message_handler(state=WorkEntry.selecting_operation)
async def select_work_operation_admin(message: types.Message, state: FSMContext):
    """Обработка выбора операции (админ)"""
    if message.text == "❌ Отмена":
        await message.answer("❌ Действие отменено.", reply_markup=get_keyboard_by_role("admin"))
        await state.finish()
        return
    
    operation_text = message.text
    is_hourly = "⏰ Почасовая работа" in operation_text
    
    if is_hourly:
        await state.update_data(is_hourly=True, operation_id=None, operation_name="Почасовая работа")
        await message.answer("Введите количество часов:", reply_markup=get_cancel_keyboard())
        await WorkEntry.entering_quantity.set()
        return
    
    # Убираем эмодзи из названия операции
    operation_name = operation_text.replace("⚙️ ", "")
    
    with Session() as session:
        operation = session.query(Operation).filter(
            Operation.name == operation_name,
            Operation.is_active == True
        ).first()
    
    if not operation:
        await message.answer("❌ Операция не найдена!")
        await state.finish()
        return
    
    await state.update_data(
        is_hourly=False,
        operation_id=operation.id,
        operation_name=operation.name,
        operation_cost=operation.cost
    )
    await message.answer(f"Операция: {operation.name}\nВведите количество:", reply_markup=get_cancel_keyboard())
    await WorkEntry.entering_quantity.set()

@dp.message_handler(state=WorkEntry.entering_quantity)
async def enter_quantity_admin(message: types.Message, state: FSMContext):
    """Обработка ввода количества (админ)"""
    if message.text == "❌ Отмена":
        await message.answer("❌ Действие отменено.", reply_markup=get_keyboard_by_role("admin"))
        await state.finish()
        return
    
    try:
        quantity = float(message.text.replace(",", "."))
        
        if quantity <= 0:
            await message.answer("❌ Количество должно быть больше 0. Введите снова:")
            return
        
        data = await state.get_data()
        
        # Рассчитываем сумму
        if data['is_hourly']:
            with Session() as session:
                employee = session.query(Employee).filter(Employee.id == data['employee_id']).first()
                amount = quantity * (employee.hourly_rate or 0)
            
            operation_info = f"⏰ Почасовая работа: {quantity} ч."
        else:
            amount = quantity * data['operation_cost']
            operation_info = f"⚙️ {data['operation_name']}: {quantity}"
        
        # Запрашиваем дату выполнения работы
        await state.update_data(quantity=quantity, amount=amount)
        
        keyboard = types.ReplyKeyboardMarkup(resize_keyboard=True, row_width=2)
        keyboard.add(
            types.KeyboardButton("📅 Сегодня"),
            types.KeyboardButton("📅 Вчера"),
            types.KeyboardButton("📅 Другая дата"),
            types.KeyboardButton("❌ Отмена")
        )
        
        await message.answer(
            f"📋 Операция:\n\n"
            f"👤 Сотрудник: {data['employee_name']}\n"
            f"{operation_info}\n"
            f"💰 Сумма: {amount:.2f} руб.\n\n"
            f"Выберите дату выполнения работы:",
            reply_markup=keyboard
        )
        await WorkEntry.entering_date.set()
        
    except ValueError:
        await message.answer("❌ Пожалуйста, введите число:")

@dp.message_handler(state=WorkEntry.entering_date)
async def enter_date_admin(message: types.Message, state: FSMContext):
    """Ввод даты выполнения работы"""
    if message.text == "❌ Отмена":
        await message.answer("❌ Действие отменено.", reply_markup=get_keyboard_by_role("admin"))
        await state.finish()
        return
    
    data = await state.get_data()
    
    if message.text == "📅 Сегодня":
        work_date = date.today()
    elif message.text == "📅 Вчера":
        work_date = date.today() - timedelta(days=1)
    elif message.text == "📅 Другая дата":
        await message.answer("Введите дату в формате ДД.ММ.ГГГГ (например, 15.01.2024):", reply_markup=get_cancel_keyboard())
        return
    else:
        # Пробуем распарсить дату
        try:
            work_date = datetime.strptime(message.text, '%d.%m.%Y').date()
        except ValueError:
            await message.answer("❌ Неверный формат даты. Введите дату в формате ДД.ММ.ГГГГ:")
            return
    
    # Сохраняем дату
    await state.update_data(work_date=work_date)
    
    # Формируем итоговое сообщение для подтверждения
    operation_info = f"⏰ Почасовая работа: {data['quantity']} ч." if data['is_hourly'] else f"⚙️ {data['operation_name']}: {data['quantity']}"
    
    summary = (
        f"📋 Подтвердите данные:\n\n"
        f"👤 Сотрудник: {data['employee_name']}\n"
        f"{operation_info}\n"
        f"💰 Сумма: {data['amount']:.2f} руб.\n"
        f"📅 Дата выполнения: {work_date.strftime('%d.%m.%Y')}\n\n"
        f"Дата внесения: {datetime.now().strftime('%d.%m.%Y %H:%M')}"
    )
    
    keyboard = types.ReplyKeyboardMarkup(resize_keyboard=True, row_width=2)
    keyboard.add(
        types.KeyboardButton("✅ Подтвердить"),
        types.KeyboardButton("✏️ Изменить"),
        types.KeyboardButton("❌ Отмена")
    )
    
    await message.answer(summary, reply_markup=keyboard)
    await WorkEntry.confirming.set()

@dp.message_handler(state=WorkEntry.confirming)
async def confirm_work_admin(message: types.Message, state: FSMContext):
    """Подтверждение внесения работы (админ)"""
    if message.text == "❌ Отмена":
        await message.answer("❌ Действие отменено.", reply_markup=get_keyboard_by_role("admin"))
        await state.finish()
        return
    
    if message.text == "✏️ Изменить":
        # Возвращаем к выбору операции
        with Session() as session:
            operations = session.query(Operation).filter(Operation.is_active == True).all()
        
        keyboard = types.ReplyKeyboardMarkup(resize_keyboard=True, row_width=2)
        
        data = await state.get_data()
        if data.get('employee_hourly_rate', 0) > 0:
            keyboard.add(types.KeyboardButton("⏰ Почасовая работа"))
        
        for operation in operations:
            keyboard.add(types.KeyboardButton(f"⚙️ {operation.name}"))
        
        keyboard.add(types.KeyboardButton("❌ Отмена"))
        
        await message.answer("Выберите операцию:", reply_markup=keyboard)
        await WorkEntry.selecting_operation.set()
        return
    
    if message.text == "✅ Подтвердить":
        data = await state.get_data()
        
        try:
            with Session() as session:
                # Создаем запись об операции
                log = OperationLog(
                    employee_id=data['employee_id'],
                    operation_id=data.get('operation_id'),
                    quantity=data.get('quantity', 0),
                    work_date=data['work_date'],
                    date=datetime.now(),
                    confirmed=1,
                    is_hourly=data.get('is_hourly', False),
                    hourly_hours=data.get('quantity') if data.get('is_hourly') else None,
                    status=OperationStatus.APPROVED,
                    created_by=data['employee_id']
                )
                session.add(log)
                session.commit()
            
            await message.answer(
                f"✅ Данные успешно сохранены!\n\n"
                f"Сотрудник: {data['employee_name']}\n"
                f"Дата: {data['work_date'].strftime('%d.%m.%Y')}\n"
                f"Сумма: {data['amount']:.2f} руб.",
                reply_markup=get_keyboard_by_role("admin")
            )
            
        except Exception as e:
            await message.answer(f"❌ Ошибка сохранения: {str(e)}", reply_markup=get_keyboard_by_role("admin"))
        
        await state.finish()
    
    else:
        await message.answer("❌ Пожалуйста, выберите действие:", reply_markup=types.ReplyKeyboardMarkup(
            resize_keyboard=True, row_width=2
        ).add("✅ Подтвердить").add("✏️ Изменить").add("❌ Отмена"))


@dp.message_handler(text="⚙️ Добавить операцию")
@check_access_decorator(role_required="admin")
async def add_operation_start(message: types.Message, state: FSMContext):
    """Начало добавления операции"""
    with Session() as session:
        categories = session.query(OperationCategory).filter(OperationCategory.is_active == True).all()
    
    if categories:
        keyboard = types.ReplyKeyboardMarkup(resize_keyboard=True, row_width=2)
        
        for category in categories:
            keyboard.add(types.KeyboardButton(f"📁 {category.name}"))
        
        keyboard.add(types.KeyboardButton("📁 Без категории"))
        keyboard.add(types.KeyboardButton("❌ Отмена"))
        
        await message.answer("Выберите категорию для операции:", reply_markup=keyboard)
        await AddOperation.selecting_category.set()
    else:
        await message.answer("Введите название операции:", reply_markup=get_cancel_keyboard())
        await AddOperation.entering_name.set()

@dp.message_handler(state=AddOperation.selecting_category)
async def add_operation_category(message: types.Message, state: FSMContext):
    """Выбор категории для операции"""
    if message.text == "❌ Отмена":
        await message.answer("❌ Действие отменено.", reply_markup=get_keyboard_by_role("admin"))
        await state.finish()
        return
    
    category_name = message.text.replace("📁 ", "")
    
    if category_name == "Без категории":
        category_id = None
    else:
        with Session() as session:
            category = session.query(OperationCategory).filter(
                OperationCategory.name == category_name,
                OperationCategory.is_active == True
            ).first()
            
            if not category:
                await message.answer("❌ Категория не найдена!")
                await state.finish()
                return
            
            category_id = category.id
    
    await state.update_data(category_id=category_id, category_name=category_name)
    await message.answer("Введите название операции:", reply_markup=get_cancel_keyboard())
    await AddOperation.entering_name.set()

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
                    description=data.get('description'),
                    category_id=data.get('category_id'),
                    is_active=True
                )
                session.add(operation)
                session.commit()
            
            category_text = f" в категории '{data.get('category_name', 'без категории')}'" if data.get('category_name') else ""
            
            await message.answer(
                f"✅ Операция '{data['name']}'{category_text} добавлена с стоимостью {data['cost']} руб.!",
                reply_markup=get_keyboard_by_role("admin")
            )
            
        except Exception as e:
            await message.answer(f"❌ Ошибка сохранения: {str(e)}", reply_markup=get_keyboard_by_role("admin"))
        
        await state.finish()
    
    else:
        await message.answer("❌ Пожалуйста, выберите действие:", reply_markup=types.ReplyKeyboardMarkup(
            resize_keyboard=True, row_width=2
        ).add("✅ Подтвердить").add("✏️ Изменить").add("❌ Отмена"))

# Для сотрудников
@dp.message_handler(text="📝 Внести свою работу")
@check_access_decorator(role_required="employee")
async def enter_work_employee(message: types.Message, state: FSMContext, user_data: dict):
    """Внесение работы сотрудником за себя"""
    employee = get_user_employee(str(message.from_user.id))
    
    if not employee:
        await message.answer("❌ Ваш аккаунт не привязан к сотруднику. Обратитесь к Косте Ноксвилу.")
        return
    
    with Session() as session:
        operations = session.query(Operation).filter(Operation.is_active == True).all()
    
    if not operations:
        await message.answer("❌ Нет доступных операций.")
        return
    
    # Сохраняем информацию о сотруднике
    await state.update_data(employee_id=employee.id, employee_name=employee.name)
    
    await message.answer(
        f"👤 Вы вносите работу за себя: {employee.name}\n"
        f"Выберите операцию:",
        reply_markup=get_employee_operations_keyboard(operations)
    )
    await EmployeeWorkEntry.selecting_operation.set()

@dp.message_handler(text="📝 Добавить еще операцию")
@check_access_decorator(role_required="employee")
async def add_more_operations(message: types.Message, state: FSMContext):
    """Добавление еще одной операции за день"""
    employee = get_user_employee(str(message.from_user.id))
    
    if not employee:
        await message.answer("❌ Ваш аккаунт не привязан к сотруднику.")
        return
    
    with Session() as session:
        operations = session.query(Operation).filter(Operation.is_active == True).all()
    
    if not operations:
        await message.answer("❌ Нет доступных операций.")
        return
    
    # Сохраняем информацию о сотруднике
    await state.update_data(employee_id=employee.id, employee_name=employee.name)
    
    await message.answer(
        f"👤 Вы добавляете операцию за себя: {employee.name}\n"
        f"Выберите операцию:",
        reply_markup=get_employee_operations_keyboard(operations)
    )
    await EmployeeWorkEntry.selecting_operation.set()

@dp.message_handler(state=EmployeeWorkEntry.selecting_operation)
async def select_employee_operation(message: types.Message, state: FSMContext):
    """Выбор операции сотрудником"""
    if message.text in ["✅ Завершить день", "❌ Отмена"]:
        if message.text == "✅ Завершить день":
            data = await state.get_data()
            if 'operations_today' in data and data['operations_today']:
                # Сохраняем сводку за день
                await save_daily_summary(
                    data['employee_id'],
                    date.today(),
                    data['operations_today']
                )
                await message.answer("✅ День завершен! Все операции сохранены.", reply_markup=get_keyboard_by_role("employee"))
            else:
                await message.answer("❌ Вы не добавили ни одной операции.", reply_markup=get_keyboard_by_role("employee"))
        else:
            await message.answer("❌ Действие отменено.", reply_markup=get_keyboard_by_role("employee"))
        
        await state.finish()
        return
    
    operation_text = message.text
    is_hourly = "⏰ Почасовая работа" in operation_text
    
    if is_hourly:
        await state.update_data(is_hourly=True, operation_id=None, operation_name="Почасовая работа")
        await message.answer("Введите количество часов:", reply_markup=get_cancel_keyboard())
    else:
        # Убираем эмодзи из названия операции
        operation_name = operation_text.replace("⚙️ ", "")
        
        with Session() as session:
            operation = session.query(Operation).filter(
                Operation.name == operation_name,
                Operation.is_active == True
            ).first()
        
        if not operation:
            await message.answer("❌ Операция не найдена!")
            return
        
        await state.update_data(
            is_hourly=False,
            operation_id=operation.id,
            operation_name=operation.name,
            operation_cost=operation.cost
        )
        await message.answer(f"Операция: {operation.name}\nВведите количество:", reply_markup=get_cancel_keyboard())
    
    await EmployeeWorkEntry.entering_quantity.set()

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
    
    # Получаем категории операций
    with Session() as session:
        categories = session.query(OperationCategory).filter(OperationCategory.is_active == True).all()
    
    if not categories:
        await message.answer("❌ Нет доступных категорий операций.")
        await state.finish()
        return
    
    # Показываем категории
    keyboard = types.ReplyKeyboardMarkup(resize_keyboard=True, row_width=2)
    
    if employee.hourly_rate and employee.hourly_rate > 0:
        keyboard.add(types.KeyboardButton("⏰ Почасовая работа"))
    
    for category in categories:
        keyboard.add(types.KeyboardButton(f"📁 {category.name}"))
    
    keyboard.add(types.KeyboardButton("❌ Отмена"))
    
    await message.answer(f"Сотрудник: {employee.name}\nВыберите категорию операций:", reply_markup=keyboard)
    await WorkEntry.selecting_category.set()

@dp.message_handler(state=WorkEntry.selecting_category)
async def select_work_category_admin(message: types.Message, state: FSMContext):
    """Выбор категории операций"""
    if message.text == "❌ Отмена":
        await message.answer("❌ Действие отменено.", reply_markup=get_keyboard_by_role("admin"))
        await state.finish()
        return
    
    if message.text == "⏰ Почасовая работа":
        await state.update_data(is_hourly=True, operation_id=None, operation_name="Почасовая работа")
        await message.answer("Введите количество часов:", reply_markup=get_cancel_keyboard())
        await WorkEntry.entering_quantity.set()
        return
    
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
        
        # Получаем операции из этой категории
        operations = session.query(Operation).filter(
            Operation.category_id == category.id,
            Operation.is_active == True
        ).all()
    
    if not operations:
        await message.answer("❌ В этой категории нет операций.")
        return
    
    await state.update_data(category_id=category.id, category_name=category.name)
    
    # Показываем операции из выбранной категории
    keyboard = types.ReplyKeyboardMarkup(resize_keyboard=True, row_width=2)
    
    for operation in operations:
        keyboard.add(types.KeyboardButton(f"⚙️ {operation.name}"))
    
    keyboard.add(types.KeyboardButton("🔙 Назад к категориям"))
    keyboard.add(types.KeyboardButton("❌ Отмена"))
    
    await message.answer(f"Категория: {category.name}\nВыберите операцию:", reply_markup=keyboard)
    await WorkEntry.selecting_operation.set()

@dp.message_handler(state=EmployeeWorkEntry.entering_quantity)
async def enter_employee_quantity(message: types.Message, state: FSMContext):
    """Ввод количества сотрудником"""
    if message.text == "❌ Отмена":
        await message.answer("❌ Действие отменено.", reply_markup=get_keyboard_by_role("employee"))
        await state.finish()
        return
    
    try:
        quantity = float(message.text.replace(",", "."))
        
        if quantity <= 0:
            await message.answer("❌ Количество должно быть больше 0. Введите снова:")
            return
        
        data = await state.get_data()
        
        # Рассчитываем сумму
        if data['is_hourly']:
            with Session() as session:
                employee = session.query(Employee).filter(Employee.id == data['employee_id']).first()
                amount = quantity * (employee.hourly_rate or 0)
            
            operation_info = f"⏰ Почасовая работа: {quantity} ч."
        else:
            amount = quantity * data['operation_cost']
            operation_info = f"⚙️ {data['operation_name']}: {quantity}"
        
        summary = (
            f"📋 Подтвердите операцию:\n\n"
            f"👤 Сотрудник: {data['employee_name']}\n"
            f"{operation_info}\n"
            f"💰 Сумма: {amount:.2f} руб.\n\n"
            f"Дата: {date.today().strftime('%d.%m.%Y')}"
        )
        
        # Сохраняем данные операции
        await state.update_data(quantity=quantity, amount=amount)
        
        keyboard = types.ReplyKeyboardMarkup(resize_keyboard=True, row_width=2)
        keyboard.add(
            types.KeyboardButton("✅ Подтвердить"),
            types.KeyboardButton("✏️ Изменить"),
            types.KeyboardButton("❌ Отмена")
        )
        
        await message.answer(summary, reply_markup=keyboard)
        await EmployeeWorkEntry.confirming.set()
        
    except ValueError:
        await message.answer("❌ Пожалуйста, введите число:")

@dp.message_handler(state=EmployeeWorkEntry.confirming)
async def confirm_employee_operation(message: types.Message, state: FSMContext):
    """Подтверждение операции сотрудником"""
    if message.text == "❌ Отмена":
        await message.answer("❌ Действие отменено.", reply_markup=get_keyboard_by_role("employee"))
        await state.finish()
        return
    
    if message.text == "✏️ Изменить":
        await message.answer("Введите новое количество:", reply_markup=get_cancel_keyboard())
        await EmployeeWorkEntry.entering_quantity.set()
        return
    
    if message.text == "✅ Подтвердить":
        data = await state.get_data()
        
        try:
            with Session() as session:
                # Создаем запись об операции
                log = OperationLog(
                    employee_id=data['employee_id'],
                    operation_id=data.get('operation_id'),
                    quantity=data.get('quantity', 0),
                    work_date=date.today(),
                    date=date.today(),
                    confirmed=1,
                    is_hourly=data.get('is_hourly', False),
                    hourly_hours=data.get('quantity') if data.get('is_hourly') else None,
                    status=OperationStatus.APPROVED,
                    created_by=data['employee_id']
                )
                session.add(log)
                session.commit()
            
            # Добавляем операцию в список операций за день
            operations_today = data.get('operations_today', [])
            
            if data['is_hourly']:
                operations_today.append({
                    'is_hourly': True,
                    'hours': data['quantity']
                })
            else:
                operations_today.append({
                    'is_hourly': False,
                    'operation_id': data['operation_id'],
                    'quantity': data['quantity']
                })
            
            await state.update_data(operations_today=operations_today)
            
            await message.answer(
                "✅ Операция успешно добавлена!\n"
                "Хотите добавить еще операцию за сегодня?",
                reply_markup=get_continue_keyboard()
            )
            
            await EmployeeWorkEntry.adding_more.set()
            
        except Exception as e:
            await message.answer(f"❌ Ошибка сохранения: {str(e)}", reply_markup=get_keyboard_by_role("employee"))
            await state.finish()
    
    else:
        await message.answer("❌ Пожалуйста, выберите действие:", reply_markup=types.ReplyKeyboardMarkup(
            resize_keyboard=True, row_width=2
        ).add("✅ Подтвердить").add("✏️ Изменить").add("❌ Отмена"))

@dp.message_handler(state=EmployeeWorkEntry.adding_more)
async def add_more_decision(message: types.Message, state: FSMContext):
    """Решение о добавлении еще операций"""
    if message.text == "❌ Отмена":
        await message.answer("❌ Действие отменено.", reply_markup=get_keyboard_by_role("employee"))
        await state.finish()
        return
    
    if message.text == "✅ Завершить день":
        data = await state.get_data()
        
        # Сохраняем сводку за день
        if 'operations_today' in data and data['operations_today']:
            await save_daily_summary(
                data['employee_id'],
                date.today(),
                data['operations_today']
            )
            await message.answer("✅ День завершен! Все операции сохранены.", reply_markup=get_keyboard_by_role("employee"))
        else:
            await message.answer("❌ Вы не добавили ни одной операции.", reply_markup=get_keyboard_by_role("employee"))
        
        await state.finish()
        return
    
    if message.text == "➕ Добавить еще операцию":
        # Начинаем процесс добавления новой операции
        employee = get_user_employee(str(message.from_user.id))
        
        with Session() as session:
            operations = session.query(Operation).filter(Operation.is_active == True).all()
        
        await message.answer(
            "Выберите операцию:",
            reply_markup=get_employee_operations_keyboard(operations, show_hourly=True)
        )
        await EmployeeWorkEntry.selecting_operation.set()
        return
    
    if message.text == "⏰ Добавить часовую работу":
        await state.update_data(is_hourly=True, operation_id=None, operation_name="Почасовая работа")
        await message.answer("Введите количество часов:", reply_markup=get_cancel_keyboard())
        await EmployeeWorkEntry.entering_quantity.set()
        return

# ==================== ДОБАВЛЕНИЕ СОТРУДНИКА ====================
@dp.message_handler(text="👥 Добавить сотрудника")
@check_access_decorator(role_required="admin")
async def add_employee_start(message: types.Message, state: FSMContext):
    """Начало добавления сотрудника"""
    await message.answer("Введите ФИО сотрудника:", reply_markup=get_cancel_keyboard())
    await AddEmployee.entering_name.set()

@dp.message_handler(state=AddEmployee.entering_name)
async def add_employee_name(message: types.Message, state: FSMContext):
    """Ввод ФИО сотрудника"""
    if message.text == "❌ Отмена":
        await message.answer("❌ Действие отменено.", reply_markup=get_keyboard_by_role("admin"))
        await state.finish()
        return
    
    await state.update_data(name=message.text)
    await message.answer("Введите должность сотрудника:", reply_markup=get_cancel_keyboard())
    await state.set_state(AddEmployee.entering_position)

@dp.message_handler(state=AddEmployee.entering_position)
async def add_employee_position(message: types.Message, state: FSMContext):
    """Ввод должности сотрудника"""
    if message.text == "❌ Отмена":
        await message.answer("❌ Действие отменено.", reply_markup=get_keyboard_by_role("admin"))
        await state.finish()
        return
    
    await state.update_data(position=message.text)
    await message.answer("Введите почасовую ставку (0 если оплата только за операции):", reply_markup=get_cancel_keyboard())
    await state.set_state(AddEmployee.entering_hourly_rate)

@dp.message_handler(state=AddEmployee.entering_hourly_rate)
async def add_employee_rate(message: types.Message, state: FSMContext):
    """Ввод почасовой ставки"""
    if message.text == "❌ Отмена":
        await message.answer("❌ Действие отменено.", reply_markup=get_keyboard_by_role("admin"))
        await state.finish()
        return
    
    try:
        rate = float(message.text.replace(",", "."))
        await state.update_data(hourly_rate=rate)
        await message.answer("Введите Telegram ID сотрудника (необязательно, для привязки аккаунта):", reply_markup=get_cancel_keyboard())
        await state.set_state(AddEmployee.entering_telegram_id)
    except ValueError:
        await message.answer("❌ Пожалуйста, введите число:")

@dp.message_handler(state=AddEmployee.entering_telegram_id)
async def add_employee_telegram_id(message: types.Message, state: FSMContext):
    """Ввод Telegram ID сотрудника"""
    if message.text == "❌ Отмена":
        await message.answer("❌ Действие отменено.", reply_markup=get_keyboard_by_role("admin"))
        await state.finish()
        return
    
    telegram_id = message.text.strip()
    
    # Проверяем, не введен ли дефис или пустая строка
    if telegram_id.lower() == 'нет' or telegram_id == '' or telegram_id == '-':
        telegram_id = None
    else:
        # Проверяем уникальность Telegram ID
        with Session() as session:
            existing_employee = session.query(Employee).filter(
                Employee.telegram_id == telegram_id
            ).first()
            
            if existing_employee:
                await message.answer(
                    f"❌ Telegram ID {telegram_id} уже привязан к сотруднику {existing_employee.name}.\n"
                    f"Введите другой Telegram ID или 'нет', если не нужно привязывать:",
                    reply_markup=get_cancel_keyboard()
                )
                return
    
    await state.update_data(telegram_id=telegram_id)
    await message.answer("Введите телефон сотрудника (необязательно):", reply_markup=get_cancel_keyboard())
    await state.set_state(AddEmployee.entering_phone)

@dp.message_handler(state=AddEmployee.entering_phone)
async def add_employee_phone(message: types.Message, state: FSMContext):
    """Ввод телефона сотрудника"""
    if message.text == "❌ Отмена":
        await message.answer("❌ Действие отменено.", reply_markup=get_keyboard_by_role("admin"))
        await state.finish()
        return
    
    phone = message.text.strip()
    if phone.lower() == 'нет' or phone == '' or phone == '-':
        phone = None
    
    data = await state.get_data()
    
    # Формируем сводку для подтверждения
    summary = (
        f"📋 Подтвердите данные сотрудника:\n\n"
        f"👤 ФИО: {data['name']}\n"
        f"💼 Должность: {data['position']}\n"
        f"💰 Почасовая ставка: {data['hourly_rate']} руб.\n"
        f"🆔 Telegram ID: {data['telegram_id'] or 'не указан'}\n"
        f"📞 Телефон: {phone or 'не указан'}"
    )
    
    await state.update_data(phone=phone)
    
    keyboard = types.ReplyKeyboardMarkup(resize_keyboard=True, row_width=2)
    keyboard.add(
        types.KeyboardButton("✅ Подтвердить"),
        types.KeyboardButton("✏️ Изменить"),
        types.KeyboardButton("❌ Отмена")
    )
    
    await message.answer(summary, reply_markup=keyboard)
    await state.set_state(AddEmployee.confirming)

@dp.message_handler(state=AddEmployee.confirming)
async def confirm_add_employee(message: types.Message, state: FSMContext):
    """Подтверждение добавления сотрудника"""
    if message.text == "❌ Отмена":
        await message.answer("❌ Действие отменено.", reply_markup=get_keyboard_by_role("admin"))
        await state.finish()
        return
    
    if message.text == "✏️ Изменить":
        await message.answer("Введите ФИО сотрудника:", reply_markup=get_cancel_keyboard())
        await AddEmployee.entering_name.set()
        return
    
    if message.text == "✅ Подтвердить":
        data = await state.get_data()
        
        try:
            with Session() as session:
                employee = Employee(
                    name=data['name'],
                    position=data['position'],
                    hourly_rate=data['hourly_rate'],
                    telegram_id=data['telegram_id'],
                    phone=data['phone'],
                    is_active=True
                )
                session.add(employee)
                session.commit()
            
            await message.answer(
                f"✅ Сотрудник {data['name']} успешно добавлен!",
                reply_markup=get_keyboard_by_role("admin")
            )
            
        except Exception as e:
            await message.answer(f"❌ Ошибка сохранения: {str(e)}", reply_markup=get_keyboard_by_role("admin"))
        
        await state.finish()
    
    else:
        await message.answer("❌ Пожалуйста, выберите действие:", reply_markup=types.ReplyKeyboardMarkup(
            resize_keyboard=True, row_width=2
        ).add("✅ Подтвердить").add("✏️ Изменить").add("❌ Отмена"))

# ==================== ДОБАВЛЕНИЕ ОПЕРАЦИИ ====================

@dp.message_handler(Command("bind"))
@check_access_decorator(role_required="admin")
async def bind_employee_command(message: types.Message, user_data: dict):
    """Привязка сотрудника к Telegram ID (только для админов)"""
    args = message.text.split()[1:] if len(message.text.split()) > 1 else []
    
    if len(args) != 2:
        await message.answer(
            "📝 Использование: /bind <id_сотрудника> <telegram_id>\n"
            "Пример: /bind 1 123456789\n\n"
            "📋 Список сотрудников:"
        )
        
        with Session() as session:
            employees = session.query(Employee).filter(Employee.is_active == True).all()
            for emp in employees:
                await message.answer(
                    f"ID: {emp.id} | Имя: {emp.name} | Текущий Telegram ID: {emp.telegram_id or 'не привязан'}"
                )
        return
    
    try:
        employee_id = int(args[0])
        telegram_id = args[1]
        
        # Проверяем, что telegram_id не является спецсимволами
        if telegram_id in ['-', '', 'нет', 'null', '0']:
            telegram_id = None
        
        with Session() as session:
            employee = session.query(Employee).filter(Employee.id == employee_id).first()
            
            if not employee:
                await message.answer("❌ Сотрудник не найден.")
                return
            
            # Проверяем уникальность Telegram ID
            if telegram_id:
                existing = session.query(Employee).filter(
                    Employee.telegram_id == telegram_id,
                    Employee.id != employee_id
                ).first()
                
                if existing:
                    await message.answer(f"❌ Telegram ID {telegram_id} уже привязан к сотруднику {existing.name}.")
                    return
            
            employee.telegram_id = telegram_id
            session.commit()
            
            # Обновляем роль пользователя, если Telegram ID указан
            if telegram_id:
                user = session.query(User).filter(User.telegram_id == telegram_id).first()
                if user:
                    user.role = UserRole.EMPLOYEE
                    user.employee_id = employee_id
                    session.commit()
            
            if telegram_id:
                await message.answer(
                    f"✅ Сотрудник {employee.name} привязан к Telegram ID {telegram_id}\n\n"
                    f"Теперь сотрудник может зайти в бота и увидеть меню сотрудника."
                )
            else:
                await message.answer(
                    f"✅ У сотрудника {employee.name} очищен Telegram ID.\n"
                    f"Сотрудник больше не сможет входить как сотрудник через бота."
                )
            
    except ValueError:
        await message.answer("❌ Неверный формат. ID сотрудника должно быть числом.")
    except Exception as e:
        await message.answer(f"❌ Ошибка: {str(e)}")

@dp.message_handler(text="⚙️ Добавить операцию")
@check_access_decorator(role_required="admin")
async def add_operation_start(message: types.Message, state: FSMContext):
    """Начало добавления операции"""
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
    await state.set_state(AddOperation.entering_cost)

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
        await state.set_state(AddOperation.entering_description)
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
    if description.lower() == 'нет' or description == '':
        description = None
    
    data = await state.get_data()
    
    summary = (
        f"📋 Подтвердите данные операции:\n\n"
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
    await state.set_state(AddOperation.confirming)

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
                    is_active=True
                )
                session.add(operation)
                session.commit()
            
            await message.answer(
                f"✅ Операция '{data['name']}' добавлена с стоимостью {data['cost']} руб.!",
                reply_markup=get_keyboard_by_role("admin")
            )
            
        except Exception as e:
            await message.answer(f"❌ Ошибка сохранения: {str(e)}", reply_markup=get_keyboard_by_role("admin"))
        
        await state.finish()
    
    else:
        await message.answer("❌ Пожалуйста, выберите действие:", reply_markup=types.ReplyKeyboardMarkup(
            resize_keyboard=True, row_width=2
        ).add("✅ Подтвердить").add("✏️ Изменить").add("❌ Отмена"))

# ==================== ИЗМЕНЕНИЕ СТОИМОСТИ ОПЕРАЦИИ ====================
@dp.message_handler(text="💰 Изменить стоимость")
@check_access_decorator(role_required="admin")
async def edit_operation_start(message: types.Message, state: FSMContext):
    """Начало изменения стоимости операции"""
    with Session() as session:
        operations = session.query(Operation).filter(Operation.is_active == True).all()
    
    if not operations:
        await message.answer("❌ Нет доступных операций.")
        return
    
    keyboard = types.ReplyKeyboardMarkup(resize_keyboard=True, row_width=2)
    
    for operation in operations:
        keyboard.add(types.KeyboardButton(f"⚙️ {operation.name}"))
    
    keyboard.add(types.KeyboardButton("❌ Отмена"))
    
    await message.answer("Выберите операцию для изменения стоимости:", reply_markup=keyboard)
    await EditOperation.selecting_operation.set()

@dp.message_handler(state=EditOperation.selecting_operation)
async def select_operation_to_edit(message: types.Message, state: FSMContext):
    """Выбор операции для изменения стоимости"""
    if message.text == "❌ Отмена":
        await message.answer("❌ Действие отменено.", reply_markup=get_keyboard_by_role("admin"))
        await state.finish()
        return
    
    operation_name = message.text.replace("⚙️ ", "")
    
    with Session() as session:
        operation = session.query(Operation).filter(
            Operation.name == operation_name,
            Operation.is_active == True
        ).first()
    
    if not operation:
        await message.answer("❌ Операция не найдена!")
        await state.finish()
        return
    
    await state.update_data(operation_id=operation.id, old_cost=operation.cost, operation_name=operation.name)
    
    await message.answer(
        f"Операция: {operation.name}\n"
        f"Текущая стоимость: {operation.cost} руб.\n\n"
        f"Введите новую стоимость:",
        reply_markup=get_cancel_keyboard()
    )
    await state.set_state(EditOperation.entering_new_cost)

@dp.message_handler(state=EditOperation.entering_new_cost)
async def enter_new_cost(message: types.Message, state: FSMContext):
    """Ввод новой стоимости"""
    if message.text == "❌ Отмена":
        await message.answer("❌ Действие отменено.", reply_markup=get_keyboard_by_role("admin"))
        await state.finish()
        return
    
    try:
        new_cost = float(message.text.replace(",", "."))
        
        if new_cost <= 0:
            await message.answer("❌ Стоимость должна быть больше 0. Введите снова:")
            return
        
        await state.update_data(new_cost=new_cost)
        
        data = await state.get_data()
        
        summary = (
            f"📋 Подтвердите изменение:\n\n"
            f"⚙️ Операция: {data['operation_name']}\n"
            f"💰 Было: {data['old_cost']} руб.\n"
            f"💰 Стало: {new_cost} руб."
        )
        
        keyboard = types.ReplyKeyboardMarkup(resize_keyboard=True, row_width=2)
        keyboard.add(
            types.KeyboardButton("✅ Подтвердить"),
            types.KeyboardButton("✏️ Изменить"),
            types.KeyboardButton("❌ Отмена")
        )
        
        await message.answer(summary, reply_markup=keyboard)
        await state.set_state(EditOperation.confirming)
        
    except ValueError:
        await message.answer("❌ Пожалуйста, введите число:")

@dp.message_handler(state=EditOperation.confirming)
async def confirm_edit_operation(message: types.Message, state: FSMContext):
    """Подтверждение изменения стоимости"""
    if message.text == "❌ Отмена":
        await message.answer("❌ Действие отменено.", reply_markup=get_keyboard_by_role("admin"))
        await state.finish()
        return
    
    if message.text == "✏️ Изменить":
        await message.answer("Введите новую стоимость:", reply_markup=get_cancel_keyboard())
        await EditOperation.entering_new_cost.set()
        return
    
    if message.text == "✅ Подтвердить":
        data = await state.get_data()
        
        try:
            with Session() as session:
                operation = session.query(Operation).filter(Operation.id == data['operation_id']).first()
                operation.cost = data['new_cost']
                session.commit()
            
            await message.answer(
                f"✅ Стоимость операции изменена!\n"
                f"Было: {data['old_cost']} руб.\n"
                f"Стало: {data['new_cost']} руб.",
                reply_markup=get_keyboard_by_role("admin")
            )
            
        except Exception as e:
            await message.answer(f"❌ Ошибка сохранения: {str(e)}", reply_markup=get_keyboard_by_role("admin"))
        
        await state.finish()
    
    else:
        await message.answer("❌ Пожалуйста, выберите действие:", reply_markup=types.ReplyKeyboardMarkup(
            resize_keyboard=True, row_width=2
        ).add("✅ Подтвердить").add("✏️ Изменить").add("❌ Отмена"))

# ==================== ВЫПЛАТА ЗАРПЛАТЫ ====================
@dp.message_handler(text="💸 Выплатить зарплату")
@check_access_decorator(role_required="admin")
async def payment_start(message: types.Message, state: FSMContext):
    """Начало выплаты зарплаты"""
    with Session() as session:
        employees = session.query(Employee).filter(Employee.is_active == True).all()
    
    if not employees:
        await message.answer("❌ Нет активных сотрудников.")
        return
    
    keyboard = types.ReplyKeyboardMarkup(resize_keyboard=True, row_width=2)
    
    for employee in employees:
        keyboard.add(types.KeyboardButton(f"👤 {employee.name}"))
    
    keyboard.add(types.KeyboardButton("❌ Отмена"))
    
    await message.answer("Выберите сотрудника для выплаты:", reply_markup=keyboard)
    await PaymentState.selecting_employee.set()

@dp.message_handler(state=PaymentState.selecting_employee)
async def select_payment_employee(message: types.Message, state: FSMContext):
    """Выбор сотрудника для выплаты"""
    if message.text == "❌ Отмена":
        await message.answer("❌ Действие отменено.", reply_markup=get_keyboard_by_role("admin"))
        await state.finish()
        return
    
    employee_name = message.text.replace("👤 ", "")
    
    with Session() as session:
        employee = session.query(Employee).filter(
            Employee.name == employee_name,
            Employee.is_active == True
        ).first()
    
    if not employee:
        await message.answer("❌ Сотрудник не найден!")
        await state.finish()
        return
    
    balance = calculate_balance(employee.id)
    
    await state.update_data(employee_id=employee.id, employee_name=employee.name)
    
    await message.answer(
        f"Сотрудник: {employee.name}\n"
        f"Текущий баланс: {balance['balance']:.2f} руб.\n\n"
        f"Введите сумму выплаты:",
        reply_markup=get_cancel_keyboard()
    )
    await state.set_state(PaymentState.entering_amount)

@dp.message_handler(state=PaymentState.entering_amount)
async def enter_payment_amount(message: types.Message, state: FSMContext):
    """Ввод суммы выплаты"""
    if message.text == "❌ Отмена":
        await message.answer("❌ Действие отменено.", reply_markup=get_keyboard_by_role("admin"))
        await state.finish()
        return
    
    try:
        amount = float(message.text.replace(",", "."))
        
        if amount <= 0:
            await message.answer("❌ Сумма должна быть больше 0. Введите снова:")
            return
        
        data = await state.get_data()
        balance = calculate_balance(data['employee_id'])
        
        if amount > balance['balance']:
            await message.answer(f"❌ Сумма превышает баланс ({balance['balance']:.2f} руб.). Введите меньшую сумму:")
            return
        
        await state.update_data(amount=amount)
        
        await message.answer("Введите комментарий к выплате (необязательно):", reply_markup=get_cancel_keyboard())
        await state.set_state(PaymentState.entering_comment)
        
    except ValueError:
        await message.answer("❌ Пожалуйста, введите число:")

@dp.message_handler(state=PaymentState.entering_comment)
async def enter_payment_comment(message: types.Message, state: FSMContext):
    """Ввод комментария к выплате"""
    if message.text == "❌ Отмена":
        await message.answer("❌ Действие отменено.", reply_markup=get_keyboard_by_role("admin"))
        await state.finish()
        return
    
    comment = message.text.strip()
    if comment.lower() == 'нет' or comment == '':
        comment = None
    
    await state.update_data(comment=comment)
    
    await message.answer(
        "Выберите способ выплаты:",
        reply_markup=types.ReplyKeyboardMarkup(
            resize_keyboard=True, row_width=2
        ).add(
            "💳 Безналичный",
            "💵 Наличные",
            "🏦 Банковский перевод",
            "❌ Отмена"
        )
    )
    await state.set_state(PaymentState.entering_payment_method)

@dp.message_handler(state=PaymentState.entering_payment_method)
async def enter_payment_method(message: types.Message, state: FSMContext):
    """Ввод способа выплаты"""
    if message.text == "❌ Отмена":
        await message.answer("❌ Действие отменено.", reply_markup=get_keyboard_by_role("admin"))
        await state.finish()
        return
    
    payment_method = message.text
    
    data = await state.get_data()
    
    summary = (
        f"📋 Подтвердите выплату:\n\n"
        f"👤 Сотрудник: {data['employee_name']}\n"
        f"💰 Сумма: {data['amount']:.2f} руб.\n"
        f"📝 Комментарий: {data['comment'] or 'нет'}\n"
        f"🏦 Способ: {payment_method}\n"
        f"📅 Дата: {date.today().strftime('%d.%m.%Y')}"
    )
    
    await state.update_data(payment_method=payment_method)
    
    keyboard = types.ReplyKeyboardMarkup(resize_keyboard=True, row_width=2)
    keyboard.add(
        types.KeyboardButton("✅ Подтвердить"),
        types.KeyboardButton("✏️ Изменить"),
        types.KeyboardButton("❌ Отмена")
    )
    
    await message.answer(summary, reply_markup=keyboard)
    await state.set_state(PaymentState.confirming)

@dp.message_handler(state=PaymentState.confirming)
async def confirm_payment(message: types.Message, state: FSMContext):
    """Подтверждение выплаты"""
    if message.text == "❌ Отмена":
        await message.answer("❌ Действие отменено.", reply_markup=get_keyboard_by_role("admin"))
        await state.finish()
        return
    
    if message.text == "✏️ Изменить":
        await message.answer("Введите сумму выплаты:", reply_markup=get_cancel_keyboard())
        await PaymentState.entering_amount.set()
        return
    
    if message.text == "✅ Подтвердить":
        data = await state.get_data()
        
        try:
            telegram_id = str(message.from_user.id)
            
            # Исправлено: получаем объект пользователя из базы, а не словарь
            with Session() as session:
                # Ищем пользователя в базе
                user = session.query(User).filter(User.telegram_id == telegram_id).first()
                
                if not user:
                    # Если пользователя нет, создаем его
                    user = User(
                        telegram_id=telegram_id,
                        username=message.from_user.username,
                        first_name=message.from_user.first_name,
                        last_name=message.from_user.last_name,
                        role=UserRole.ADMIN  # или другая роль в зависимости от контекста
                    )
                    session.add(user)
                    session.flush()  # Получаем ID пользователя
                
                # Теперь используем user.id (число), а не user_data['id'] (словарь)
                payment = Payment(
                    employee_id=data['employee_id'],
                    user_id=user.id,  # ← ИСПРАВЛЕНО: user.id вместо user_data['id']
                    amount=data['amount'],
                    date=date.today(),
                    comment=data.get('comment'),
                    payment_method=data.get('payment_method')
                )
                session.add(payment)
                session.commit()
            
            new_balance = calculate_balance(data['employee_id'])
            
            await message.answer(
                f"✅ Выплата зарегистрирована!\n\n"
                f"👤 Сотрудник: {data['employee_name']}\n"
                f"💰 Сумма: {data['amount']:.2f} руб.\n"
                f"🏦 Способ: {data.get('payment_method', 'не указан')}\n"
                f"⚖️ Новый баланс: {new_balance['balance']:.2f} руб.",
                reply_markup=get_keyboard_by_role("admin")
            )
            
        except Exception as e:
            logger.error(f"Ошибка при сохранении выплаты: {e}")
            await message.answer(f"❌ Ошибка сохранения: {str(e)}", reply_markup=get_keyboard_by_role("admin"))
        
        await state.finish()
    
    else:
        await message.answer("❌ Пожалуйста, выберите действие:", reply_markup=types.ReplyKeyboardMarkup(
            resize_keyboard=True, row_width=2
        ).add("✅ Подтвердить").add("✏️ Изменить").add("❌ Отмена"))

# ==================== ОТЧЕТЫ ====================
@dp.message_handler(text="📊 Отчеты")
@check_access_decorator(role_required="admin")
async def reports_menu(message: types.Message, state: FSMContext):
    """Меню отчетов"""
    keyboard = types.ReplyKeyboardMarkup(resize_keyboard=True, row_width=2)
    keyboard.add(
        types.KeyboardButton("📋 Отчет по сотрудникам"),
        types.KeyboardButton("⚙️ Отчет по операциям"),
        types.KeyboardButton("🔙 Назад")
    )
    
    await message.answer("Выберите тип отчета:", reply_markup=keyboard)
    await state.set_state(ReportState.selecting_type)

@dp.message_handler(state=ReportState.selecting_type)
async def select_report_type(message: types.Message, state: FSMContext):
    """Выбор типа отчета"""
    if message.text == "🔙 Назад":
        await message.answer("Главное меню:", reply_markup=get_keyboard_by_role("admin"))
        await state.finish()
        return
    
    report_type = None
    if message.text == "📋 Отчет по сотрудникам":
        report_type = "employees"
    elif message.text == "⚙️ Отчет по операциям":
        report_type = "operations"
    else:
        await message.answer("❌ Пожалуйста, выберите тип отчета из списка:")
        return
    
    await state.update_data(report_type=report_type)
    
    keyboard = get_report_period_keyboard()
    keyboard.add(types.KeyboardButton("🔙 Назад"))
    
    await message.answer("Выберите период:", reply_markup=keyboard)
    await state.set_state(ReportState.selecting_period)

@dp.message_handler(state=ReportState.selecting_period)
async def select_period(message: types.Message, state: FSMContext):
    """Выбор периода отчета"""
    if message.text == "🔙 Назад":
        keyboard = types.ReplyKeyboardMarkup(resize_keyboard=True, row_width=2)
        keyboard.add(
            types.KeyboardButton("📋 Отчет по сотрудникам"),
            types.KeyboardButton("⚙️ Отчет по операциям"),
            types.KeyboardButton("🔙 Назад")
        )
        
        await message.answer("Выберите тип отчета:", reply_markup=keyboard)
        await ReportState.selecting_type.set()
        return
    
    period_map = {
        "📅 Сегодня": "today",
        "📅 Неделя": "week",
        "📅 Месяц": "month",
        "📅 Год": "year",
        "📅 Все время": "all"
    }
    
    period = period_map.get(message.text)
    if not period:
        await message.answer("❌ Пожалуйста, выберите период из списка:")
        return
    
    data = await state.get_data()
    start_date, end_date = get_period_dates(period)
    
    if data['report_type'] == 'employees':
        await generate_employees_report(message, start_date, end_date)
    elif data['report_type'] == 'operations':
        await generate_operations_report(message, start_date, end_date)
    
    await state.finish()

async def generate_employees_report(message, start_date, end_date):
    """Генерация отчета по сотрудникам"""
    with Session() as session:
        employees = session.query(Employee).filter(Employee.is_active == True).all()
        report_text = "📊 Отчет по сотрудникам"
        
        if start_date and end_date:
            if start_date == end_date:
                report_text += f" за {format_date(start_date)}:\n\n"
            else:
                report_text += f" за период с {format_date(start_date)} по {format_date(end_date)}:\n\n"
        else:
            report_text += " за все время:\n\n"
        
        total_earned = 0
        total_paid = 0
        total_balance = 0
        
        for emp in employees:
            balance = calculate_balance(emp.id, end_date)
            total_earned += balance['earned']
            total_paid += balance['paid']
            total_balance += balance['balance']
            
            report_text += (
                f"👤 {emp.name}\n"
                f"   📈 Заработано: {balance['earned']:.2f} руб.\n"
                f"   📤 Выплачено: {balance['paid']:.2f} руб.\n"
                f"   ⚖️ Баланс: {balance['balance']:.2f} руб.\n\n"
            )
        
        report_text += f"📊 Итого по всем сотрудникам:\n"
        report_text += f"   📈 Всего заработано: {total_earned:.2f} руб.\n"
        report_text += f"   📤 Всего выплачено: {total_paid:.2f} руб.\n"
        report_text += f"   ⚖️ Общий баланс: {total_balance:.2f} руб.\n"
        
        await message.answer(report_text, reply_markup=get_keyboard_by_role("admin"))

async def generate_operations_report(message, start_date, end_date):
    """Генерация отчета по операциям"""
    with Session() as session:
        query = session.query(
            Operation.name,
            func.sum(OperationLog.quantity).label('total_quantity'),
            func.sum(OperationLog.quantity * Operation.cost).label('total_cost')
        ).join(OperationLog, Operation.id == OperationLog.operation_id)\
         .filter(
            OperationLog.confirmed == 1,
            OperationLog.status == OperationStatus.APPROVED,
            OperationLog.is_hourly == False
         )
        
        if start_date:
            query = query.filter(OperationLog.work_date >= start_date)
        if end_date:
            query = query.filter(OperationLog.work_date <= end_date)
        
        results = query.group_by(Operation.name).all()
        
        report_text = "📊 Отчет по операциям"
        
        if start_date and end_date:
            if start_date == end_date:
                report_text += f" за {format_date(start_date)}:\n\n"
            else:
                report_text += f" за период с {format_date(start_date)} по {format_date(end_date)}:\n\n"
        else:
            report_text += " за все время:\n\n"
        
        if results:
            total_quantity = 0
            total_cost = 0
            
            for name, quantity, cost in results:
                total_quantity += quantity or 0
                total_cost += cost or 0
                report_text += f"⚙️ {name}\n   📦 Количество: {quantity or 0}\n   💰 Сумма: {cost or 0:.2f} руб.\n\n"
            
            report_text += f"📊 Итого:\n"
            report_text += f"   📦 Всего операций: {total_quantity}\n"
            report_text += f"   💰 Общая сумма: {total_cost:.2f} руб.\n"
        else:
            report_text += "За выбранный период операций не найдено.\n"
        
        # Почасовая работа
        hourly_query = session.query(
            func.sum(OperationLog.hourly_hours).label('total_hours'),
            func.sum(OperationLog.hourly_hours * Employee.hourly_rate).label('total_amount')
        ).join(Employee, OperationLog.employee_id == Employee.id)\
         .filter(
            OperationLog.confirmed == 1,
            OperationLog.status == OperationStatus.APPROVED,
            OperationLog.is_hourly == True
         )
        
        if start_date:
            hourly_query = hourly_query.filter(OperationLog.work_date >= start_date)
        if end_date:
            hourly_query = hourly_query.filter(OperationLog.work_date <= end_date)
        
        hourly = hourly_query.first()
        
        if hourly and hourly.total_hours:
            report_text += f"\n⏰ Почасовая работа:\n"
            report_text += f"   ⏱️ Всего часов: {hourly.total_hours}\n"
            report_text += f"   💰 Общая сумма: {hourly.total_amount or 0:.2f} руб.\n"
        
        await message.answer(report_text, reply_markup=get_keyboard_by_role("admin"))

# ==================== БАЛАНСЫ СОТРУДНИКОВ ====================
@dp.message_handler(text="📋 Балансы")
@check_access_decorator(role_required="admin")
async def show_balances(message: types.Message):
    """Показывает балансы всех сотрудников"""
    with Session() as session:
        employees = session.query(Employee).filter(Employee.is_active == True).all()
    
    if not employees:
        await message.answer("❌ Нет активных сотрудников.")
        return
    
    report_text = "💰 Балансы сотрудников:\n\n"
    
    total_balance = 0
    for emp in employees:
        balance = calculate_balance(emp.id)
        total_balance += balance['balance']
        report_text += (
            f"👤 {emp.name}\n"
            f"   📈 Заработано: {balance['earned']:.2f} руб.\n"
            f"   📤 Выплачено: {balance['paid']:.2f} руб.\n"
            f"   ⚖️ Баланс: {balance['balance']:.2f} руб.\n\n"
        )
    
    report_text += f"💰 Общий баланс по всем сотрудникам: {total_balance:.2f} руб."
    
    await message.answer(report_text)

@dp.message_handler(text="✏️ Изменить данные", state=EditEmployeesState.choosing_employee_action)
async def edit_employee_data_start(message: types.Message, state: FSMContext):
    """Начало изменения данных сотрудника"""
    await message.answer(
        "Введите ID сотрудника для изменения данных:\n"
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
            
            await state.update_data(
                employee_id=employee_id,
                current_name=employee.name,
                current_position=employee.position,
                current_rate=employee.hourly_rate,
                current_phone=employee.phone
            )
            
            keyboard = types.ReplyKeyboardMarkup(resize_keyboard=True, row_width=2)
            keyboard.add(
                types.KeyboardButton("👤 Изменить имя"),
                types.KeyboardButton("💼 Изменить должность"),
                types.KeyboardButton("💰 Изменить ставку"),
                types.KeyboardButton("📞 Изменить телефон"),
                types.KeyboardButton("❌ Отмена")
            )
            
            await message.answer(
                f"👤 Сотрудник: {employee.name}\n"
                f"💼 Должность: {employee.position or 'не указана'}\n"
                f"💰 Почасовая ставка: {employee.hourly_rate or 0} руб.\n"
                f"📞 Телефон: {employee.phone or 'не указан'}\n\n"
                f"Что вы хотите изменить?",
                reply_markup=keyboard
            )
            await EditEmployeesState.editing_name.set()
            
    except ValueError:
        await message.answer("❌ Неверный формат ID. Введите число:", reply_markup=get_cancel_keyboard())
    except Exception as e:
        await message.answer(f"❌ Ошибка: {str(e)}", reply_markup=get_cancel_keyboard())

@dp.message_handler(text="👤 Изменить имя", state=EditEmployeesState.editing_name)
async def edit_employee_name_start(message: types.Message, state: FSMContext):
    """Начало изменения имени сотрудника"""
    await message.answer("Введите новое имя сотрудника:", reply_markup=get_cancel_keyboard())
    await state.update_data(editing_field="name")

@dp.message_handler(text="💼 Изменить должность", state=EditEmployeesState.editing_name)
async def edit_employee_position_start(message: types.Message, state: FSMContext):
    """Начало изменения должности сотрудника"""
    await message.answer("Введите новую должность сотрудника:", reply_markup=get_cancel_keyboard())
    await state.update_data(editing_field="position")

@dp.message_handler(text="💰 Изменить ставку", state=EditEmployeesState.editing_name)
async def edit_employee_rate_start(message: types.Message, state: FSMContext):
    """Начало изменения ставки сотрудника"""
    await message.answer("Введите новую почасовую ставку:", reply_markup=get_cancel_keyboard())
    await state.update_data(editing_field="rate")

@dp.message_handler(text="📞 Изменить телефон", state=EditEmployeesState.editing_name)
async def edit_employee_phone_start(message: types.Message, state: FSMContext):
    """Начало изменения телефона сотрудника"""
    await message.answer("Введите новый телефон сотрудника:", reply_markup=get_cancel_keyboard())
    await state.update_data(editing_field="phone")

@dp.message_handler(state=EditEmployeesState.editing_name)
async def process_employee_edit(message: types.Message, state: FSMContext):
    """Обработка изменения данных сотрудника"""
    if message.text == "❌ Отмена":
        await message.answer("❌ Действие отменено.", reply_markup=get_employees_edit_keyboard())
        await EditEmployeesState.choosing_employee_action.set()
        return
    
    data = await state.get_data()
    editing_field = data.get('editing_field')
    employee_id = data.get('employee_id')
    
    if not employee_id:
        await message.answer("❌ Ошибка: сотрудник не выбран.")
        await state.finish()
        return
    
    try:
        with Session() as session:
            employee = session.query(Employee).filter(Employee.id == employee_id).first()
            
            if not employee:
                await message.answer("❌ Сотрудник не найден.")
                await state.finish()
                return
            
            old_value = ""
            new_value = message.text
            
            if editing_field == "name":
                old_value = employee.name
                employee.name = new_value
            elif editing_field == "position":
                old_value = employee.position or ""
                employee.position = new_value if new_value.strip() else None
            elif editing_field == "rate":
                try:
                    old_value = str(employee.hourly_rate or 0)
                    employee.hourly_rate = float(new_value.replace(",", "."))
                except ValueError:
                    await message.answer("❌ Неверный формат. Введите число:")
                    return
            elif editing_field == "phone":
                old_value = employee.phone or ""
                employee.phone = new_value if new_value.strip() else None
            
            session.commit()
            
            await message.answer(
                f"✅ Данные сотрудника обновлены!\n\n"
                f"👤 Сотрудник: {employee.name}\n"
                f"📝 Изменено поле: {editing_field}\n"
                f"📄 Было: {old_value}\n"
                f"📄 Стало: {new_value}",
                reply_markup=get_keyboard_by_role("super_admin")
            )
            
        await state.finish()
        
    except Exception as e:
        await message.answer(f"❌ Ошибка при обновлении: {str(e)}", reply_markup=get_keyboard_by_role("super_admin"))
        await state.finish()

@dp.message_handler(text="💰 Редактировать типы операций", state=EditOperationsState.selecting_action)
@check_access_decorator(role_required="super_admin")
async def edit_operation_types_start(message: types.Message, state: FSMContext, user_data: dict):
    """Начало редактирования типов операций"""
    keyboard = types.ReplyKeyboardMarkup(resize_keyboard=True, row_width=2)
    keyboard.add(
        types.KeyboardButton("✏️ Изменить стоимость"),
        types.KeyboardButton("➕ Добавить тип операции"),
        types.KeyboardButton("✏️ Изменить название"),
        types.KeyboardButton("🗑️ Удалить тип операции"),
        types.KeyboardButton("🔙 Назад")
    )
    
    await message.answer(
        "💰 Редактирование типов операций:\n"
        "Выберите действие:",
        reply_markup=keyboard
    )
    await EditOperationTypeState.selecting_action.set()

@dp.message_handler(text="🔙 Назад", state=EditOperationTypeState.selecting_action)
async def back_from_operation_types(message: types.Message, state: FSMContext):
    """Возврат из меню редактирования типов операций"""
    await edit_records_menu(message, state)

# Добавить после обработчиков команд:
@dp.message_handler(text="🗓️ Календарь")
@check_access_decorator(role_required="admin")
async def show_calendar(message: types.Message, state: FSMContext, user_data: dict):
    """Показать календарь"""
    now = datetime.now()
    keyboard = get_calendar_keyboard(now.year, now.month)
    await message.answer("📅 Выберите дату для просмотра:", reply_markup=keyboard)

@dp.message_handler(text="🗓️ Календарь")
async def show_calendar_handler(message: types.Message):
    """Показать календарь"""
    telegram_id = str(message.from_user.id)
    user_data = await get_or_create_user(telegram_id=telegram_id)
    
    # Определяем роль
    if isinstance(user_data, dict):
        role = user_data.get('role', 'employee')
    else:
        role = user_data.role if hasattr(user_data, 'role') else 'employee'
    
    # Проверяем доступ
    if role not in ['super_admin', 'admin']:
        await message.answer("❌ У вас нет доступа к этой функции.")
        return
    
    now = datetime.now()
    keyboard = get_calendar_keyboard(now.year, now.month)
    await message.answer("📅 Выберите дату для просмотра:", reply_markup=keyboard)

# Добавим после функции edit_operations_start:
@dp.message_handler(text="⚙️ Редактировать типы операций", state=EditOperationsState.selecting_action)
@check_access_decorator(role_required="super_admin")
async def edit_operation_types_start(message: types.Message, state: FSMContext, user_data: dict):
    """Начало редактирования типов операций"""
    keyboard = types.ReplyKeyboardMarkup(resize_keyboard=True, row_width=2)
    keyboard.add(
        types.KeyboardButton("💰 Изменить стоимость"),
        types.KeyboardButton("➕ Добавить тип операции"),
        types.KeyboardButton("✏️ Изменить название"),
        types.KeyboardButton("🗑️ Удалить тип операции"),
        types.KeyboardButton("🔙 Назад")
    )
    
    await message.answer(
        "💰 Редактирование типов операций:\n"
        "Выберите действие:",
        reply_markup=keyboard
    )
    await EditOperationTypeState.selecting_action.set()

@dp.message_handler(text="✏️ Изменить данные", state=EditEmployeesState.choosing_employee_action)
async def edit_employee_data_start(message: types.Message, state: FSMContext):
    """Начало изменения данных сотрудника"""
    await message.answer(
        "Введите ID сотрудника для изменения:\n"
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
            
            await state.update_data(
                employee_id=employee_id,
                current_name=employee.name,
                current_position=employee.position,
                current_rate=employee.hourly_rate,
                current_phone=employee.phone
            )
            
            keyboard = types.ReplyKeyboardMarkup(resize_keyboard=True, row_width=2)
            keyboard.add(
                types.KeyboardButton("👤 Изменить имя"),
                types.KeyboardButton("💼 Изменить должность"),
                types.KeyboardButton("💰 Изменить ставку"),
                types.KeyboardButton("📞 Изменить телефон"),
                types.KeyboardButton("❌ Отмена")
            )
            
            await message.answer(
                f"👤 Сотрудник: {employee.name}\n"
                f"💼 Должность: {employee.position or 'не указана'}\n"
                f"💰 Почасовая ставка: {employee.hourly_rate or 0} руб.\n"
                f"📞 Телефон: {employee.phone or 'не указан'}\n\n"
                f"Что вы хотите изменить?",
                reply_markup=keyboard
            )
            await EditEmployeesState.editing_name.set()
            
    except ValueError:
        await message.answer("❌ Неверный формат ID. Введите число:", reply_markup=get_cancel_keyboard())

async def show_day_employees(callback_query: types.CallbackQuery, date_str: str):
    """Показать сотрудников за день"""
    with Session() as session:
        # Получаем уникальных сотрудников за день
        employees = session.query(Employee).join(OperationLog).filter(
            OperationLog.work_date == date_str,
            OperationLog.confirmed == 1,
            OperationLog.status == OperationStatus.APPROVED
        ).distinct().all()
    
    text = f"👥 Сотрудники, работавшие {format_date(date_str)}:\n\n"
    
    if employees:
        for emp in employees:
            # Рассчитываем сумму за день для сотрудника
            operations = session.query(OperationLog).filter(
                OperationLog.employee_id == emp.id,
                OperationLog.work_date == date_str,
                OperationLog.confirmed == 1,
                OperationLog.status == OperationStatus.APPROVED
            ).all()
            
            total = 0
            for op in operations:
                if op.is_hourly:
                    total += op.hourly_hours * emp.hourly_rate
                else:
                    total += op.quantity * op.operation.cost
            
            text += f"👤 {emp.name}: {total:.2f} руб.\n"
    else:
        text += "❌ В этот день не работал ни один сотрудник."
    
    await callback_query.message.edit_text(text, reply_markup=get_day_details_keyboard(date_str))

async def show_day_operations(callback_query: types.CallbackQuery, date_str: str):
    """Показать операции за день"""
    with Session() as session:
        operations = session.query(OperationLog).filter(
            OperationLog.work_date == date_str,
            OperationLog.confirmed == 1,
            OperationLog.status == OperationStatus.APPROVED
        ).order_by(OperationLog.employee_id).all()
    
    text = f"⚙️ Операции за {format_date(date_str)}:\n\n"
    
    if operations:
        current_employee = None
        for op in operations:
            if op.employee != current_employee:
                current_employee = op.employee
                text += f"\n👤 {current_employee.name}:\n"
            
            if op.is_hourly:
                amount = op.hourly_hours * op.employee.hourly_rate
                text += f"   ⏰ Почасовая: {op.hourly_hours} ч. = {amount:.2f} руб.\n"
            else:
                amount = op.quantity * op.operation.cost
                text += f"   ⚙️ {op.operation.name}: {op.quantity} шт. = {amount:.2f} руб.\n"
    else:
        text += "❌ В этот день не было операций."
    
    await callback_query.message.edit_text(text, reply_markup=get_day_details_keyboard(date_str))

async def show_day_summary(callback_query: types.CallbackQuery, date_str: str):
    """Показать сводку за день"""
    summary = get_day_summary(date_str)
    
    text = f"📅 Сводка за {format_date(date_str)}:\n\n"
    text += f"👥 Работало сотрудников: {summary['total_employees']}\n"
    text += f"⚙️ Всего операций: {summary['total_operations']}\n"
    text += f"💰 Общая сумма: {summary['total_amount']:.2f} руб.\n\n"
    
    if summary['employees']:
        text += "Сотрудники, которые работали:\n"
        for emp in summary['employees']:
            # Рассчитываем сумму для каждого сотрудника
            emp_operations = [op for op in summary['operations'] if op.employee_id == emp.id]
            emp_total = 0
            for op in emp_operations:
                if op.is_hourly:
                    emp_total += op.hourly_hours * emp.hourly_rate
                else:
                    emp_total += op.quantity * op.operation.cost
            
            text += f"• {emp.name}: {emp_total:.2f} руб.\n"
    
    await callback_query.message.edit_text(text, reply_markup=get_day_details_keyboard(date_str))

# ==================== ВЫГРУЗКА В EXCEL ====================
@dp.message_handler(text="📥 Выгрузить в Excel")
@check_access_decorator(role_required="admin")
async def export_to_excel(message: types.Message):
    """Выгрузка данных в Excel"""
    try:
        from openpyxl import Workbook
        from openpyxl.styles import Font, Alignment
        
        wb = Workbook()
        ws = wb.active
        ws.title = "Отчет"
        
        # Заголовки
        headers = ["Дата работы", "Сотрудник", "Тип операции", "Операция", "Количество/Часы", "Ставка/Стоимость", "Сумма"]
        for col, header in enumerate(headers, 1):
            cell = ws.cell(row=1, column=col, value=header)
            cell.font = Font(bold=True)
            cell.alignment = Alignment(horizontal='center')
        
        with Session() as session:
            # Получаем все операции (и почасовые, и обычные)
            operations = session.query(
                OperationLog.work_date,
                Employee.name.label('employee_name'),
                OperationLog.is_hourly,
                Operation.name.label('operation_name'),
                OperationLog.quantity,
                OperationLog.hourly_hours,
                Operation.cost,
                Employee.hourly_rate,
                (func.coalesce(OperationLog.quantity * Operation.cost, 
                               OperationLog.hourly_hours * Employee.hourly_rate)).label('total')
            ).join(Employee, OperationLog.employee_id == Employee.id)\
             .outerjoin(Operation, OperationLog.operation_id == Operation.id)\
             .filter(
                OperationLog.confirmed == 1,
                OperationLog.status == OperationStatus.APPROVED
             ).order_by(OperationLog.work_date.desc(), Employee.name).all()
            
            row = 2
            for op in operations:
                ws.cell(row=row, column=1, value=op.work_date.strftime('%Y-%m-%d'))
                ws.cell(row=row, column=2, value=op.employee_name)
                
                if op.is_hourly:
                    ws.cell(row=row, column=3, value="Почасовая")
                    ws.cell(row=row, column=4, value="Почасовая работа")
                    ws.cell(row=row, column=5, value=op.hourly_hours)
                    ws.cell(row=row, column=6, value=op.hourly_rate)
                    ws.cell(row=row, column=7, value=op.total if op.total else 0)
                else:
                    ws.cell(row=row, column=3, value="Операция")
                    ws.cell(row=row, column=4, value=op.operation_name)
                    ws.cell(row=row, column=5, value=op.quantity)
                    ws.cell(row=row, column=6, value=op.cost)
                    ws.cell(row=row, column=7, value=op.total if op.total else 0)
                
                row += 1
        
        # Автоматическая ширина столбцов
        for column in ws.columns:
            max_length = 0
            column_letter = column[0].column_letter
            for cell in column:
                try:
                    if len(str(cell.value)) > max_length:
                        max_length = len(str(cell.value))
                except:
                    pass
            adjusted_width = min(max_length + 2, 30)
            ws.column_dimensions[column_letter].width = adjusted_width
        
        filename = f"report_{datetime.now().strftime('%Y%m%d_%H%M%S')}.xlsx"
        wb.save(filename)
        
        # Отправка файла
        with open(filename, 'rb') as file:
            await message.answer_document(
                file,
                caption=f"📊 Отчет за {datetime.now().strftime('%d.%m.%Y %H:%M')}"
            )
        
        # Удаление временного файла
        os.remove(filename)
        
    except ImportError:
        await message.answer("❌ Для выгрузки в Excel необходимо установить openpyxl: pip install openpyxl")
    except Exception as e:
        await message.answer(f"❌ Ошибка при создании отчета: {str(e)}")

# ==================== УПРАВЛЕНИЕ АДМИНАМИ ====================
@dp.message_handler(text="👑 Управление админами")
@check_access_decorator(role_required="super_admin")
async def manage_admins(message: types.Message, user_data: dict):
    """Меню управления администраторами"""
    await message.answer(
        "👑 Управление администраторами",
        reply_markup=get_admin_management_keyboard()
    )

@dp.message_handler(text="👑 Добавить админа")
@check_access_decorator(role_required="super_admin")
async def add_admin_start(message: types.Message):
    """Начало добавления администратора"""
    await message.answer(
        "Введите Telegram ID пользователя, которого хотите сделать администратором:",
        reply_markup=get_cancel_keyboard()
    )
    await AdminManagement.entering_telegram_id.set()

@dp.message_handler(state=AdminManagement.entering_telegram_id)
async def add_admin_process(message: types.Message, state: FSMContext):
    """Обработка добавления администратора"""
    if message.text == "❌ Отмена":
        await message.answer("❌ Действие отменено.", reply_markup=get_keyboard_by_role("super_admin"))
        await state.finish()
        return
    
    telegram_id = message.text.strip()
    
    if telegram_id == config.SUPER_ADMIN_ID:
        await message.answer("❌ Этот пользователь уже является супер-админом.")
        await state.finish()
        return
    
    # Получаем или создаем пользователя
    with Session() as session:
        user = session.query(User).filter(User.telegram_id == telegram_id).first()
        
        if not user:
            user = User(
                telegram_id=telegram_id,
                role=UserRole.ADMIN
            )
            session.add(user)
            await message.answer(f"✅ Пользователь {telegram_id} добавлен как администратор.")
        else:
            user.role = UserRole.ADMIN  # Исправлено: user.role вместо user_data['role']
            await message.answer(f"✅ Пользователь {telegram_id} теперь администратор.")
        
        session.commit()
    
    await message.answer("👑 Управление администраторами", reply_markup=get_admin_management_keyboard())
    await state.finish()

@dp.message_handler(text="📋 Список админов")
@check_access_decorator(role_required="super_admin")
async def list_admins(message: types.Message):
    """Показать список администраторов"""
    with Session() as session:
        admins = session.query(User).filter(User.role.in_([UserRole.SUPER_ADMIN, UserRole.ADMIN])).all()
    
    text = "👑 Список администраторов:\n\n"
    for admin in admins:
        role_text = "👑 Супер-Админ" if admin.role == UserRole.SUPER_ADMIN else "👨‍💼 Админ"
        text += f"{role_text}\n"
        text += f"ID: {admin.telegram_id}\n"
        if admin.username:
            text += f"Username: @{admin.username}\n"
        if admin.first_name:
            text += f"Имя: {admin.first_name}\n"
        text += f"Дата регистрации: {admin.created_at.strftime('%d.%m.%Y %H:%M')}\n\n"
    
    await message.answer(text)

# ==================== КОМАНДА /BIND ====================
@dp.message_handler(Command("bind"))
@check_access_decorator(role_required="admin")
async def bind_employee_command(message: types.Message, user_data: dict):
    """Привязка сотрудника к Telegram ID (только для админов)"""
    args = message.text.split()[1:] if len(message.text.split()) > 1 else []
    
    if len(args) != 2:
        await message.answer(
            "📝 Использование: /bind <id_сотрудника> <telegram_id>\n"
            "Пример: /bind 1 123456789\n\n"
            "📋 Список сотрудников:"
        )
        
        with Session() as session:
            employees = session.query(Employee).filter(Employee.is_active == True).all()
            for emp in employees:
                await message.answer(
                    f"ID: {emp.id} | Имя: {emp.name} | Текущий Telegram ID: {emp.telegram_id or 'не привязан'}"
                )
        return
    
    try:
        employee_id = int(args[0])
        telegram_id = args[1]
        
        with Session() as session:
            employee = session.query(Employee).filter(Employee.id == employee_id).first()
            
            if not employee:
                await message.answer("❌ Сотрудник не найден.")
                return
            
            # Проверяем, не привязан ли уже этот Telegram ID к другому сотруднику
            existing = session.query(Employee).filter(
                Employee.telegram_id == telegram_id,
                Employee.id != employee_id
            ).first()
            
            if existing:
                await message.answer(f"❌ Telegram ID {telegram_id} уже привязан к сотруднику {existing.name}.")
                return
            
            employee.telegram_id = telegram_id
            session.commit()
            
            # Обновляем роль пользователя
            user = session.query(User).filter(User.telegram_id == telegram_id).first()
            if user:
                user.role = UserRole.EMPLOYEE
                session.commit()
            
            await message.answer(
                f"✅ Сотрудник {employee.name} привязан к Telegram ID {telegram_id}\n\n"
                f"Теперь сотрудник может зайти в бота и увидеть меню сотрудника."
            )
            
    except ValueError:
        await message.answer("❌ Неверный формат. ID сотрудника должно быть числом.")
    except Exception as e:
        await message.answer(f"❌ Ошибка: {str(e)}")

# ==================== УПРАВЛЕНИЕ ДАННЫМИ ====================
@dp.message_handler(text="🔧 Управление данными")
@check_access_decorator(role_required="admin")
async def manage_data(message: types.Message):
    """Меню управления данными"""
    await message.answer(
        "Выберите действие:",
        reply_markup=get_management_keyboard()
    )

@dp.message_handler(text="👥 Список сотрудников")
@check_access_decorator(role_required="admin")
async def list_employees(message: types.Message):
    """Показать список сотрудников"""
    with Session() as session:
        employees = session.query(Employee).filter(Employee.is_active == True).all()
    
    if not employees:
        await message.answer("❌ Сотрудников пока нет.")
        return
    
    text = "👥 Список сотрудников:\n\n"
    for emp in employees:
        text += f"👤 {emp.name}\n"
        if emp.position:
            text += f"   💼 Должность: {emp.position}\n"
        if emp.hourly_rate and emp.hourly_rate > 0:
            text += f"   💰 Почасовая ставка: {emp.hourly_rate} руб.\n"
        if emp.telegram_id:
            text += f"   🆔 Telegram ID: {emp.telegram_id}\n"
        text += f"   📞 Телефон: {emp.phone or 'не указан'}\n\n"
    
    text += f"Всего сотрудников: {len(employees)}"
    
    await message.answer(text)

@dp.message_handler(text="⚙️ Список операций")
@check_access_decorator(role_required="admin")
async def list_operations(message: types.Message):
    """Показать список операций"""
    with Session() as session:
        operations = session.query(Operation).filter(Operation.is_active == True).all()
    
    if not operations:
        await message.answer("❌ Операций пока нет.")
        return
    
    text = "⚙️ Список операций:\n\n"
    for op in operations:
        text += f"⚙️ {op.name}\n"
        text += f"   💰 Стоимость: {op.cost} руб.\n"
        if op.description:
            text += f"   📝 Описание: {op.description[:50]}...\n" if len(op.description) > 50 else f"   📝 Описание: {op.description}\n"
        text += "\n"
    
    text += f"Всего операций: {len(operations)}"
    
    await message.answer(text)

@dp.message_handler(text="🔄 Сброс данных")
@check_access_decorator(role_required="super_admin")
async def reset_data_button(message: types.Message):
    """Обработчик кнопки сброса данных - показывает меню сброса"""
    keyboard = types.ReplyKeyboardMarkup(resize_keyboard=True, row_width=2)
    keyboard.add(
        types.KeyboardButton("📊 Показать статистику"),
        types.KeyboardButton("🔄 Обнулить балансы"),
        types.KeyboardButton("🗑️ Удалить все операции"),
        types.KeyboardButton("💸 Удалить все выплаты"),
        types.KeyboardButton("🧹 Полный сброс"),
        types.KeyboardButton("❌ Отмена")
    )
    
    await message.answer(
        "🛠️ ИНСТРУМЕНТ ДЛЯ СБРОСА ДАННЫХ\n\n"
        "⚠️ ВНИМАНИЕ: Эти операции ОПАСНЫ и НЕОБРАТИМЫ!\n"
        "Рекомендуется использовать командную строку (reset_data.py)\n\n"
        "Выберите действие:",
        reply_markup=keyboard
    )

# ==================== ПРОФИЛЬ ПОЛЬЗОВАТЕЛЯ ====================
@dp.message_handler(text="👤 Мой профиль")
async def my_profile(message: types.Message):
    """Показать профиль пользователя"""
    telegram_id = str(message.from_user.id)
    
    with Session() as session:
        user = session.query(User).filter(User.telegram_id == telegram_id).first()
        
        if not user:
            await message.answer("❌ Пользователь не найден.")
            return
        
        # Формируем текст профиля
        text = "👤 Ваш профиль:\n\n"
        text += f"🆔 Telegram ID: {user.telegram_id}\n"
        
        if user.username:
            text += f"👤 Username: @{user.username}\n"
        
        if user.first_name:
            text += f"📛 Имя: {user.first_name}\n"
        
        if user.last_name:
            text += f"📛 Фамилия: {user.last_name}\n"
        # ИСПРАВЛЕНО: Безопасное получение роли
        role_str = user.role
        # Если роль - это объект Enum, берем его значение
        if hasattr(role_str, 'value'):
            role_str = role_str.value
        
        role_text = {
            'super_admin': "👑 Супер-Админ",
            'admin': "👨‍💼 Администратор",
            'employee': "👤 Сотрудник"
        }
        
        text += f"🎭 Роль: {role_text.get(role_str, role_str)}\n"
        
        text += f"📅 Дата регистрации: {user.created_at.strftime('%d.%m.%Y %H:%M')}\n"
        
        if user.last_login:
            text += f"🕐 Последний вход: {user.last_login.strftime('%d.%m.%Y %H:%M')}\n\n"
        
        # Если пользователь - сотрудник, показываем информацию о сотруднике
        if user.employee_id:
            employee = session.query(Employee).filter(Employee.id == user.employee_id).first()
            if employee:
                text += "--- Информация о сотруднике ---\n"
                text += f"👤 ФИО: {employee.name}\n"
                if employee.position:
                    text += f"💼 Должность: {employee.position}\n"
                if employee.hourly_rate and employee.hourly_rate > 0:
                    text += f"💰 Почасовая ставка: {employee.hourly_rate} руб.\n"
                
                # Рассчитываем баланс
                balance = calculate_balance(employee.id)
                text += f"📊 Текущий баланс: {balance['balance']:.2f} руб.\n"
        
        await message.answer(text)

# ==================== БАЛАНС СОТРУДНИКА ====================
@dp.message_handler(text="💰 Мой баланс")
@check_access_decorator(role_required="employee")
async def my_balance(message: types.Message, user_data: dict):
    """Показать баланс сотрудника"""
    employee = get_user_employee(str(message.from_user.id))
    
    if not employee:
        await message.answer("❌ Ваш аккаунт не привязан к сотруднику.")
        return
    
    balance = calculate_balance(employee.id)
    
    text = (
        f"💰 Ваш баланс:\n\n"
        f"👤 Сотрудник: {employee.name}\n"
        f"📈 Заработано: {balance['earned']:.2f} руб.\n"
        f"📤 Выплачено: {balance['paid']:.2f} руб.\n"
        f"⚖️ Текущий баланс: {balance['balance']:.2f} руб.\n\n"
        f"📅 Дата расчета: {datetime.now().strftime('%d.%m.%Y %H:%M')}"
    )
    
    await message.answer(text)

# ==================== ОБРАБОТЧИК ОТМЕНЫ И НАЗАД ====================
@dp.message_handler(lambda message: message.text in ["❌ Отмена", "🔙 Назад"], state="*")
async def cancel_or_back(message: types.Message, state: FSMContext):
    """Обработка отмены или возврата"""
    telegram_id = str(message.from_user.id)
    
    # Получаем пользователя через базу данных напрямую
    with Session() as session:
        user = session.query(User).filter(User.telegram_id == telegram_id).first()
        
        if not user:
            # Создаем пользователя, если его нет
            from auth import get_or_create_user
            user_data = await get_or_create_user(
                telegram_id=telegram_id,
                username=message.from_user.username,
                first_name=message.from_user.first_name,
                last_name=message.from_user.last_name
            )
            role = user_data['role']
        else:
            role = user.role.value if isinstance(user.role, UserRole) else user.role if user.role else "employee"
    
    if message.text == "❌ Отмена":
        await message.answer("❌ Действие отменено.")
    else:
        await message.answer("🔙 Возврат в меню.")
    
    await state.finish()
    await message.answer("Выберите действие:", reply_markup=get_keyboard_by_role(role))

# ==================== ОБРАБОТЧИКИ ДЛЯ КНОПОК УДАЛЕНИЯ ====================

@dp.message_handler(text="🗑️ Удалить сотрудника", state=EditEmployeesState.choosing_employee_action)
async def delete_employee_from_menu(message: types.Message, state: FSMContext):
    """Удаление сотрудника из меню"""
    await message.answer(
        "🗑️ Удаление сотрудника:\n\n"
        "📝 Использование: /delete_employee <id_сотрудника>\n"
        "Пример: /delete_employee 1\n\n"
        "⚠️ Внимание: сотрудник будет деактивирован (помечен как неактивный), а не удален из базы.\n\n"
        "📋 Список сотрудников (команда /employees):",
        reply_markup=get_employees_edit_keyboard()
    )
    await EditEmployeesState.choosing_employee_action.set()

@dp.message_handler(text="🗑️ Удалить операцию", state=EditOperationsState.choosing_operation_action)
async def delete_operation_from_menu(message: types.Message, state: FSMContext):
    """Удаление операции из меню"""
    await message.answer(
        "🗑️ Удаление операции:\n\n"
        "📝 Использование: /delete_operation <id_операции>\n"
        "Пример: /delete_operation 1\n\n"
        "⚠️ Внимание: операция будет полностью удалена из базы данных!\n\n"
        "📋 Последние операции (команда /operations):",
        reply_markup=get_operations_edit_keyboard()
    )
    await EditOperationsState.choosing_operation_action.set()

# ==================== КОМАНДА /BIND ====================
@dp.message_handler(Command("bind"))
@check_access_decorator(role_required="admin")
async def bind_employee_command(message: types.Message, user_data: dict):
    """Привязка сотрудника к Telegram ID (только для админов)"""
    args = message.text.split()[1:] if len(message.text.split()) > 1 else []
    
    if len(args) != 2:
        await message.answer(
            "📝 Использование: /bind <id_сотрудника> <telegram_id>\n"
            "Пример: /bind 1 123456789\n\n"
            "📋 Список сотрудников:"
        )
        
        with Session() as session:
            employees = session.query(Employee).filter(Employee.is_active == True).all()
            for emp in employees:
                await message.answer(
                    f"ID: {emp.id} | Имя: {emp.name} | Текущий Telegram ID: {emp.telegram_id or 'не привязан'}"
                )
        return
    
    try:
        employee_id = int(args[0])
        telegram_id = args[1]
        
        with Session() as session:
            employee = session.query(Employee).filter(Employee.id == employee_id).first()
            
            if not employee:
                await message.answer("❌ Сотрудник не найден.")
                return
            
            # Проверяем, не привязан ли уже этот Telegram ID к другому сотруднику
            existing = session.query(Employee).filter(
                Employee.telegram_id == telegram_id,
                Employee.id != employee_id
            ).first()
            
            if existing:
                await message.answer(f"❌ Telegram ID {telegram_id} уже привязан к сотруднику {existing.name}.")
                return
            
            employee.telegram_id = telegram_id
            session.commit()
            
            # Обновляем роль пользователя
            user = session.query(User).filter(User.telegram_id == telegram_id).first()
            if user:
                user.role = UserRole.EMPLOYEE
                session.commit()
            
            await message.answer(
                f"✅ Сотрудник {employee.name} привязан к Telegram ID {telegram_id}\n\n"
                f"Теперь сотрудник может зайти в бота и увидеть меню сотрудника."
            )
            
    except ValueError:
        await message.answer("❌ Неверный формат. ID сотрудника должно быть числом.")
    except Exception as e:
        await message.answer(f"❌ Ошибка: {str(e)}")

# ==================== КОМАНДЫ ДЛЯ ОБНУЛЕНИЯ БАЛАНСОВ ====================

@dp.message_handler(Command("reset"))
@check_access_decorator(role_required="super_admin")
async def reset_data_command(message: types.Message):
    """Команда для сброса данных (только для супер-админа)"""
    keyboard = types.ReplyKeyboardMarkup(resize_keyboard=True, row_width=2)
    keyboard.add(
        types.KeyboardButton("📊 Показать статистику"),
        types.KeyboardButton("🔄 Обнулить балансы"),
        types.KeyboardButton("🗑️ Удалить все операции"),
        types.KeyboardButton("💸 Удалить все выплаты"),
        types.KeyboardButton("🧹 Полный сброс"),
        types.KeyboardButton("❌ Отмена")
    )
    
    await message.answer(
        "🛠️ ИНСТРУМЕНТ ДЛЯ СБРОСА ДАННЫХ\n\n"
        "⚠️ ВНИМАНИЕ: Эти операции ОПАСНЫ и НЕОБРАТИМЫ!\n"
        "Рекомендуется использовать командную строку (reset_data.py)\n\n"
        "Выберите действие:",
        reply_markup=keyboard
    )

@dp.message_handler(text="📊 Показать статистику")
@check_access_decorator(role_required="super_admin")
async def show_statistics_bot(message: types.Message):
    """Показать статистику базы данных"""
    with Session() as session:
        text = "📊 СТАТИСТИКА БАЗЫ ДАННЫХ:\n\n"
        
        # Сотрудники
        total_employees = session.query(Employee).count()
        active_employees = session.query(Employee).filter(Employee.is_active == True).count()
        text += f"👥 Сотрудники: {total_employees} (активных: {active_employees})\n"
        
        # Операции
        total_operations = session.query(Operation).count()
        text += f"⚙️ Типов операций: {total_operations}\n"
        
        # Записи операций
        total_logs = session.query(OperationLog).count()
        today = datetime.now().date()
        today_logs = session.query(OperationLog).filter(OperationLog.work_date == today).count()
        text += f"📝 Записей операций: {total_logs} (сегодня: {today_logs})\n"
        
        # Выплаты
        total_payments = session.query(Payment).count()
        text += f"💰 Выплат: {total_payments}\n\n"
        
        # Размер базы данных
        import os
        if os.path.exists("salary_bot.db"):
            size = os.path.getsize("salary_bot.db") / 1024 / 1024
            text += f"💾 Размер базы данных: {size:.2f} MB\n"
        
        await message.answer(text, reply_markup=get_keyboard_by_role("super_admin"))

@dp.message_handler(text="🔄 Обнулить балансы")
@check_access_decorator(role_required="super_admin")
async def reset_balances_bot(message: types.Message, state: FSMContext):
    """Обнулить балансы (подтверждение)"""
    with Session() as session:
        total_logs = session.query(OperationLog).count()
        total_payments = session.query(Payment).count()
    
    await state.update_data(action="reset_balances")
    
    keyboard = types.ReplyKeyboardMarkup(resize_keyboard=True, row_width=2)
    keyboard.add(
        types.KeyboardButton("✅ Да, обнулить всё"),
        types.KeyboardButton("❌ Нет, отменить")
    )
    
    await message.answer(
        f"⚠️ ВНИМАНИЕ! Вы собираетесь обнулить ВСЕ балансы!\n\n"
        f"📝 Будут удалены:\n"
        f"   • Операций: {total_logs} записей\n"
        f"   • Выплат: {total_payments} записей\n\n"
        f"❗ Это действие НЕОБРАТИМО!\n"
        f"Вы уверены, что хотите продолжить?",
        reply_markup=keyboard
    )
    await state.set_state("confirming_reset")

@dp.message_handler(text="🗑️ Удалить все операции")
@check_access_decorator(role_required="super_admin")
async def delete_all_operations_bot(message: types.Message, state: FSMContext):
    """Удалить все операции (подтверждение)"""
    with Session() as session:
        total_logs = session.query(OperationLog).count()
    
    await state.update_data(action="delete_operations")
    
    keyboard = types.ReplyKeyboardMarkup(resize_keyboard=True, row_width=2)
    keyboard.add(
        types.KeyboardButton("✅ Да, удалить всё"),
        types.KeyboardButton("❌ Нет, отменить")
    )
    
    await message.answer(
        f"⚠️ ВНИМАНИЕ! Вы собираетесь удалить ВСЕ операции!\n\n"
        f"📝 Будут удалены: {total_logs} записей о работе\n\n"
        f"❗ Это действие НЕОБРАТИМО!\n"
        f"Вы уверены, что хотите продолжить?",
        reply_markup=keyboard
    )
    await state.set_state("confirming_reset")

@dp.message_handler(text="💸 Удалить все выплаты")
@check_access_decorator(role_required="super_admin")
async def delete_all_payments_bot(message: types.Message, state: FSMContext):
    """Удалить все выплаты (подтверждение)"""
    with Session() as session:
        total_payments = session.query(Payment).count()
    
    await state.update_data(action="delete_payments")
    
    keyboard = types.ReplyKeyboardMarkup(resize_keyboard=True, row_width=2)
    keyboard.add(
        types.KeyboardButton("✅ Да, удалить всё"),
        types.KeyboardButton("❌ Нет, отменить")
    )
    
    await message.answer(
        f"⚠️ ВНИМАНИЕ! Вы собираетесь удалить ВСЕ выплаты!\n\n"
        f"💰 Будут удалены: {total_payments} записей о выплатах\n\n"
        f"❗ Это действие НЕОБРАТИМО!\n"
        f"Вы уверены, что хотите продолжить?",
        reply_markup=keyboard
    )
    await state.set_state("confirming_reset")

@dp.message_handler(text="🧹 Полный сброс")
@check_access_decorator(role_required="super_admin")
async def full_reset_bot(message: types.Message, state: FSMContext):
    """Полный сброс (подтверждение)"""
    await state.update_data(action="full_reset")
    
    keyboard = types.ReplyKeyboardMarkup(resize_keyboard=True, row_width=2)
    keyboard.add(
        types.KeyboardButton("✅ Да, сбросить всё"),
        types.KeyboardButton("❌ Нет, отменить")
    )
    
    await message.answer(
        "⚠️ ⚠️ ⚠️ КРИТИЧЕСКОЕ ВНИМАНИЕ! ⚠️ ⚠️ ⚠️\n\n"
        "Вы собираетесь выполнить ПОЛНЫЙ СБРОС!\n\n"
        "📝 Будут удалены:\n"
        "   • Все операции\n"
        "   • Все выплаты\n"
        "   • Все сводки\n"
        "   • Привязки Telegram ID\n"
        "   • Роли пользователей (кроме супер-админа)\n\n"
        "✅ Сохранятся:\n"
        "   • Сотрудники\n"
        "   • Типы операций\n"
        "   • Пользователи\n\n"
        "❗ Это действие НЕОБРАТИМО!\n"
        "Вы уверены, что хотите продолжить?",
        reply_markup=keyboard
    )
    await state.set_state("confirming_reset")

@dp.message_handler(state="confirming_reset")
async def confirm_reset_action(message: types.Message, state: FSMContext):
    """Подтверждение сброса данных"""
    if message.text == "❌ Нет, отменить":
        await message.answer("❌ Действие отменено.", reply_markup=get_keyboard_by_role("super_admin"))
        await state.finish()
        return
    
    data = await state.get_data()
    action = data.get('action')
    
    try:
        if action == "reset_balances":
            with Session() as session:
                operations_deleted = session.query(OperationLog).delete()
                payments_deleted = session.query(Payment).delete()
                summaries_deleted = session.query(DailySummary).delete()
                session.commit()
            
            await message.answer(
                f"✅ Балансы обнулены!\n\n"
                f"📝 Удалено:\n"
                f"   • Операций: {operations_deleted}\n"
                f"   • Выплат: {payments_deleted}\n"
                f"   • Сводок: {summaries_deleted}\n\n"
                f"💰 Все балансы равны 0 руб.",
                reply_markup=get_keyboard_by_role("super_admin")
            )
        
        elif action == "delete_operations":
            with Session() as session:
                operations_deleted = session.query(OperationLog).delete()
                summaries_deleted = session.query(DailySummary).delete()
                session.commit()
            
            await message.answer(
                f"✅ Все операции удалены!\n\n"
                f"📝 Удалено:\n"
                f"   • Операций: {operations_deleted}\n"
                f"   • Сводок: {summaries_deleted}\n\n"
                f"📝 История работ очищена.",
                reply_markup=get_keyboard_by_role("super_admin")
            )
        
        elif action == "delete_payments":
            with Session() as session:
                payments_deleted = session.query(Payment).delete()
                session.commit()
            
            await message.answer(
                f"✅ Все выплаты удалены!\n\n"
                f"💰 Удалено: {payments_deleted} выплат\n\n"
                f"💰 История выплат очищена.",
                reply_markup=get_keyboard_by_role("super_admin")
            )
        
        elif action == "full_reset":
            from config import SUPER_ADMIN_ID
            
            with Session() as session:
                # Удаляем все данные
                operations_deleted = session.query(OperationLog).delete()
                payments_deleted = session.query(Payment).delete()
                summaries_deleted = session.query(DailySummary).delete()
                
                # Сбрасываем telegram_id у сотрудников
                employees_reset = session.query(Employee).update({"telegram_id": None})
                
                # Сбрасываем роли пользователей (кроме супер-админа)
                users_reset = session.query(User).filter(User.telegram_id != SUPER_ADMIN_ID).update({
                    "role": "employee",
                    "employee_id": None
                })
                
                session.commit()
            
            await message.answer(
                f"✅ Полный сброс выполнен!\n\n"
                f"📝 Удалено:\n"
                f"   • Операций: {operations_deleted}\n"
                f"   • Выплат: {payments_deleted}\n"
                f"   • Сводок: {summaries_deleted}\n\n"
                f"🔄 Сброшено:\n"
                f"   • Привязки сотрудников: {employees_reset}\n"
                f"   • Роли пользователей: {users_reset}\n\n"
                f"🎯 База данных очищена!",
                reply_markup=get_keyboard_by_role("super_admin")
            )
    
    except Exception as e:
        await message.answer(f"❌ Ошибка при выполнении: {str(e)}", reply_markup=get_keyboard_by_role("super_admin"))
    
    await state.finish()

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
    print("⚙️ Редактирование: супер-админ может редактировать все записи")
    print("=" * 60)
    print(f"👑 Супер-админ ID: {config.SUPER_ADMIN_ID}")
    print("=" * 60)
    
    try:
        executor.start_polling(dp, skip_updates=True)
    except Exception as e:
        logger.error(f"Ошибка запуска бота: {e}")
        print(f"❌ Ошибка запуска бота: {e}")