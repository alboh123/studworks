#!/bin/bash

# Генерация случайного секретного ключа при каждом запуске
export SECRET_KEY=$(python3 -c 'import secrets; print(secrets.token_hex(32))')

# Ваши ключи ЮKassa
export YOOKASSA_SHOP_ID="1549302"
export YOOKASSA_SECRET_KEY="live_YsSQokkItmMJTGNugr9wUSVKqiLdkS2M-gpT_dPcFnE" 
export YOOKASSA_WEBHOOK_SECRET="studworks-webhook"

# Запуск приложения
echo "Запуск StudWorks..."
python3 site.py