import sys
from typing import NoReturn

import requests

# from src.utils.constants import LOG_FILE_PATH


# def health_check_via_logs():
#     """Health check of container with the checking last log writed to file.
#     Not in use rn, because too big gaps between logs."""
#     # if not os.path.exists
#     if not Path(LOG_FILE_PATH).exists():
#         sys.exit(1)

#     mtime = os.path.getmtime(LOG_FILE_PATH)
#     age = time.time() - mtime

#     if age < 0:
#         age = 0
#     if age < MIN_BOT_UPTIME_SEC:
#         sys.exit(0)

#     if age > BOT_INACTIVE_TIME_SEC:
#         print(f"Bot seems inactive. Last log: {age:.2f}s. ago")
#         sys.exit(1)

#     print("Bot is active")
#     sys.exit(0)

def health_check_via_request() -> NoReturn:
    """Health check of container with regular request
    to google.com to check if internet connection is still on"""
    url = 'https://clients3.google.com/generate_204'

    try:
        req = requests.get(url, timeout=3)
        print("Bot seems active")
        sys.exit(0)
    except requests.RequestException as e:
        print(f"Healthcheck failed: {e}")
        sys.exit(1)


if __name__ == "__main__":
    # health_check_via_logs()
    health_check_via_request()
