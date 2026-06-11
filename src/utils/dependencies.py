"""Dependency checks and runtime loading helpers for system media libraries."""

import ctypes.util
import os
import shutil
from pathlib import Path
from typing import List, Optional, cast

import discord
from loguru import logger

from src.utils.constants import _SYSTEM_DEPS, CACHE_DIR, PLATFORM


def check_system_dependencies() -> bool:
    """Validate required system dependencies and log install hints when absent.

    Raises:
        RuntimeError: If any critical dependency is missing.

    Returns:
        bool: True when all dependencies are available.
    """
    all_ok = True
    missing_critical: List[str] = []

    for dep in _SYSTEM_DEPS:
        dep_type: str = dep["type"]
        location: Optional[str] = None

        if dep_type == "binary":
            location = shutil.which(dep["name"])
        elif dep_type == "library":
            location = ctypes.util.find_library(dep["name"])
            # ctypes.util.find_library misses Homebrew (macOS) and some Linux paths;
            # fall back to checking known on-disk locations.
            if location is None:
                for candidate in dep.get("fallback_paths", {}).get(PLATFORM, []):
                    if Path(candidate).exists():
                        location = candidate
                        break

        found = location is not None

        if found:
            assert location is not None
            try:
                display_path: str | Path = Path(location).relative_to(Path.cwd())
            except ValueError:
                display_path = location
            logger.success(f"[Dependency] {dep['label']}: OK  ← {display_path}")
        else:
            all_ok = False
            hint: str = dep["install_hints"].get(PLATFORM, "Install manually.")
            logger.error(f"[Dependency] {dep['label']}: NOT FOUND on {PLATFORM}")
            logger.info(f"  → Install with: {hint}")
            if dep.get("critical"):
                missing_critical.append(dep["label"])

    if missing_critical:
        raise RuntimeError(
            f"Missing critical system dependencies: {', '.join(missing_critical)}"
        )

    return all_ok


def load_opus() -> bool:
    """Load the Opus runtime library from known platform-specific locations."""
    if discord.opus.is_loaded():
        return True

    # Paths depends on OS
    search_paths = []

    if PLATFORM == "Darwin":  # macOS
        search_paths = [
            "/opt/homebrew/opt/opus/lib/libopus.dylib",
            "/usr/local/opt/opus/lib/libopus.dylib",
        ]

    elif PLATFORM == "Linux":  # Linux (include Docker)
        search_paths = [
            "/usr/lib/x86_64-linux-gnu/libopus.so.0",
            "/usr/lib/x86_64-linux-gnu/libopus.so",
            "/usr/local/lib/libopus.so.0",
            "/usr/local/lib/libopus.so",
        ]

    elif PLATFORM == "Windows":
        search_paths = [
            "C:\\msys64\\mingw64\\bin\\libopus-0.dll",
            "C:\\msys64\\usr\\bin\\libopus-0.dll",
            "C:\\msys2\\mingw64\\bin\\libopus-0.dll",
            "C:\\Progs\\msys2\\home\\User\\opus\\.libs\\libopus-0.dll",
        ]

    # Trying autodetect via ctypes
    found_by_ctypes = ctypes.util.find_library("opus")
    if found_by_ctypes:
        search_paths.append(found_by_ctypes)

    # Trying with standart System loader
    search_paths.append("opus")

    # Deleting duplicates
    search_paths = list(dict.fromkeys(search_paths))

    # trying to load
    for path in search_paths:
        try:
            discord.opus.load_opus(path)

            if discord.opus.is_loaded():
                logger.debug(f"Opus loaded from: {path}")
                return True
        except Exception:  # nosec: B112
            continue

    # Install hints are reported by check_system_dependencies(); just raise here.
    raise RuntimeError(f"Could not load Opus library on {PLATFORM}")


def check_cache_dir_writable() -> bool:
    """Check whether the yt-dlp cache directory is writable."""
    if not Path(CACHE_DIR).exists() or not os.access(CACHE_DIR, os.W_OK):
        logger.warning(f"Cache directory unavailable: {CACHE_DIR}")

    # Trying to create test file
    test_file = Path(CACHE_DIR) / "test.tmp"
    try:
        test_file.parent.mkdir(parents=True, exist_ok=True)
        test_file.touch(exist_ok=True)
        test_file.unlink()  # Del test file

        return True
    except Exception as e:
        logger.warning(f"Cannot write to cache directory: {e}")
        return False
