## Полезные проверки команд:

@commands.has_role("DJ") - требует роль
@commands.is_owner() - только владелец бота
@commands.guild_only() - только на серверах (не в ЛС)

## Сooldown parameters:

1 - количество использований
2 - период в секундах
BucketType.user - на каждого пользователя отдельно

## Other variants:

BucketType.guild - на весь сервер
BucketType.channel - на канал

## System dependencies and startup check

Проект использует внешний стек зависимостей для голоса/извлечения медиа:
- FFmpeg (binary)
- Opus / libopus (system library)
- yt-dlp (binary)

Проверка выполнена через единый реестр `_SYSTEM_DEPS` и единый метод `check_system_dependencies()` в `src/utils/utils.py`.

Поведение:
- На старте бот итерируется по всем зависимостям из `_SYSTEM_DEPS`.
- Для каждой зависимости логируется единый статус `OK`/`NOT FOUND`.
- При отсутствии зависимости выводится единая подсказка по установке для текущей ОС.
- Если отсутствует хотя бы одна `critical` зависимость, запуск прерывается с `RuntimeError`.