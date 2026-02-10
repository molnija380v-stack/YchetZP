from datetime import datetime, timedelta
from database import Session, Employee, Operation, OperationLog, Payment
from sqlalchemy import func, and_

def calculate_balance(employee_id, date_to=None):
    """Рассчитывает баланс сотрудника (заработано - выплачено)"""
    with Session() as session:
        # Заработано за операции
        earned_query = session.query(func.sum(OperationLog.quantity * Operation.cost)).\
            join(Operation, OperationLog.operation_id == Operation.id).\
            filter(OperationLog.employee_id == employee_id,
                  OperationLog.confirmed == 1)
        
        if date_to:
            earned_query = earned_query.filter(OperationLog.date <= date_to)
        
        earned = earned_query.scalar() or 0
        
        # Заработано почасово
        hourly_query = session.query(func.sum(OperationLog.quantity * Employee.hourly_rate)).\
            join(Employee, OperationLog.employee_id == Employee.id).\
            filter(OperationLog.employee_id == employee_id,
                  OperationLog.operation_id.is_(None),
                  OperationLog.confirmed == 1)
        
        if date_to:
            hourly_query = hourly_query.filter(OperationLog.date <= date_to)
        
        hourly = hourly_query.scalar() or 0
        
        # Выплачено
        payments_query = session.query(func.sum(Payment.amount)).\
            filter(Payment.employee_id == employee_id)
        
        if date_to:
            payments_query = payments_query.filter(Payment.date <= date_to)
        
        paid = payments_query.scalar() or 0
        
        total_earned = earned + hourly
        balance = total_earned - paid
        
        return {
            'earned': total_earned,
            'paid': paid,
            'balance': balance
        }

def get_period_dates(period):
    """Возвращает даты начала и конца периода"""
    today = datetime.now()
    
    if period == 'today':
        start_date = today.replace(hour=0, minute=0, second=0, microsecond=0)
        end_date = today.replace(hour=23, minute=59, second=59, microsecond=999999)
    elif period == 'week':
        start_date = today - timedelta(days=today.weekday())
        start_date = start_date.replace(hour=0, minute=0, second=0, microsecond=0)
        end_date = today.replace(hour=23, minute=59, second=59, microsecond=999999)
    elif period == 'month':
        start_date = today.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
        end_date = today.replace(hour=23, minute=59, second=59, microsecond=999999)
    elif period == 'year':
        start_date = today.replace(month=1, day=1, hour=0, minute=0, second=0, microsecond=0)
        end_date = today.replace(hour=23, minute=59, second=59, microsecond=999999)
    else:
        start_date = None
        end_date = None
    
    return start_date, end_date

def format_money(amount):
    """Форматирует сумму денег"""
    return f"{amount:,.2f} руб.".replace(",", " ").replace(".", ",")

def get_employee_operations(employee_id, start_date=None, end_date=None):
    """Возвращает все операции сотрудника за период"""
    with Session() as session:
        query = session.query(OperationLog).\
            filter(OperationLog.employee_id == employee_id,
                  OperationLog.confirmed == 1)
        
        if start_date:
            query = query.filter(OperationLog.date >= start_date)
        if end_date:
            query = query.filter(OperationLog.date <= end_date)
        
        return query.order_by(OperationLog.date.desc()).all()