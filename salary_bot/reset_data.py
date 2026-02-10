#!/usr/bin/env python3
"""
Скрипт для сброса данных:
- Обнуление балансов (удаление операций и выплат)
- Очистка истории
- Сброс тестовых данных
"""
import sys
import os
from datetime import datetime
import sqlite3
from database import Session, Employee, Operation, OperationLog, Payment, DailySummary, User

def show_warning():
    """Показывает предупреждение"""
    print("=" * 60)
    print("⚠️  ⚠️  ⚠️  ВНИМАНИЕ! ⚠️  ⚠️  ⚠️")
    print("=" * 60)
    print("Вы собираетесь выполнить ОПАСНЫЕ операции с базой данных!")
    print("Все изменения НЕОБРАТИМЫ!")
    print("=" * 60)
    
    print("\nВыберите действие:")
    print("1. 📊 Показать текущую статистику")
    print("2. 🔄 Обнулить балансы (удалить операции и выплаты)")
    print("3. 🗑️  Удалить ВСЕ операции (история работ)")
    print("4. 💸 Удалить ВСЕ выплаты")
    print("5. 🧹 Полный сброс (удалить ВСЕ данные, кроме сотрудников и операций)")
    print("6. 🚀 Восстановить тестовые данные")
    print("7. ❌ Выход")
    print("=" * 60)

def show_statistics():
    """Показать статистику базы данных"""
    with Session() as session:
        print("\n📊 СТАТИСТИКА БАЗЫ ДАННЫХ:")
        print("=" * 40)
        
        # Сотрудники
        total_employees = session.query(Employee).count()
        active_employees = session.query(Employee).filter(Employee.is_active == True).count()
        print(f"👥 Сотрудники: {total_employees} (активных: {active_employees})")
        
        # Операции
        total_operations = session.query(Operation).count()
        print(f"⚙️  Типов операций: {total_operations}")
        
        # Записи операций
        total_logs = session.query(OperationLog).count()
        today = datetime.now().date()
        today_logs = session.query(OperationLog).filter(OperationLog.work_date == today).count()
        print(f"📝 Записей операций: {total_logs} (сегодня: {today_logs})")
        
        # Выплаты
        total_payments = session.query(Payment).count()
        total_payments_amount = session.query(Payment.amount).all()
        if total_payments_amount:
            total_amount = sum([float(amount[0]) for amount in total_payments_amount])
            print(f"💰 Выплат: {total_payments} на сумму: {total_amount:.2f} руб.")
        else:
            print(f"💰 Выплат: {total_payments}")
        
        # Пользователи
        total_users = session.query(User).count()
        admins = session.query(User).filter(User.role.in_(['super_admin', 'admin'])).count()
        employees = session.query(User).filter(User.role == 'employee').count()
        print(f"👤 Пользователей: {total_users} (админов: {admins}, сотрудников: {employees})")
        
        print("=" * 40)
        
        # Балансы сотрудников
        print("\n💰 БАЛАНСЫ СОТРУДНИКОВ:")
        print("=" * 40)
        employees = session.query(Employee).filter(Employee.is_active == True).all()
        
        if not employees:
            print("❌ Нет активных сотрудников")
        else:
            for emp in employees:
                # Рассчитываем баланс
                earned_query = session.query(
                    func.sum(
                        func.coalesce(OperationLog.quantity * Operation.cost, 0) +
                        func.coalesce(OperationLog.hourly_hours * Employee.hourly_rate, 0)
                    )
                ).outerjoin(Operation, OperationLog.operation_id == Operation.id)\
                 .join(Employee, OperationLog.employee_id == Employee.id)\
                 .filter(OperationLog.employee_id == emp.id)\
                 .filter(OperationLog.confirmed == 1)
                
                earned = earned_query.scalar() or 0
                
                paid_query = session.query(func.sum(Payment.amount)).filter(Payment.employee_id == emp.id)
                paid = paid_query.scalar() or 0
                
                balance = float(earned - paid)
                
                print(f"👤 {emp.name[:20]:<20} | Баланс: {balance:>10.2f} руб.")
        
        print("=" * 40)

def reset_balances():
    """Обнулить балансы (удалить операции и выплаты)"""
    print("\n🔄 ОБНУЛЕНИЕ БАЛАНСОВ")
    print("=" * 40)
    print("Это действие удалит ВСЕ операции и выплаты.")
    print("Сотрудники и типы операций останутся.")
    
    confirm = input("\n❓ Вы уверены? (да/НЕТ): ")
    if confirm.lower() != 'да':
        print("❌ Операция отменена")
        return
    
    with Session() as session:
        try:
            # Удаляем все операции
            operations_deleted = session.query(OperationLog).delete()
            
            # Удаляем все выплаты
            payments_deleted = session.query(Payment).delete()
            
            # Удаляем ежедневные сводки
            summaries_deleted = session.query(DailySummary).delete()
            
            session.commit()
            
            print(f"✅ Успешно удалено:")
            print(f"   📝 Операций: {operations_deleted}")
            print(f"   💸 Выплат: {payments_deleted}")
            print(f"   📊 Сводок: {summaries_deleted}")
            print(f"\n💰 Все балансы обнулены!")
            
        except Exception as e:
            session.rollback()
            print(f"❌ Ошибка: {e}")

def delete_all_operations():
    """Удалить все операции"""
    print("\n🗑️  УДАЛЕНИЕ ВСЕХ ОПЕРАЦИЙ")
    print("=" * 40)
    print("Это действие удалит ВСЕ записи о выполненной работе.")
    print("Выплаты останутся.")
    
    confirm = input("\n❓ Вы уверены? (да/НЕТ): ")
    if confirm.lower() != 'да':
        print("❌ Операция отменена")
        return
    
    with Session() as session:
        try:
            # Удаляем все операции
            operations_deleted = session.query(OperationLog).delete()
            
            # Удаляем ежедневные сводки
            summaries_deleted = session.query(DailySummary).delete()
            
            session.commit()
            
            print(f"✅ Успешно удалено:")
            print(f"   📝 Операций: {operations_deleted}")
            print(f"   📊 Сводок: {summaries_deleted}")
            print(f"\n📝 Вся история работ очищена!")
            
        except Exception as e:
            session.rollback()
            print(f"❌ Ошибка: {e}")

def delete_all_payments():
    """Удалить все выплаты"""
    print("\n💸 УДАЛЕНИЕ ВСЕХ ВЫПЛАТ")
    print("=" * 40)
    print("Это действие удалит ВСЕ записи о выплатах зарплаты.")
    print("Операции останутся.")
    
    confirm = input("\n❓ Вы уверены? (да/НЕТ): ")
    if confirm.lower() != 'да':
        print("❌ Операция отменена")
        return
    
    with Session() as session:
        try:
            # Удаляем все выплаты
            payments_deleted = session.query(Payment).delete()
            
            session.commit()
            
            print(f"✅ Успешно удалено:")
            print(f"   💸 Выплат: {payments_deleted}")
            print(f"\n💰 Вся история выплат очищена!")
            
        except Exception as e:
            session.rollback()
            print(f"❌ Ошибка: {e}")

def full_reset():
    """Полный сброс данных"""
    print("\n🧹 ПОЛНЫЙ СБРОС ДАННЫХ")
    print("=" * 40)
    print("Это действие удалит ВСЕ данные, кроме:")
    print("  - Сотрудников")
    print("  - Типов операций")
    print("  - Пользователей")
    print("  - Настроек")
    
    confirm = input("\n❓ Вы абсолютно уверены? (да/НЕТ): ")
    if confirm.lower() != 'да':
        print("❌ Операция отменена")
        return
    
    with Session() as session:
        try:
            # Удаляем все операции
            operations_deleted = session.query(OperationLog).delete()
            
            # Удаляем все выплаты
            payments_deleted = session.query(Payment).delete()
            
            # Удаляем ежедневные сводки
            summaries_deleted = session.query(DailySummary).delete()
            
            # Сбрасываем telegram_id у сотрудников
            employees_reset = session.query(Employee).update({"telegram_id": None})
            
            # Сбрасываем роли пользователей (кроме супер-админа)
            from config import SUPER_ADMIN_ID
            users_reset = session.query(User).filter(User.telegram_id != SUPER_ADMIN_ID).update({
                "role": "employee",
                "employee_id": None
            })
            
            session.commit()
            
            print(f"✅ Успешно выполнено:")
            print(f"   📝 Удалено операций: {operations_deleted}")
            print(f"   💸 Удалено выплат: {payments_deleted}")
            print(f"   📊 Удалено сводок: {summaries_deleted}")
            print(f"   👥 Сброшено сотрудников: {employees_reset}")
            print(f"   👤 Сброшено пользователей: {users_reset}")
            print(f"\n🎯 База данных полностью очищена!")
            print("   Сотрудники и типы операций сохранены.")
            
        except Exception as e:
            session.rollback()
            print(f"❌ Ошибка: {e}")

def restore_test_data():
    """Восстановить тестовые данные"""
    print("\n🚀 ВОССТАНОВЛЕНИЕ ТЕСТОВЫХ ДАННЫХ")
    print("=" * 40)
    print("Это действие добавит тестовых сотрудников и операций.")
    print("Существующие данные НЕ будут удалены.")
    
    confirm = input("\n❓ Вы уверены? (да/НЕТ): ")
    if confirm.lower() != 'да':
        print("❌ Операция отменена")
        return
    
    # Импортируем функцию из add_test_data.py
    from add_test_data import add_test_data
    
    try:
        add_test_data()
        print("✅ Тестовые данные успешно добавлены!")
        
    except Exception as e:
        print(f"❌ Ошибка: {e}")

def add_test_data():
    """Функция для добавления тестовых данных (используется в restore_test_data)"""
    from database import Session, Employee, Operation
    from datetime import datetime
    
    with Session() as session:
        # Добавляем тестовых сотрудников, если их нет
        if session.query(Employee).filter(Employee.name == "Иванов Иван").count() == 0:
            emp1 = Employee(name="Иванов Иван", hourly_rate=500.0, position="Сборщик", is_active=True)
            session.add(emp1)
        
        if session.query(Employee).filter(Employee.name == "Петров Петр").count() == 0:
            emp2 = Employee(name="Петров Петр", hourly_rate=450.0, position="Маляр", is_active=True)
            session.add(emp2)
        
        # Добавляем тестовые операции, если их нет
        if session.query(Operation).filter(Operation.name == "Сборка изделия").count() == 0:
            op1 = Operation(name="Сборка изделия", cost=150.0, is_active=True)
            session.add(op1)
        
        if session.query(Operation).filter(Operation.name == "Покраска").count() == 0:
            op2 = Operation(name="Покраска", cost=200.0, is_active=True)
            session.add(op2)
        
        if session.query(Operation).filter(Operation.name == "Упаковка").count() == 0:
            op3 = Operation(name="Упаковка", cost=75.0, is_active=True)
            session.add(op3)
        
        session.commit()

def backup_database():
    """Создать резервную копию базы данных"""
    import shutil
    from datetime import datetime
    
    backup_dir = "backups"
    if not os.path.exists(backup_dir):
        os.makedirs(backup_dir)
    
    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    backup_file = os.path.join(backup_dir, f"salary_bot_backup_{timestamp}.db")
    
    try:
        shutil.copy2("salary_bot.db", backup_file)
        print(f"✅ Резервная копия создана: {backup_file}")
        return backup_file
    except Exception as e:
        print(f"❌ Ошибка создания резервной копии: {e}")
        return None

def main():
    """Главная функция"""
    print("🛠️  ИНСТРУМЕНТ ДЛЯ УПРАВЛЕНИЯ БАЗОЙ ДАННЫХ БОТА")
    print("=" * 60)
    
    # Проверяем существование базы данных
    if not os.path.exists("salary_bot.db"):
        print("❌ База данных не найдена!")
        print("Сначала запустите бота или init_system.py")
        return
    
    # Создаем резервную копию
    print("\n💾 Создание резервной копии базы данных...")
    backup_file = backup_database()
    if backup_file:
        print(f"   Резервная копия: {backup_file}")
    
    while True:
        show_warning()
        
        try:
            choice = input("\nВыберите действие (1-7): ").strip()
            
            if choice == "1":
                show_statistics()
            elif choice == "2":
                reset_balances()
            elif choice == "3":
                delete_all_operations()
            elif choice == "4":
                delete_all_payments()
            elif choice == "5":
                full_reset()
            elif choice == "6":
                restore_test_data()
            elif choice == "7":
                print("\n👋 Выход из программы")
                break
            else:
                print("❌ Неверный выбор. Попробуйте снова.")
            
            input("\nНажмите Enter для продолжения...")
            
        except KeyboardInterrupt:
            print("\n\n👋 Программа прервана пользователем")
            break
        except Exception as e:
            print(f"\n❌ Ошибка: {e}")
            input("\nНажмите Enter для продолжения...")

if __name__ == "__main__":
    # Добавляем импорт func для show_statistics
    from sqlalchemy import func
    main()