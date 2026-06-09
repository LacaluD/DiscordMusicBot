"""Version metadata for the running application build."""

import subprocess  # nosec B404

__version__ = "0.0.3"

try:
    __build__ = (
        subprocess.check_output(  # nosec B603 B607
            ["git", "rev-list", "--count", "HEAD"],
            stderr=subprocess.DEVNULL,
        )
        .decode()
        .strip()
    )
    __commit__ = (
        subprocess.check_output(  # nosec B603 B607
            ["git", "rev-parse", "--short", "HEAD"],
            stderr=subprocess.DEVNULL,
        )
        .decode()
        .strip()
    )
except Exception:
    __build__ = "__dev__"
    __commit__ = "__dev__"
