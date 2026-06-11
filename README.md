# DiscordMusicBot

[![CI](https://img.shields.io/github/actions/workflow/status/LacaluD/DiscordMusicBot/main.yml?branch=main&label=CI)](https://github.com/LacaluD/DiscordMusicBot/actions/workflows/main.yml)
[![Coverage](https://codecov.io/gh/LacaluD/DiscordMusicBot/graph/badge.svg?branch=main)](https://codecov.io/gh/LacaluD/DiscordMusicBot)
[![License: MIT](https://img.shields.io/badge/license-MIT-green)](LICENSE)

Lightweight Discord music bot with slash commands for playback, queue management, and a small set of team/fun utilities.
The bot currently supports [the following platforms](https://github.com/yt-dlp/yt-dlp/blob/master/supportedsites.md).

## Project at a Glance

- Slash-first command workflow.
- Queue-based playback with retry logic for unstable media sources.
- Unified dependency checks for FFmpeg, Opus, and yt-dlp.
- Live now-playing embed with progress updates.
- Structured logging and CI checks for quality and security.

## Known Issues

### PyNaCl version conflict (discord.py voice)
`discord.py[voice]` currently pins `PyNaCl<1.6` on PyPI, but `pynacl==1.5.0` is affected by
CVE-2025-69277. The fix is already merged in the discord.py repo but not yet released in PyPi.

**Workaround:** automatically installing pynacl==1.6.2 davey>=0.1.0

## Tests
202 test cases, all passing.
Total coverage: 99.3%

## Project Structure (Skeleton)

```text
DiscordMusicBot/
├─ src/
│  ├─ bot/
│  │  ├─ bot_runner.py
│  │  ├─ bot_state.py
│  │  ├─ bot_utils.py
│  │  └─ cogs/
│  │     ├─ music.py
│  │     ├─ voice_conn.py
│  │     └─ fun.py
│  └─ utils/
│     ├─ checks.py
│     ├─ constants.py
│     ├─ dependencies.py
│     ├─ handlers.py
│     ├─ logger.py
│     ├─ settings.py
│     └─ utils.py
├─ docs/
│  ├─ MAKEFILE.md
│  └─ project_documentation.md
├─ configs/
│  └─ bandit.yml
├─ logs/
├─ main.py
├─ version.py
├─ requirements.txt
├─ dev-requirements.txt
├─ pyproject.toml
├─ Dockerfile
├─ docker-compose.yml
└─ README.md
```

## Quick Start

1. Clone the repository:

```bash
git clone https://github.com/LacaluD/DiscordMusicBot.git
cd DiscordMusicBot
```

2. Create and activate virtual environment:

```bash
python -m venv .venv
# Windows
.\.venv\Scripts\activate
# Linux/macOS
source .venv/bin/activate
```

3. Install dependencies:

```bash
pip install -r requirements.txt
```

4. Make sure required system dependencies are installed.
- FFmpeg - to decode and stream audio
- Opus (libopus) - voice codec used by Discord
- yt-dlp binary - media extraction backend (usually installed from `requirements.txt`)

At startup, the bot now performs a unified system dependency check and prints consistent install hints per OS when something is missing.

5. Create a bot on [Discord Developer Portal](https://discord.com/developers/applications) and get your token.

6. Create a `.env` file in the root folder (or copy `.env.example` and fill it out):

```.env
BOT_TOKEN=your_bot_token_here
OWNER_ID=owner_id_here
```

> `BOT_TOKEN` — get it from https://discord.com/developers/applications

> `OWNER_ID` — enable Developer Mode in Discord settings → right-click your user → Copy ID

7. Run application, preferably to run in console, not in IDE
```bash
python main.py
```

## Docker

Multi-stage build keeps the final image clean — build tools stay in the builder stage only.
Image size: ~569MB (multi-stage) vs ~1.09GB (single-stage).

### Build comparison
| Build type   | Image size | Content size |
|--------------|------------|--------------|
| Multi-stage  | 561 MB     |  143 MB      |
| Single-stage | 1.09 GB    |  272 MB      |

To run application via docker compose use the following command
```zsh
make docker-run-compose
```

docker compose details

- Builds multi-stage image automatically if none was built before
- Runs with limited resources ( 512MB RAM / 0.5 CPU limit )
- Runs with increased security
- Correctly set up network settings

## Makefile Commands

Full list of available Makefile commands is documented in [MAKEFILE.md](docs/MAKEFILE.md).

## Commands

| Command | Description |
| --- | --- |
| /leave | Bot leaves the voice channel |
| /play <platform URL> | Plays a single track or playlist |
| /skip | Stops current track and starts next |
| /queue | Shows queue and estimated duration |
| /pause | Pauses active playback |
| /resume | Resumes paused playback |
| /clearqueue | Clears queued tracks |
| /nowplaying | Shows current track with live progress |
| /random | Chooses a random non-bot member in your voice channel |
| /create_teams <teams_qty> [mode] [team_size] | Creates teams in create/draft mode |

## How It Works (Under the Hood)

1. Voice and command layer:
The bot runs on discord.py with app_commands for slash interactions and cog-based command separation.

2. Playback pipeline:
Incoming URLs are validated, track metadata is extracted with yt-dlp, and Discord audio sources are created through FFmpeg.

3. Queue and state:
Per-guild queues and track state are stored in a dedicated runtime state container, allowing safe skip/pause/resume/clear flows.

4. Resilience:
Transient extraction/network issues are retried, and voice reconnection handling is included for known websocket edge cases.

5. Observability:
Structured logging via Loguru and centralized error formatting simplify debugging and production diagnostics.

## CI Pipeline

Workflow: .github/workflows/main.yml

- tests: pytest + coverage + Codecov.
- dependency-review: PR dependency change checks.
- security-audit: pip-audit/security reports.
- typecheck: mypy validation.
- formatting: ruff and black checks.

## Future Improvements

1. Persistent queue snapshots for graceful recovery after process restarts.
2. Provider-specific extractor adapters to reduce edge-case handling in the main music flow.
3. Expanded test coverage for queue transitions and now-playing lifecycle behavior.


DiscordMusicBot is a modular slash-command Discord bot focused on reliable voice playback from yt-dlp-supported platforms. It combines per-guild queue orchestration, retry-based media extraction, dependency health checks, and practical observability tooling so the bot stays simple to run but robust enough for daily server use.

See the [LICENSE](LICENSE) file for full details.
