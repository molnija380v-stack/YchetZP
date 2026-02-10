#!/usr/bin/env python3
import sys
import os
import time
sys.path.append(os.path.dirname(os.path.abspath(__file__)))

from database import Session, User, UserRole, Employee, Operation
from config import SUPER_ADMIN_ID
from datetime import datetime

def init_system():
    """Инициализация системы"""
    print("🔧 Инициализация системы...")
    
    # Предупреждение об удалении данных
    print("⚠️  ВНИМАНИЕ: Этот скрипт создаст начальные данные.")
    print("   Если вы хотите сохранить существующие данные, прервите выполнение скрипта в течение 5 секунд.")
    print("   Ожидание 5 секунд...")
    time.sleep(5)
    
    with Session() as session:
        # Проверяем, есть ли супер-админ
        super_admin = session.query(User).filter(User.telegram_id == SUPER_ADMIN_ID).first()
        
        if not super_admin:
            # Создаем супер-админа
            super_admin = User(
                telegram_id=SUPER_ADMIN_ID,
                role=UserRole.SUPER_ADMIN,
                created_at=datetime.now()
            )
            session.add(super_admin)
            print(f"✅ Создан супер-админ с ID: {SUPER_ADMIN_ID}")
        
        # Проверяем, есть ли тестовые данные сотрудников
        if session.query(Employee).count() == 0:
            # Добавляем тестовых сотрудников
            employees = [
                {
                    "name": "Иванов Иван Иванович",
                    "position": "Монтажник",
                    "hourly_rate": 500,
                    "phone": "+79001234567",
                    "is_active": True
                },
                {
                    "name": "Петров Петр Петрович",
                    "position": "Маляр",
                    "hourly_rate": 450,
                    "phone": "+79007654321",
                    "is_active": True
                },
                {
                    "name": "Сидорова Анна Сергеевна",
                    "position": "Упаковщик",
                    "hourly_rate": 400,
                    "phone": "+79009876543",
                    "is_active": True
                }
            ]
            
            for emp_data in employees:
                employee = Employee(
                    name=emp_data["name"],
                    position=emp_data["position"],
                    hourly_rate=emp_data["hourly_rate"],
                    phone=emp_data["phone"],
                    is_active=emp_data["is_active"]
                )
                session.add(employee)
            
            print("✅ Добавлены тестовые сотрудники")
        
        # Проверяем, есть ли тестовые операции
        if session.query(Operation).count() == 0:
            # Добавляем тестовые операции
            operations = [
                {"name": "Монтаж стен", "cost": 1200, "is_active": True},
                {"name": "Покраска стен", "cost": 800, "is_active": True},
                {"name": "Укладка плитки", "cost": 1500, "is_active": True},
                {"name": "Установка окон", "cost": 2000, "is_active": True},
                {"name": "Упаковка материалов", "cost": 300, "is_active": True},
                {"name": "Доставка", "cost": 1000, "is_active": True},
                {"name": "Замер", "cost": 600, "is_active": True}
            ]
            
            for op_data in operations:
                operation = Operation(
                    name=op_data["name"],
                    cost=op_data["cost"],
                    is_active=op_data["is_active"]
                )
                session.add(operation)
            
            print("✅ Добавлены тестовые операции")
        
        session.commit()
        
        print("\n" + "="*50)
        print("✅ Система инициализирована успешно!")
        print("="*50)
        print(f"👑 Супер-админ: {SUPER_ADMIN_ID}")
        print(f"👥 Сотрудников: {session.query(Employee).count()}")
        print(f"⚙️ Операций: {session.query(Operation).count()}")
        print("="*50)
        print("\n🚀 Запустите бота командой: python bot.py")

if __name__ == "__main__":
    init_system()