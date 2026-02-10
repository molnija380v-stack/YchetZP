from database import Session, Employee, Operation

# Добавляем тестового сотрудника
with Session() as session:
    # Сотрудник с почасовой оплатой
    emp1 = Employee(name="Иванов Иван", hourly_rate=500.0)
    session.add(emp1)
    
    # Сотрудник без почасовой ставки (только за операции)
    emp2 = Employee(name="Петров Петр", hourly_rate=0)
    session.add(emp2)
    
    # Операции
    op1 = Operation(name="Сборка изделия", cost=150.0)
    op2 = Operation(name="Покраска", cost=200.0)
    op3 = Operation(name="Упаковка", cost=75.0)
    session.add_all([op1, op2, op3])
    
    session.commit()
    print("✅ Тестовые данные добавлены!")