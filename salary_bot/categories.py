"""
Управление категориями операций
"""
from database import Session, OperationCategory, Operation
from sqlalchemy import func

def get_categories_with_operations():
    """Получить категории с количеством операций"""
    with Session() as session:
        categories = session.query(
            OperationCategory,
            func.count(Operation.id).label('operation_count')
        ).outerjoin(Operation, Operation.category_id == OperationCategory.id)\
         .filter(OperationCategory.is_active == True)\
         .group_by(OperationCategory.id)\
         .all()
        
        return categories

def get_operations_by_category(category_id=None):
    """Получить операции по категории"""
    with Session() as session:
        query = session.query(Operation).filter(Operation.is_active == True)
        
        if category_id:
            query = query.filter(Operation.category_id == category_id)
        
        return query.order_by(Operation.name).all()

def create_category(name, description=None):
    """Создать новую категорию"""
    with Session() as session:
        category = OperationCategory(
            name=name,
            description=description
        )
        session.add(category)
        session.commit()
        return category

def update_category(category_id, name=None, description=None):
    """Обновить категорию"""
    with Session() as session:
        category = session.query(OperationCategory).filter(OperationCategory.id == category_id).first()
        
        if not category:
            return None
        
        if name:
            category.name = name
        if description is not None:
            category.description = description
        
        session.commit()
        return category

def delete_category(category_id):
    """Удалить категорию (мягкое удаление)"""
    with Session() as session:
        category = session.query(OperationCategory).filter(OperationCategory.id == category_id).first()
        
        if not category:
            return False
        
        category.is_active = False
        session.commit()
        return True

def move_operation_to_category(operation_id, category_id):
    """Переместить операцию в категорию"""
    with Session() as session:
        operation = session.query(Operation).filter(Operation.id == operation_id).first()
        
        if not operation:
            return False
        
        operation.category_id = category_id
        session.commit()
        return True