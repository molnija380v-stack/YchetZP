#!/usr/bin/env python3
"""
Создание резервной копии базы данных
"""
import os
import shutil
from datetime import datetime

def create_backup():
    """Создать резервную копию базы данных"""
    if not os.path.exists("salary_bot.db"):
        print("❌ База данных не найдена!")
        return
    
    backup_dir = "backups"
    if not os.path.exists(backup_dir):
        os.makedirs(backup_dir)
    
    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    backup_file = os.path.join(backup_dir, f"salary_bot_backup_{timestamp}.db")
    
    try:
        shutil.copy2("salary_bot.db", backup_file)
        print(f"✅ Резервная копия создана: {backup_file}")
        
        # Удаляем старые резервные копии (оставляем последние 10)
        backups = sorted([f for f in os.listdir(backup_dir) if f.endswith('.db')])
        if len(backups) > 10:
            for old_backup in backups[:-10]:
                os.remove(os.path.join(backup_dir, old_backup))
                print(f"🗑️ Удалена старая копия: {old_backup}")
        
        return backup_file
    except Exception as e:
        print(f"❌ Ошибка создания резервной копии: {e}")
        return None

if __name__ == "__main__":
    create_backup()