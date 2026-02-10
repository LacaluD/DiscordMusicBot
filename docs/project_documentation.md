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