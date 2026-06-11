"""Main bot module"""

from __future__ import annotations

import asyncio
from dataclasses import dataclass, field
from typing import Any, Deque, Dict, List, Set

import discord


@dataclass
class BotState:
    """Mutable in-memory runtime state shared across bot cogs."""

    # key = guild_id, value = (source, title)
    vc_queues: Dict[int, Deque[Any]] = field(default_factory=dict)

    # {guild_id: [message1, message2, ...]}
    current_track: Dict[int, Dict[str, Any]] = field(default_factory=dict)

    now_playing_messages: Dict[int, List[discord.Message]] = field(default_factory=dict)
    deleted_messages: Set[int] = field(default_factory=set)

    # {guild_id: task}
    now_playing_tasks: Dict[int, asyncio.Task[None]] = field(default_factory=dict)

    pause_counts: Dict[int, int] = field(default_factory=dict)
