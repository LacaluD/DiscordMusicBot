# DsMusicBot

### A simple Discord bot to play music from YouTube in voice channels.
### Planned future support for SoundCloud, Spotify, and other platforms.

## Project Structure
```
DsMusicBot/
│
├─ main.py     # Entry point
│
├─ src/
│  ├─ utils.py
│  ├─ constants.py
│  ├─ logger.py
│  └─ bot/
│      └─ bot_main.py
│
├─ logs/
│
├─ README.md
├─ LICENSE
├─ requirements.txt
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

4. Make sure FFmpeg and NodeJs are installed and added to your PATH.
- FFmpeg - to play audio-stream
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
| Command               | Description                               |
| --------------------- | ----------------------------------------- |
| `!leave`              | Bot leaves the voice channel              |
| `!play <YouTube URL>` | Plays music from YouTube                  |
| `!skip`               | Stoping current track and starting next   |
| `!queue`              | Shows current queue                       |
| `!pause`              | Pause currnt playing track                |
| `!resume`             | Resume playing previously stopped track   |
| `!clear_queue`        | Clearing existing queue                   |
| `!nowplaying`         | Shows the current plating track           |
```

## Future Improvements

1) Add support for Spotify, SoundCloud, etc.

2) Implement song queue

3) Add !pause, !resume, !skip commands

4) Add slash commands for better UX

See the [LICENSE](LICENSE) file for full details.
