#!/usr/bin/env python3
"""
Скрипт для сброса базы данных
Использовать только для разработки!
"""

import sys
import os

# Добавляем текущую директорию в путь Python
sys.path.append(os.path.dirname(os.path.abspath(__file__)))

from database import reset_db, init_db
from config import SUPER_ADMIN_ID

def main():
    """Главная функция"""
    print("=" * 60)
    print("🔄 СБРОС БАЗЫ ДАННЫХ")
    print("=" * 60)
    print(f"👑 Супер-админ ID: {SUPER_ADMIN_ID}")
    print("=" * 60)
    
    confirmation = input("⚠️  ВНИМАНИЕ! Все данные будут удалены!\nВведите 'ДА' для подтверждения: ")
    
    if confirmation.strip().upper() == 'ДА':
        print("\n🔄 Сбрасываю базу данных...")
        
        if reset_db():
            print("✅ База данных сброшена")
            
            print("\n🔄 Инициализирую базу данных...")
            if init_db():
                print("✅ База данных инициализирована")
                print("\n🚀 Теперь можно запускать бота!")
            else:
                print("❌ Ошибка инициализации БД")
        else:
            print("❌ Ошибка сброса БД")
    else:
        print("❌ Действие отменено")
    
    print("=" * 60)

if __name__ == "__main__":
    main()