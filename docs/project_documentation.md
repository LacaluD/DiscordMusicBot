## Useful command checks:

@commands.has_role("DJ") - requires a specific role
@commands.is_owner() - bot owner only
@commands.guild_only() - servers only (not in DMs)

## Cooldown parameters:

1 - number of uses
2 - time period in seconds
BucketType.user - per user

## Other variants:

BucketType.guild - per server
BucketType.channel - per channel

## System dependencies and startup check

The project uses external dependencies for voice and media extraction:
- FFmpeg (binary)
- Opus / libopus (system library)
- yt-dlp (binary)

Validation is centralized via the `_SYSTEM_DEPS` registry and the `check_system_dependencies()` function in `src/utils/utils.py`.

Behavior:
- On startup, the bot iterates through all dependencies from `_SYSTEM_DEPS`.
- For each dependency, a unified `OK`/`NOT FOUND` status is logged.
- If a dependency is missing, a platform-specific installation hint is shown.
- If at least one `critical` dependency is missing, startup is aborted with `RuntimeError`.