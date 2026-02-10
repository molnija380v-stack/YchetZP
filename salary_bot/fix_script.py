#!/usr/bin/env python3
"""
Скрипт для автоматического исправления ошибок с user_data в bot.py
"""

import re

def fix_bot_file():
    # Читаем оригинальный файл
    with open('bot.py', 'r', encoding='utf-8') as f:
        content = f.read()
    
    print("🔍 Поиск и исправление проблемных мест...")
    
    # Исправляем вызовы с , None) - последний аргумент None
    pattern1 = r'await\s+(\w+)\(([^,)]+),\s*([^,)]+),\s*None\)'
    replacement1 = r'await \1(\2, \3)'
    content, count1 = re.subn(pattern1, replacement1, content)
    
    # Исправляем вызовы с , user_data) - явная передача user_data
    pattern2 = r'await\s+(\w+)\(([^,)]+),\s*([^,)]+),\s*user_data\)'
    replacement2 = r'await \1(\2, \3)'
    content, count2 = re.subn(pattern2, replacement2, content)
    
    # Исправляем вызовы с , state, user_data
    pattern3 = r'await\s+(\w+)\(([^,)]+),\s*state,\s*user_data\)'
    replacement3 = r'await \1(\2, state)'
    content, count3 = re.subn(pattern3, replacement3, content)
    
    # Исправляем вызовы с message, user_data (без state)
    pattern4 = r'await\s+(\w+)\(message,\s*user_data\)'
    replacement4 = r'await \1(message)'
    content, count4 = re.subn(pattern4, replacement4, content)
    
    # Исправляем вызовы с message, None
    pattern5 = r'await\s+(\w+)\(message,\s*None\)'
    replacement5 = r'await \1(message)'
    content, count5 = re.subn(pattern5, replacement5, content)
    
    # Сохраняем исправленный файл
    with open('bot_fixed.py', 'w', encoding='utf-8') as f:
        f.write(content)
    
    # Отчет
    print(f"✅ Исправления выполнены:")
    print(f"   📝 Вызовы с None: {count1}")
    print(f"   📝 Вызовы с user_data: {count2}")
    print(f"   📝 Вызовы с state, user_data: {count3}")
    print(f"   📝 Вызовы с message, user_data: {count4}")
    print(f"   📝 Вызовы с message, None: {count5}")
    print(f"\n📁 Исправленный файл сохранен как: bot_fixed.py")
    
    # Проверяем, остались ли проблемные места
    print("\n🔍 Поиск оставшихся проблемных мест...")
    problematic_patterns = [
        (r'await.*user_data.*\)', "Вызовы с user_data"),
        (r'await.*None.*\)', "Вызовы с None"),
    ]
    
    for pattern, description in problematic_patterns:
        matches = re.findall(pattern, content)
        if matches:
            print(f"\n⚠️  Найдены {description}:")
            for match in matches[:5]:  # Показываем только первые 5
                print(f"   - {match}")
            if len(matches) > 5:
                print(f"   ... и еще {len(matches) - 5}")

def create_backup():
    """Создать резервную копию оригинального файла"""
    import shutil
    import datetime
    
    timestamp = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
    backup_name = f"bot_backup_{timestamp}.py"
    
    try:
        shutil.copy2('bot.py', backup_name)
        print(f"📦 Резервная копия создана: {backup_name}")
        return backup_name
    except Exception as e:
        print(f"❌ Ошибка создания резервной копии: {e}")
        return None

if __name__ == "__main__":
    print("=" * 60)
    print("🛠️  СКРИПТ АВТОМАТИЧЕСКОГО ИСПРАВЛЕНИЯ bot.py")
    print("=" * 60)
    
    # Создаем резервную копию
    backup_file = create_backup()
    if backup_file:
        print(f"📋 Резервная копия: {backup_file}")
    
    # Запускаем исправление
    fix_bot_file()
    
    print("\n" + "=" * 60)
    print("📋 ИНСТРУКЦИЯ ПО ДАЛЬНЕЙШИМ ДЕЙСТВИЯМ:")
    print("=" * 60)
    print("1. 🔍 Проверьте файл bot_fixed.py вручную")
    print("2. 📝 Если исправления корректны, переименуйте файлы:")
    print("   - Удалите старый bot.py")
    print("   - Переименуйте bot_fixed.py в bot.py")
    print("3. 🚀 Запустите бота: python bot.py")
    print("4. ⚠️  Если есть ошибки, восстановите из резервной копии")
    print("=" * 60)