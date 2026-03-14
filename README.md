# DsMusicBot

### A simple Discord bot to play music from platforms in voice channels using slash commands.
### The bot currently supports [the following platforms](https://github.com/yt-dlp/yt-dlp/blob/master/supportedsites.md).

## Project Structure
```
DsMusicBot/
│
├─ main.py     # Entry point
│
├─ configs/
│   └─ bandit.yml
│
├─ src/
│   ├─ utils/
│   │   ├─ utils.py
│   │   ├─ constants.py
│   │   ├─ healthcheck.py
│   │   └─ logger.py
│   │
│   └─ bot/
│      └─ bot_main.py
│
├─ logs/
│   └─ main.log
│
├─ docs/
│   └─ project_documentation.md
│
├─ version.py
├─ README.md
├─ LICENSE
├─ requirements.txt
├─ Dockerfile
├─ docker-compose.yml
├─ .dockerignore
└─ .gitignore
```

## Installation

1. Clone the repository:
```bash
git clone https://github.com/LacaluD/DsMusicBot.git
cd DsMusicBot
```

2. Create venv (recomended)
```bash
python -m venv .venv
# Windows
.\.venv\Scripts\activate
# Linux/macOS
source .venv/bin/activate
```

3. Install dependencies
```bash
pip install -r requirements.txt
```

4. Make sure required libs are installed and added to your PATH.
- FFmpeg - to play audio-stream
- Opus - special codec for Discord
- NodeJs - to make sure that all needed vals and parameter will be found

5. Create a bot on [Discord Developer Portal](https://discord.com/developers/applications) and get your token.

6. Create a .env file in the root folder and add your bot token:
```env
BOT_TOKEN=your_bot_token_here
```

7. Start the bot (recommended in terminal/console, not IDE):
```bash
python main.py
```

## Usage
```
| Command                       | Description                               |
| ----------------------------- | ----------------------------------------- |
| `/leave`                      | Bot leaves the voice channel              |
| `/play <platform URL>`        | Plays music from YouTube                  |
| `/skip`                       | Stoping current track and starting next   |
| `/queue`                      | Shows current queue                       |
| `/pause`                      | Pause currnt playing track                |
| `/resume`                     | Resume playing previously stopped track   |
| `/clearqueue`                 | Clearing existing queue                   |
| `/nowplaying`                 | Shows the current plating track           |
| `/random`                     | Choses random member in voice chat        |
| `/create_teams <teams_qty>`   | Creates n teams with random members qty   |
```

## How it works (under the hood)
This section can be helpful for contributors or people who want to modify bot behavior.

- Bot connects to Discord voice channels using discord.py library.
- Audio streams are extracted from supported platforms via yt‑dlp.
- FFmpeg handles decoding and streaming audio to the voice channel.
- Bot maintains an internal queue to manage tracks and commands (play, skip, pause, etc.).
- Logger records bot events and errors into /logs/ for debugging.

## Future Improvements

1) Optimization and Refactoring


See the [LICENSE](LICENSE) file for full details.
