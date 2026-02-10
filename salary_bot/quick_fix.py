#!/usr/bin/env python3
"""
Быстрое исправление ошибки DetachedInstanceError
Запустите этот скрипт, затем перезапустите бота
"""

import os
import sys

# Патчим файл bot.py
with open('bot.py', 'r', encoding='utf-8') as f:
    content = f.read()

# Заменяем все обращения к user.role
content = content.replace('user.role.value', "user_data['role'].value if isinstance(user_data['role'], UserRole) else user_data['role']")
content = content.replace("user.role", "user_data['role']")
content = content.replace('user: User', 'user_data: dict')
content = content.replace('user=user', 'user_data=user_data')

# Сохраняем изменения
with open('bot.py', 'w', encoding='utf-8') as f:
    f.write(content)

print("✅ Файл bot.py исправлен!")
print("🚀 Теперь запустите бота: python bot.py")