# Создайте файл recreate_db.py
import os
from database import Base, engine

print("🗑️  Удаление старой базы данных...")
if os.path.exists('salary_bot.db'):
    os.remove('salary_bot.db')
    print("✅ Старая база удалена")

print("🗄️  Создание новой базы данных...")
Base.metadata.create_all(engine)
print("✅ Новая база создана")