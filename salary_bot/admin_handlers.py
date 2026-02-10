from aiogram import types
from aiogram.dispatcher import FSMContext
from aiogram.dispatcher.filters import Command
from database import Session, Admin
from datetime import datetime

def is_admin(telegram_id: str) -> bool:
    """Проверяет, является ли пользователь администратором"""
    with Session() as session:
        admin = session.query(Admin).filter(Admin.telegram_id == str(telegram_id)).first()
        return admin is not None

def get_main_admin_id() -> str:
    """Возвращает ID главного администратора"""
    import config
    return config.MAIN_ADMIN_ID

async def add_admin_command(message: types.Message):
    """Команда для добавления администратора (только для главного админа)"""
    if str(message.from_user.id) != get_main_admin_id():
        await message.answer("❌ Эта команда только для главного администратора")
        return
    
    # Команда должна быть в формате: /addadmin @username или /addadmin 123456789
    parts = message.text.split()
    if len(parts) != 2:
        await message.answer("❌ Использование: /addadmin @username или /addadmin 123456789")
        return
    
    identifier = parts[1]
    
    with Session() as session:
        # Проверяем, не существует ли уже
        existing = session.query(Admin).filter(
            (Admin.telegram_id == identifier) | 
            (Admin.username == identifier.replace("@", ""))
        ).first()
        
        if existing:
            await message.answer(f"❌ Администратор {identifier} уже существует")
            return
        
        # Создаем нового администратора
        new_admin = Admin(
            telegram_id=identifier if identifier.isdigit() else "",
            username=identifier.replace("@", "") if "@" in identifier else "",
            full_name="",
            created_at=datetime.now(),
            can_edit=1
        )
        session.add(new_admin)
        session.commit()
    
    await message.answer(f"✅ Администратор {identifier} добавлен!")

async def list_admins_command(message: types.Message):
    """Команда для просмотра списка администраторов"""
    if not is_admin(str(message.from_user.id)):
        await message.answer("❌ У вас нет доступа к этой команде")
        return
    
    with Session() as session:
        admins = session.query(Admin).all()
    
    if not admins:
        await message.answer("📋 Список администраторов пуст")
        return
    
    admin_list = "📋 Список администраторов:\n\n"
    for admin in admins:
        status = "🛡️ Главный" if admin.telegram_id == get_main_admin_id() else "👤 Обычный"
        admin_list += f"{status}\nID: {admin.telegram_id or 'Не указан'}\n"
        if admin.username:
            admin_list += f"Username: @{admin.username}\n"
        if admin.full_name:
            admin_list += f"Имя: {admin.full_name}\n"
        admin_list += f"Добавлен: {admin.created_at.strftime('%d.%m.%Y')}\n"
        admin_list += "─" * 20 + "\n"
    
    await message.answer(admin_list)

async def remove_admin_command(message: types.Message):
    """Команда для удаления администратора (только для главного админа)"""
    if str(message.from_user.id) != get_main_admin_id():
        await message.answer("❌ Эта команда только для главного администратора")
        return
    
    parts = message.text.split()
    if len(parts) != 2:
        await message.answer("❌ Использование: /removeadmin @username или /removeadmin 123456789")
        return
    
    identifier = parts[1]
    
    with Session() as session:
        admin = session.query(Admin).filter(
            (Admin.telegram_id == identifier) | 
            (Admin.username == identifier.replace("@", ""))
        ).first()
        
        if not admin:
            await message.answer(f"❌ Администратор {identifier} не найден")
            return
        
        if admin.telegram_id == get_main_admin_id():
            await message.answer("❌ Нельзя удалить главного администратора")
            return
        
        session.delete(admin)
        session.commit()
    
    await message.answer(f"✅ Администратор {identifier} удален!")