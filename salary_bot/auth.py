import logging
from datetime import datetime
from database import Session, User, Employee
from config import SUPER_ADMIN_ID

logger = logging.getLogger(__name__)

# Определяем UserRole здесь, так как в database.py это теперь класс
class UserRole:
    SUPER_ADMIN = 'super_admin'
    ADMIN = 'admin'
    EMPLOYEE = 'employee'

def get_user_data(telegram_id):
    """Получить данные пользователя (безопасно, для использования вне сессии)"""
    with Session() as session:
        user = session.query(User).filter(User.telegram_id == str(telegram_id)).first()
        
        if user:
            # Возвращаем словарь с данными пользователя
            return {
                'id': user.id,
                'telegram_id': user.telegram_id,
                'username': user.username,
                'first_name': user.first_name,
                'last_name': user.last_name,
                'role': user.role,
                'employee_id': user.employee_id,
                'created_at': user.created_at,
                'last_login': user.last_login
            }
        return None

async def get_or_create_user(telegram_id, username=None, first_name=None, last_name=None):
    """Получить или создать пользователя (возвращает словарь)"""
    with Session() as session:
        user = session.query(User).filter(User.telegram_id == str(telegram_id)).first()
        
        if not user:
            # Проверяем, является ли пользователь супер-админом
            role = UserRole.SUPER_ADMIN if str(telegram_id) == SUPER_ADMIN_ID else UserRole.EMPLOYEE
            
            # Создаем нового пользователя
            user = User(
                telegram_id=str(telegram_id),
                username=username,
                first_name=first_name,
                last_name=last_name,
                role=role,
                last_login=datetime.now()
            )
            
            session.add(user)
            session.commit()
            session.refresh(user)  # ← Только здесь, для получения ID нового пользователя
            logger.info(f"Создан новый пользователь: {telegram_id} с ролью {role}")
        else:
            # Обновляем время последнего входа
            user.last_login = datetime.now()
            session.commit()
        
        # Создаем словарь с данными ДО закрытия сессии
        user_dict = {
            'id': user.id,
            'telegram_id': user.telegram_id,
            'username': user.username,
            'first_name': user.first_name,
            'last_name': user.last_name,
            'role': user.role,
            'employee_id': user.employee_id,
            'created_at': user.created_at,
            'last_login': user.last_login
        }
        
        return user_dict

def get_user_role(telegram_id):
    """Получить роль пользователя"""
    user_data = get_user_data(telegram_id)
    return user_data['role'] if user_data else None

def is_super_admin(telegram_id):
    """Проверка, является ли супер-админом"""
    user_data = get_user_data(telegram_id)
    return user_data and user_data['role'] == UserRole.SUPER_ADMIN

def is_admin(telegram_id):
    """Проверка, является ли администратором"""
    user_data = get_user_data(telegram_id)
    return user_data and user_data['role'] in [UserRole.SUPER_ADMIN, UserRole.ADMIN]

def is_employee(telegram_id):
    """Проверка, является ли сотрудником"""
    user_data = get_user_data(telegram_id)
    return user_data and user_data['role'] == UserRole.EMPLOYEE

def get_user_employee(telegram_id):
    """Получить сотрудника по Telegram ID"""
    with Session() as session:
        employee = session.query(Employee).filter(
            Employee.telegram_id == str(telegram_id),
            Employee.is_active == True
        ).first()
        return employee

async def set_user_role(telegram_id, role):
    """Установить роль пользователю"""
    with Session() as session:
        user = session.query(User).filter(User.telegram_id == str(telegram_id)).first()
        if user:
            user.role = role
            session.commit()
            return True
        return False

async def link_employee_to_user(telegram_id, employee_id):
    """Привязать сотрудника к пользователю"""
    with Session() as session:
        user = session.query(User).filter(User.telegram_id == str(telegram_id)).first()
        employee = session.query(Employee).filter(Employee.id == employee_id).first()
        
        if user and employee:
            user.employee_id = employee_id
            employee.telegram_id = str(telegram_id)
            session.commit()
            return True
        return False

def can_edit_operation(user_data, operation_log):
    """Проверяет, может ли пользователь редактировать операцию"""
    if not user_data:
        return False
    
    # Супер-админ может редактировать все
    if user_data['role'] == UserRole.SUPER_ADMIN:
        return True
    
    # Админ может редактировать операции, которые он создал
    if user_data['role'] == UserRole.ADMIN and operation_log.created_by == user_data['id']:
        return True
    
    # Сотрудник может редактировать только свои операции
    if user_data['role'] == UserRole.EMPLOYEE and user_data.get('employee_id') == operation_log.employee_id:
        return True
    
    return False

def can_delete_operation(user_data, operation_log):
    """Проверяет, может ли пользователь удалить операцию"""
    if not user_data:
        return False
    
    # Супер-админ может удалять все
    if user_data['role'] == UserRole.SUPER_ADMIN:
        return True
    
    # Админ может удалять операции, которые он создал
    if user_data['role'] == UserRole.ADMIN and operation_log.created_by == user_data['id']:
        return True
    
    return False