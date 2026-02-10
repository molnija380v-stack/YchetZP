import os
from datetime import datetime
from sqlalchemy import create_engine, Column, Integer, String, Float, Boolean, Text, DateTime, ForeignKey
from sqlalchemy.ext.declarative import declarative_base
from sqlalchemy.orm import sessionmaker, relationship
from sqlalchemy.pool import StaticPool

# Создаем базовый класс
Base = declarative_base()

# ==================== МОДЕЛИ БАЗЫ ДАННЫХ ====================

# Добавим Enum для ролей пользователей
class UserRole:
    SUPER_ADMIN = 'super_admin'
    ADMIN = 'admin'
    EMPLOYEE = 'employee'

class OperationCategory(Base):
    """Категории операций"""
    __tablename__ = 'operation_categories'
    
    id = Column(Integer, primary_key=True)
    name = Column(String(100), nullable=False)
    description = Column(Text, nullable=True)
    is_active = Column(Boolean, default=True)
    created_at = Column(DateTime, default=datetime.now)
    updated_at = Column(DateTime, default=datetime.now, onupdate=datetime.now)
    
    # Отношения
    operations = relationship("Operation", back_populates="category")
    
    def __repr__(self):
        return f"<OperationCategory(id={self.id}, name='{self.name}')>"

class Operation(Base):
    """Типы операций (работ)"""
    __tablename__ = 'operations'
    
    id = Column(Integer, primary_key=True)
    name = Column(String(100), nullable=False)
    cost = Column(Float, nullable=False)
    description = Column(Text, nullable=True)
    category_id = Column(Integer, ForeignKey('operation_categories.id'), nullable=True)
    is_active = Column(Boolean, default=True)
    created_at = Column(DateTime, default=datetime.now)
    updated_at = Column(DateTime, default=datetime.now, onupdate=datetime.now)
    
    # Отношения
    logs = relationship("OperationLog", back_populates="operation")
    category = relationship("OperationCategory", back_populates="operations")
    
    def __repr__(self):
        return f"<Operation(id={self.id}, name='{self.name}', cost={self.cost})>"

class Employee(Base):
    """Сотрудники"""
    __tablename__ = 'employees'
    
    id = Column(Integer, primary_key=True)
    name = Column(String(100), nullable=False)
    position = Column(String(100), nullable=True)
    hourly_rate = Column(Float, default=0)
    telegram_id = Column(String(50), nullable=True, unique=True)
    phone = Column(String(20), nullable=True)
    is_active = Column(Boolean, default=True)
    created_at = Column(DateTime, default=datetime.now)
    updated_at = Column(DateTime, default=datetime.now, onupdate=datetime.now)
    
    # Отношения
    logs = relationship("OperationLog", back_populates="employee")
    payments = relationship("Payment", back_populates="employee")
    summaries = relationship("DailySummary", back_populates="employee")
    
    def __repr__(self):
        return f"<Employee(id={self.id}, name='{self.name}')>"

class User(Base):
    """Пользователи Telegram"""
    __tablename__ = 'users'
    
    id = Column(Integer, primary_key=True)
    telegram_id = Column(String(50), nullable=False, unique=True)
    username = Column(String(100), nullable=True)
    first_name = Column(String(100), nullable=True)
    last_name = Column(String(100), nullable=True)
    role = Column(String(20), default=UserRole.EMPLOYEE)  # super_admin, admin, employee
    employee_id = Column(Integer, ForeignKey('employees.id'), nullable=True)
    created_at = Column(DateTime, default=datetime.now)
    last_login = Column(DateTime, nullable=True)
    
    # Отношения
    employee = relationship("Employee", foreign_keys=[employee_id])
    payments = relationship("Payment", back_populates="user")
    
    def __repr__(self):
        return f"<User(id={self.id}, telegram_id='{self.telegram_id}', role='{self.role}')>"

class OperationStatus:
    """Статусы операций"""
    PENDING = 'pending'
    APPROVED = 'approved'
    REJECTED = 'rejected'

class OperationLog(Base):
    """Лог операций (выполненные работы)"""
    __tablename__ = 'operations_log'
    
    id = Column(Integer, primary_key=True)
    employee_id = Column(Integer, ForeignKey('employees.id'), nullable=False)
    operation_id = Column(Integer, ForeignKey('operations.id'), nullable=True)
    quantity = Column(Float, nullable=False, default=0)
    work_date = Column(DateTime, nullable=False)
    date = Column(DateTime, default=datetime.now)
    confirmed = Column(Boolean, default=False)
    is_hourly = Column(Boolean, default=False)
    hourly_hours = Column(Float, nullable=True)
    status = Column(String(20), default=OperationStatus.PENDING)
    created_by = Column(Integer, nullable=True)  # Кто создал запись (user_id)
    
    # Отношения
    employee = relationship("Employee", back_populates="logs")
    operation = relationship("Operation", back_populates="logs")
    
    def __repr__(self):
        return f"<OperationLog(id={self.id}, employee_id={self.employee_id}, operation_id={self.operation_id})>"

class Payment(Base):
    """Выплаты сотрудникам"""
    __tablename__ = 'payments'
    
    id = Column(Integer, primary_key=True)
    employee_id = Column(Integer, ForeignKey('employees.id'), nullable=False)
    user_id = Column(Integer, ForeignKey('users.id'), nullable=False)  # Кто сделал выплату
    amount = Column(Float, nullable=False)
    date = Column(DateTime, default=datetime.now)
    comment = Column(Text, nullable=True)
    payment_method = Column(String(50), nullable=True)
    
    # Отношения
    employee = relationship("Employee", back_populates="payments")
    user = relationship("User", back_populates="payments")
    
    def __repr__(self):
        return f"<Payment(id={self.id}, employee_id={self.employee_id}, amount={self.amount})>"

class DailySummary(Base):
    """Ежедневные сводки"""
    __tablename__ = 'daily_summaries'
    
    id = Column(Integer, primary_key=True)
    employee_id = Column(Integer, ForeignKey('employees.id'), nullable=False)
    date = Column(DateTime, nullable=False)
    total_amount = Column(Float, default=0)
    total_operations = Column(Integer, default=0)
    hourly_hours = Column(Float, default=0)
    hourly_amount = Column(Float, default=0)
    operations_json = Column(Text, nullable=True)  # JSON с операциями за день
    created_at = Column(DateTime, default=datetime.now)
    updated_at = Column(DateTime, default=datetime.now, onupdate=datetime.now)
    
    # Отношения
    employee = relationship("Employee", back_populates="summaries")
    
    def __repr__(self):
        return f"<DailySummary(id={self.id}, employee_id={self.employee_id}, date='{self.date}')>"

# ==================== НАСТРОЙКА СЕССИИ ====================

def get_db_path():
    """Получает путь к файлу базы данных"""
    if os.name == 'nt':  # Windows
        return 'salary_bot.db'
    else:  # Linux/Mac
        return os.path.join(os.path.dirname(os.path.abspath(__file__)), 'salary_bot.db')

db_path = get_db_path()

# Создаем движок SQLite
engine = create_engine(
    f'sqlite:///{db_path}',
    connect_args={'check_same_thread': False} if 'sqlite' in db_path else {},
    poolclass=StaticPool
)

# Создаем таблицы, если их нет
Base.metadata.create_all(bind=engine)

# Создаем фабрику сессий
Session = sessionmaker(bind=engine)

# ==================== ВСПОМОГАТЕЛЬНЫЕ ФУНКЦИИ ====================

def init_db():
    """Инициализация базы данных"""
    try:
        Base.metadata.create_all(bind=engine)
        print(f"✅ База данных инициализирована: {db_path}")
        
        # Создаем супер-админа, если его нет
        from config import SUPER_ADMIN_ID
        
        with Session() as session:
            super_admin = session.query(User).filter(User.telegram_id == SUPER_ADMIN_ID).first()
            
            if not super_admin:
                super_admin = User(
                    telegram_id=SUPER_ADMIN_ID,
                    username='super_admin',
                    first_name='Супер',
                    last_name='Админ',
                    role=UserRole.SUPER_ADMIN
                )
                session.add(super_admin)
                session.commit()
                print(f"✅ Супер-админ создан: {SUPER_ADMIN_ID}")
            
            # Создаем дефолтную категорию, если категорий нет
            categories = session.query(OperationCategory).count()
            if categories == 0:
                default_category = OperationCategory(
                    name="Общие",
                    description="Общие операции"
                )
                session.add(default_category)
                session.commit()
                print("✅ Создана дефолтная категория 'Общие'")
        
        return True
    except Exception as e:
        print(f"❌ Ошибка инициализации БД: {e}")
        return False

def reset_db():
    """Полный сброс базы данных (только для разработки!)"""
    try:
        Base.metadata.drop_all(bind=engine)
        Base.metadata.create_all(bind=engine)
        print(f"✅ База данных сброшена: {db_path}")
        return True
    except Exception as e:
        print(f"❌ Ошибка сброса БД: {e}")
        return False

# Инициализируем базу данных при импорте
if __name__ != "__main__":
    init_db()