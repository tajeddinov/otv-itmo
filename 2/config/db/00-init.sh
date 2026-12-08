#!/bin/sh
# Инициализация БД: схема и тестовые данные (число строк и пользователей берётся из .env).
psql -X -v ON_ERROR_STOP=1 --single-transaction \
  -v rows="$DB_ROWS" -v users="$USERS" \
  -U "$POSTGRES_USER" -d "$POSTGRES_DB" -f /sql/init.sql
