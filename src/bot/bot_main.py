"""Main bot module"""

import asyncio
import random
import time
from collections import deque
from typing import Deque, Dict, Set, Optional, Any, List

import itertools
import discord
from discord import app_commands
from discord.ext import commands
from discord.voice_client import VoiceClient
from discord import Embed

from src.utils.utils import (
    Helpers,
    slash_check_guild_only,
    slash_check_user_in_voice,
    slash_check_user_same_channel_as_bot,
)
from src.utils.logger import MainLogger
from src.utils.constants import (
    YDL_SOLO,
    CENTR_MESSAGES,
    EXTRACT_INFO_MAX_ATTEMPTS,
    EXTRACT_INFO_RETRY_DELAY_MIN,
    EXTRACT_INFO_RETRY_DELAY_MAX,
)


class TeamRerollView(discord.ui.View):
    """View with a reroll button for team generation messages"""

    def __init__(self, discord_bot: "DiscordBot", guild_id: int, timeout: float = 900.0):
        super().__init__(timeout=timeout)
        self.discord_bot = discord_bot
        self.guild_id = guild_id

    @discord.ui.button(label="Reroll", style=discord.ButtonStyle.primary, emoji="🔁")
    async def reroll_button(self, interaction: discord.Interaction, _button: discord.ui.Button) -> None:
        await self.discord_bot.handle_reroll_button(interaction, expected_guild_id=self.guild_id)


class DiscordBot:
    def __init__(self, bot: commands.Bot, helpers: Helpers, m_logger: MainLogger):
        # key = guild_id, value = (source, title)
        self.vc_queues: Dict[int, Deque[Any]] = {}

        # {guild_id: [message1, message2, ...]}
        self.current_track: Dict[int, Dict[str, Any]] = {}

        self.now_playing_messages: Dict[int, List[discord.Message]] = {}
        self.MAX_EMBEDS_PER_GUILD: int = 3  # Max Embeds qty per server
        self.deleted_messages: Set[int] = set()
        # {guild_id: task}
        self.now_playing_tasks: Dict[int, asyncio.Task[None]] = {}
        self.pause_counts: Dict[int, int] = {}  # {guild_id: int}
        self.team_session: Dict[int, Dict[str, Any]] = {}

        self.bot: commands.Bot = bot
        self.helpers: Helpers = helpers
        self.main_logger: MainLogger = m_logger

        self.voice_lock: asyncio.Lock = asyncio.Lock()

        self.setup_commands()

    def setup_commands(self) -> None:
        self.main_logger.logger.info("Setting up slash commands")
        # Commands will be added in on_ready
        self.main_logger.logger.info("Commands setup complete")

    async def _update_now_playing(self, guild_id: int, message: discord.Message, initial_title: str, start_update_count: int) -> None:
        """Background task to update now playing embed"""
        update_count = start_update_count
        max_updates = 30

        try:
            while update_count < max_updates:
                update_count += 1

                # Check if message was deleted
                if message.id in self.deleted_messages:
                    break

                vc: Optional[VoiceClient] = discord.utils.get(
                    self.bot.voice_clients, guild__id=guild_id)

                # Check connection
                if not vc or not vc.is_connected():
                    try:
                        await message.delete()
                    except:
                        pass
                    if guild_id in self.now_playing_messages and message in self.now_playing_messages[guild_id]:
                        self.now_playing_messages[guild_id].remove(message)
                    break

                # Check if track changed
                if guild_id not in self.current_track:
                    try:
                        await message.delete()
                    except:
                        pass
                    if guild_id in self.now_playing_messages and message in self.now_playing_messages[guild_id]:
                        self.now_playing_messages[guild_id].remove(message)
                    break

                current_title = self.current_track[guild_id].get('title')
                if current_title != initial_title:
                    try:
                        await message.delete()
                    except:
                        pass
                    if guild_id in self.now_playing_messages and message in self.now_playing_messages[guild_id]:
                        self.now_playing_messages[guild_id].remove(message)
                    break

                # Check if track ended
                progress = self.get_playback_progress(guild_id)
                if progress:
                    if not (vc and vc.is_paused()):
                        if progress['percentage'] >= 99 or progress['elapsed'] >= progress['duration']:
                            try:
                                await message.delete()
                            except:
                                pass
                            if guild_id in self.now_playing_messages and message in self.now_playing_messages[guild_id]:
                                self.now_playing_messages[guild_id].remove(
                                    message)
                            break

                # Handle pause
                if vc and vc.is_paused():
                    self.pause_counts[guild_id] = self.pause_counts.get(
                        guild_id, 0) + 1
                    if self.pause_counts[guild_id] > 3:
                        try:
                            embed = await self._create_now_playing_embed(guild_id)
                            footer = embed.footer.text if embed.footer else ""
                            embed.set_footer(
                                text=f"{footer} • Updates stopped (paused)")
                            await message.edit(embed=embed)
                        except:
                            pass
                        break
                else:
                    if guild_id in self.pause_counts:
                        del self.pause_counts[guild_id]

                # Update embed
                try:
                    embed = await self._create_now_playing_embed(guild_id)
                    await message.edit(embed=embed)
                except discord.NotFound:
                    break
                except discord.Forbidden:
                    break
                except Exception as e:
                    self.main_logger.logger.error(
                        f"Failed to update now playing: {e}")
                    break

                await asyncio.sleep(5.0)
        except asyncio.CancelledError:
            self.main_logger.logger.debug(
                f"Now playing updater cancelled for guild {guild_id}")
            return
        finally:
            current_task = self.now_playing_tasks.get(guild_id)
            if current_task is asyncio.current_task():
                del self.now_playing_tasks[guild_id]

    @app_commands.command(name="random", description="Choses random voice chat member")
    @app_commands.check(slash_check_guild_only)
    @app_commands.check(slash_check_user_in_voice)
    @app_commands.check(slash_check_user_same_channel_as_bot)
    async def random_member_in_voice(self, interaction: discord.Interaction) -> None:
        """Joke method to choose one voice chat memeber out of all members in voice chat"""
        voice_channel = interaction.user.voice.channel

        # Exclude command caller; prefer non-bots.
        candidates = [
            member for member in voice_channel.members
            if member.id != interaction.user.id and not member.bot
        ]

        if not candidates:
            await interaction.response.send_message(
                "⚠️ No non-bot members in voice except caller.",
                ephemeral=True,
            )
            return

        # Roulette animation with easing: updates slow down toward the end.
        frame_count = 12
        start_delay = 0.08
        end_delay = 0.32

        await interaction.response.send_message("🎡 Spinning the wheel...")
        response_message = await interaction.original_response()

        for i in range(frame_count):
            dots = "." * ((i % 3) + 1)
            await response_message.edit(
                content=f"🎡 Spinning the wheel{dots}"
            )
            progress = i / (frame_count - 1)
            delay = start_delay + (end_delay - start_delay) * progress
            await asyncio.sleep(delay)

        selected_member = random.choice(candidates)

        await response_message.edit(
            content=f"🏆 Randomly chosen member: **{selected_member.display_name}**"
        )

    @app_commands.checks.cooldown(1, 8.0, key=lambda i: (i.guild_id, i.user.id))
    @app_commands.command(name="create_teams", description="Create n teams with same qty of members")
    @app_commands.describe(
        teams_qty="Qty of teams to create",
        mode="Team creation mode",
        team_size="Members limit in each team (optional)",
    )
    @app_commands.choices(mode=[
        app_commands.Choice(name="create", value="create"),
        app_commands.Choice(name="draft", value="draft"),
    ])
    @app_commands.check(slash_check_guild_only)
    @app_commands.check(slash_check_user_in_voice)
    @app_commands.check(slash_check_user_same_channel_as_bot)
    async def separate_by_teams(
            self,
            interaction: discord.Interaction,
            teams_qty: app_commands.Range[int, 2, 10],
            mode: Optional[app_commands.Choice[str]] = None,
            team_size: Optional[app_commands.Range[int, 1, 99]] = None,
    ) -> None:
        """Create teams in create or draft mode with optional members limit per team"""
        await interaction.response.defer()

        selected_mode = mode.value if mode else "create"
        max_per_team = int(team_size) if team_size is not None else None
        voice_channel = interaction.user.voice.channel

        active_members = [
            member for member in voice_channel.members
            if not member.bot
        ]

        if len(active_members) < 2:
            await interaction.followup.send(
                "⚠️ Need at least 2 non-bot members in voice channel.",
                ephemeral=True,
            )
            return

        if max_per_team is not None and teams_qty * max_per_team < len(active_members):
            overflow_count = len(active_members) - (teams_qty * max_per_team)
            await interaction.followup.send(
                f"ℹ️ Team capacity is limited to {teams_qty * max_per_team}. "
                f"About {overflow_count} member(s) may stay without a team.",
                ephemeral=True,
            )

        random.shuffle(active_members)

        if selected_mode == "draft":
            await self._run_draft_teams(
                interaction=interaction,
                members=active_members,
                teams_qty=teams_qty,
                team_size=max_per_team,
                source="create_teams",
            )
        else:
            teams, leftovers = self._allocate_members_to_teams(
                members=active_members,
                teams_qty=teams_qty,
                team_size=max_per_team,
            )
            embed = self._build_teams_embed(
                teams=teams,
                leftovers=leftovers,
                mode="create",
                teams_qty=teams_qty,
                team_size=max_per_team,
                is_final=True,
                title_prefix="✅ Teams Created",
            )
            message = await interaction.followup.send(
                embed=embed,
                view=self._create_team_reroll_view(interaction.guild.id),
            )
            self._save_team_session(
                guild_id=interaction.guild.id,
                teams_qty=teams_qty,
                mode="create",
                team_size=max_per_team,
                members=active_members,
                channel_id=interaction.channel.id,
                message_id=message.id,
            )

    def _create_team_reroll_view(self, guild_id: int) -> TeamRerollView:
        """Create per-guild reroll button view for team embeds"""
        return TeamRerollView(self, guild_id)

    async def handle_reroll_button(self, interaction: discord.Interaction, expected_guild_id: int) -> None:
        """Handle reroll from embed button instead of a separate slash command"""
        if interaction.guild is None or interaction.guild.id != expected_guild_id:
            await interaction.response.send_message(
                "⚠️ This button can only be used in its original server.",
                ephemeral=True,
            )
            return

        if interaction.guild.id not in self.team_session:
            await interaction.response.send_message(
                "⚠️ No previous team session found. Use /create_teams first.",
                ephemeral=True,
            )
            return

        try:
            await slash_check_guild_only(interaction)
            await slash_check_user_in_voice(interaction)
            await slash_check_user_same_channel_as_bot(interaction)
        except app_commands.CheckFailure as e:
            await interaction.response.send_message(str(e), ephemeral=True)
            return

        await interaction.response.defer()
        target_message = interaction.message if isinstance(
            interaction.message, discord.Message) else None
        await self._reroll_teams_from_session(interaction, target_message=target_message)

    async def _reroll_teams_from_session(
            self,
            interaction: discord.Interaction,
            target_message: Optional[discord.Message] = None,
    ) -> None:
        """Reroll teams using stored guild session and optionally update existing message"""
        guild_id = interaction.guild.id
        session = self.team_session[guild_id]
        teams_qty = session["teams_qty"]
        selected_mode = session["mode"]
        max_per_team = session.get("team_size")

        voice_channel = interaction.user.voice.channel
        active_members = [
            member for member in voice_channel.members
            if not member.bot
        ]

        if len(active_members) < 2:
            await interaction.followup.send(
                "⚠️ Need at least 2 non-bot members in voice channel.",
                ephemeral=True,
            )
            return

        random.shuffle(active_members)

        if selected_mode == "draft":
            await self._run_draft_teams(
                interaction=interaction,
                members=active_members,
                teams_qty=teams_qty,
                team_size=max_per_team,
                source="reroll_button",
                target_message=target_message,
            )
            return

        teams, leftovers = self._allocate_members_to_teams(
            members=active_members,
            teams_qty=teams_qty,
            team_size=max_per_team,
        )

        embed = self._build_teams_embed(
            teams=teams,
            leftovers=leftovers,
            mode="create",
            teams_qty=teams_qty,
            team_size=max_per_team,
            is_final=True,
            title_prefix="🔁 Teams Rerolled",
        )

        view = self._create_team_reroll_view(guild_id)
        if target_message is not None:
            await target_message.edit(embed=embed, view=view)
            message = target_message
        else:
            message = await interaction.followup.send(embed=embed, view=view)

        self._save_team_session(
            guild_id=guild_id,
            teams_qty=teams_qty,
            mode=selected_mode,
            team_size=max_per_team,
            members=active_members,
            channel_id=interaction.channel.id,
            message_id=message.id,
        )

    def _allocate_members_to_teams(
            self,
            members: List[discord.Member],
            teams_qty: int,
            team_size: Optional[int] = None,
    ) -> tuple[List[List[discord.Member]], List[discord.Member]]:
        """Allocate members across teams with optional max members per team"""
        teams: List[List[discord.Member]] = [[] for _ in range(teams_qty)]
        leftovers: List[discord.Member] = []

        for idx, member in enumerate(members):
            target_team_idx = idx % teams_qty

            if team_size is None:
                teams[target_team_idx].append(member)
                continue

            assigned = False
            for offset in range(teams_qty):
                team_index = (target_team_idx + offset) % teams_qty
                if len(teams[team_index]) < team_size:
                    teams[team_index].append(member)
                    assigned = True
                    break

            if not assigned:
                leftovers.append(member)

        return teams, leftovers

    async def _run_draft_teams(
            self,
            interaction: discord.Interaction,
            members: List[discord.Member],
            teams_qty: int,
            team_size: Optional[int],
            source: str,
            target_message: Optional[discord.Message] = None,
    ) -> None:
        """Run one-by-one draft mode and update embed in real time"""
        teams: List[List[discord.Member]] = [[] for _ in range(teams_qty)]
        leftovers: List[discord.Member] = []

        embed = self._build_teams_embed(
            teams=teams,
            leftovers=leftovers,
            mode="draft",
            teams_qty=teams_qty,
            team_size=team_size,
            is_final=False,
            title_prefix="🎯 Draft Teams",
            progress_text=f"0/{len(members)} members placed",
        )
        view = self._create_team_reroll_view(interaction.guild.id)
        if target_message is not None:
            await target_message.edit(embed=embed, view=view)
            message = target_message
        else:
            message = await interaction.followup.send(embed=embed, view=view)

        assigned_count = 0
        for idx, member in enumerate(members):
            target_team_idx = idx % teams_qty

            if team_size is None:
                teams[target_team_idx].append(member)
                assigned_count += 1
            else:
                assigned = False
                for offset in range(teams_qty):
                    team_index = (target_team_idx + offset) % teams_qty
                    if len(teams[team_index]) < team_size:
                        teams[team_index].append(member)
                        assigned = True
                        assigned_count += 1
                        break
                if not assigned:
                    leftovers.append(member)

            progress = f"{assigned_count}/{len(members)} members placed"
            update_embed = self._build_teams_embed(
                teams=teams,
                leftovers=leftovers,
                mode="draft",
                teams_qty=teams_qty,
                team_size=team_size,
                is_final=False,
                title_prefix="🎯 Draft Teams",
                progress_text=progress,
            )
            await message.edit(embed=update_embed)
            await asyncio.sleep(0.8)

        final_embed = self._build_teams_embed(
            teams=teams,
            leftovers=leftovers,
            mode="draft",
            teams_qty=teams_qty,
            team_size=team_size,
            is_final=True,
            title_prefix="✅ Draft Complete" if source == "create_teams" else "🔁 Draft Rerolled",
            progress_text=f"{assigned_count}/{len(members)} members placed",
        )
        await message.edit(embed=final_embed, view=self._create_team_reroll_view(interaction.guild.id))

        self._save_team_session(
            guild_id=interaction.guild.id,
            teams_qty=teams_qty,
            mode="draft",
            team_size=team_size,
            members=members,
            channel_id=interaction.channel.id,
            message_id=message.id,
        )

    def _build_teams_embed(
            self,
            teams: List[List[discord.Member]],
            leftovers: List[discord.Member],
            mode: str,
            teams_qty: int,
            team_size: Optional[int],
            is_final: bool,
            title_prefix: str,
            progress_text: Optional[str] = None,
    ) -> Embed:
        """Build teams embed with optional leftovers and draft progress"""
        embed = Embed(
            title=title_prefix,
            color=0x2ecc71 if is_final else 0x3498db,
        )

        def _format_member_block(members: List[discord.Member]) -> str:
            if not members:
                return "- *(empty)*"

            # Extra spacing between rows for better readability in embeds.
            rows = [f"`{idx}.` **{member.display_name}**"
                    for idx, member in enumerate(members, start=1)]
            text = "\n\n".join(rows)
            if len(text) > 1000:
                text = text[:997] + "..."
            return text

        mode_text = "Draft" if mode == "draft" else "Create"
        capacity_text = str(
            team_size) if team_size is not None else "Unlimited"
        embed.description = (
            f"**Mode:** {mode_text}\n"
            f"**Teams:** {teams_qty}\n"
            f"**Team size:** {capacity_text}"
        )

        if progress_text:
            embed.add_field(name="Progress",
                            value=f"`{progress_text}`", inline=False)

        for idx, team in enumerate(teams, start=1):
            names = _format_member_block(team)
            embed.add_field(
                name=f"Team {idx}  •  {len(team)} member(s)",
                value=names,
                inline=False,
            )

        if leftovers:
            leftovers_rows = [f"`{idx}.` **{member.display_name}**"
                              for idx, member in enumerate(leftovers, start=1)]
            leftovers_text = "\n\n".join(leftovers_rows)
            if len(leftovers_text) > 1000:
                leftovers_text = leftovers_text[:997] + "..."
            embed.add_field(
                name=f"Left without team ({len(leftovers)})",
                value=leftovers_text,
                inline=False,
            )

        return embed

    def _save_team_session(
            self,
            guild_id: int,
            teams_qty: int,
            mode: str,
            team_size: Optional[int],
            members: List[discord.Member],
            channel_id: int,
            message_id: int,
    ) -> None:
        """Save last team generation settings for reroll"""
        self.team_session[guild_id] = {
            "teams_qty": teams_qty,
            "mode": mode,
            "team_size": team_size,
            "member_ids": [member.id for member in members],
            "channel_id": channel_id,
            "message_id": message_id,
            "saved_at": time.time(),
        }

    @app_commands.command(name="leave", description="Bot leaves the channel")
    @app_commands.check(slash_check_guild_only)
    @app_commands.check(slash_check_user_same_channel_as_bot)
    async def leave(self, interaction: discord.Interaction) -> None:
        """Bot leaves the chanel"""
        guild_id = interaction.guild.id
        if interaction.guild.voice_client:
            await interaction.guild.voice_client.disconnect()
            # clearing queue
            if guild_id in self.vc_queues:
                self.vc_queues[guild_id].clear()
            # Clearing current track
            if guild_id in self.current_track:
                del self.current_track[guild_id]
            # Removing all embeds
            if guild_id in self.now_playing_messages:
                self.main_logger.logger.debug(
                    f"Deleting {len(self.now_playing_messages[guild_id])} embed due to stop")
                for msg in self.now_playing_messages[guild_id]:
                    try:
                        await msg.delete()
                    except Exception as e:
                        self.main_logger.logger.debug(f"Cannot delete: {e}")
                self.now_playing_messages[guild_id].clear()
            await interaction.response.send_message("Left the voice channel.")
        else:
            await interaction.response.send_message(CENTR_MESSAGES['not_in_voice_ch'])

    @app_commands.command(name="play", description="Plays track/playlist in discord voice channel")
    @app_commands.describe(url="platform url")
    @app_commands.check(slash_check_guild_only)
    @app_commands.check(slash_check_user_in_voice)
    async def play(self, interaction: discord.Interaction, url: str) -> None:
        """Plays track/playlist in discord voice chanel.
        Attributes

        url: platform url."""
        await interaction.response.defer()

        # Check if url is provided
        if not url or url.isspace():
            await interaction.followup.send(CENTR_MESSAGES['no_url'])
            return

        # Handle voice connection
        async with self.voice_lock:
            vc = await self.helpers.handle_voice_conn_slash(interaction)

            if vc is None:
                return

        guild_id = interaction.guild.id

        # Initializing queue for the server
        if guild_id not in self.vc_queues:
            self.vc_queues[guild_id] = deque()

        # Checking if bot still in voice channel
        if not vc or not vc.is_connected():
            await interaction.followup.send(CENTR_MESSAGES['not_connected_to_chanel'])
            return

        try:
            # Should be more optimized by calls (~30 ms per call.)
            check_info = await self.helpers.extract_info_with_retry(
                YDL_SOLO,
                url,
                max_attempts=EXTRACT_INFO_MAX_ATTEMPTS,
                min_delay=EXTRACT_INFO_RETRY_DELAY_MIN,
                max_delay=EXTRACT_INFO_RETRY_DELAY_MAX,
            )

            if not isinstance(check_info, dict):
                await interaction.followup.send(
                    "⚠️ Could not fetch track metadata right now. The source may be temporarily unavailable. Please retry in a moment."
                )
                return

            is_playlist = 'entries' in check_info and check_info['entries']

            if is_playlist:
                await self.helpers.if_playlist_slash(interaction=interaction, vc=vc, bot=self.bot,
                                                     current_track=self.current_track, vc_queues=self.vc_queues, guild_id=guild_id, url=url)

            else:
                # It's a single track
                await self.helpers.if_single_track_slash(interaction=interaction, guild_id=guild_id, bot=self.bot,
                                                         current_track=self.current_track, vc_queues=self.vc_queues, vc=vc, url=url)

        except Exception as e:
            # Remove when in prod or not on own server
            await interaction.followup.send(f"⛔ Error during playback: {e}")
            self.main_logger.log_exception_short(e, level="error", limit=1)

    @app_commands.command(name="skip", description="Skips currently playing track")
    @app_commands.check(slash_check_guild_only)
    @app_commands.check(slash_check_user_same_channel_as_bot)
    async def skip(self, interaction: discord.Interaction) -> None:
        """Skips currently playing track"""
        vc: Optional[VoiceClient] = interaction.guild.voice_client

        if vc and vc.is_playing():
            vc.stop()
            await interaction.response.send_message(CENTR_MESSAGES['skip'])
        else:
            await interaction.response.send_message(CENTR_MESSAGES['nothing_playing'])

    @app_commands.command(name="queue", description="Shows queue of tracks")
    @app_commands.check(slash_check_guild_only)
    async def queue(self, interaction: discord.Interaction) -> None:
        """Shows queue of tracks.
        Expected structure: {687033302153953306: {'source': <discord.player.FFmpegPCMAudio object at 0x108a0f700>,
        'title': 'Rule #1 (feat. Lil Yachty)', 'duration': 154.741}}"""
        guild_id = interaction.guild.id
        queue = self._get_queue(guild_id)

        if not queue and guild_id not in self.current_track:
            await interaction.response.send_message(CENTR_MESSAGES['empty_queue'])
            return

        embed = Embed(
            title="🎵 Music Queue",
            color=0xf39c12
        )

        if guild_id in self.current_track:
            current = self.current_track[guild_id].get('title')
            if current:
                embed.add_field(
                    name="Now Playing",
                    value=f"🎶 **{current}**",
                    inline=False
                )

        if queue:
            queue_list = itertools.islice(queue, 10)

            queue_text = "\n".join(
                f"`{i+1}.` {track[1]} ({self.format_time(float(track[3]))})"
                if len(track) >= 4 and isinstance(track[3], (int, float))
                else f"`{i+1}.` {track[1]}"
                for i, track in enumerate(queue_list)
            )
            embed.add_field(
                name="Up Next",
                value=queue_text,
                inline=False
            )

            footer_text = f"Total: {len(queue)} track(s)\n"
            if len(queue) > 1:
                queue_duration = sum(
                    float(track[3])
                    for track in queue
                    if len(track) >= 4 and isinstance(track[3], (int, float))
                )
                footer_text += f"Queue time: {self.format_time(queue_duration)}"

            embed.set_footer(text=footer_text)

        await interaction.response.send_message(embed=embed)

    @app_commands.command(name="pause", description="Pause playback")
    @app_commands.check(slash_check_guild_only)
    @app_commands.check(slash_check_user_same_channel_as_bot)
    async def pause(self, interaction: discord.Interaction) -> None:
        """Pause playback"""
        vc: Optional[VoiceClient] = interaction.guild.voice_client
        guild_id = interaction.guild.id

        if vc.is_playing():
            vc.pause()

            if guild_id in self.current_track:
                track = self.current_track[guild_id]
                if 'start_time' in track:
                    elapsed = time.time() - track['start_time']
                    track['paused_at'] = elapsed

            await interaction.response.send_message("⏸️ Paused playback. Progress bar will freeze until resumed.")
        else:
            await interaction.response.send_message(CENTR_MESSAGES['nothing_playing'])

    @app_commands.command(name="resume", description="Resume playback")
    @app_commands.check(slash_check_guild_only)
    @app_commands.check(slash_check_user_same_channel_as_bot)
    async def resume(self, interaction: discord.Interaction) -> None:
        """Resume playback"""
        vc: Optional[VoiceClient] = interaction.guild.voice_client
        guild_id = interaction.guild.id

        if vc.is_paused():
            vc.resume()

            # Recounting start_time with pause
            if guild_id in self.current_track:
                track = self.current_track[guild_id]
                paused_duration = track.get('paused_at', 0)
                # Correcting start time
                track['start_time'] = time.time() - paused_duration
                if 'paused_at' in track:
                    del track['paused_at']  # Удаляем метку паузы

            await interaction.response.send_message(CENTR_MESSAGES['resume'])
        else:
            await interaction.response.send_message(CENTR_MESSAGES['nothing_to_resume'])

    @app_commands.command(name="clearqueue", description="Clear the queue of tracks")
    @app_commands.check(slash_check_guild_only)
    async def clearq(self, interaction: discord.Interaction) -> None:
        """Clear the queue of tracks"""
        guild_id = interaction.guild.id
        queue = self._get_queue(guild_id)

        if queue:
            count = len(queue)
            self.vc_queues[guild_id].clear()
            await interaction.response.send_message(f"🧹 Cleared **{count}** track(s) from queue.")
        else:
            await interaction.response.send_message(CENTR_MESSAGES['empty_queue'])

    @app_commands.checks.cooldown(1, 5.0, key=lambda i: (i.guild_id, i.user.id))
    @app_commands.command(name="nowplaying", description="Shows currently playing track with live progress updates")
    @app_commands.check(slash_check_guild_only)
    async def now(self, interaction: discord.Interaction) -> None:
        """Shows currently playing track with live progress updates"""
        guild_id = interaction.guild.id

        if guild_id not in self.current_track:
            await interaction.response.send_message(CENTR_MESSAGES['nothing_playing'])
            return

        # Initializing msg list for guild
        if guild_id not in self.now_playing_messages:
            self.now_playing_messages[guild_id] = []

        current_count = len(self.now_playing_messages[guild_id])
        self.main_logger.logger.debug(
            f"Current number of embed for guild: {guild_id}: {current_count}/{self.MAX_EMBEDS_PER_GUILD}")

        # Checking embed limit
        if current_count >= self.MAX_EMBEDS_PER_GUILD:
            self.main_logger.logger.debug(
                f"The limit has been reached! Deleting the old embed")
            oldest_message = self.now_playing_messages[guild_id].pop(0)

            # Mark msg as deleted
            self.deleted_messages.add(oldest_message.id)

            try:
                await oldest_message.delete()
                self.main_logger.logger.debug(
                    f"Old embed deleted successfully")
            except Exception as e:
                self.main_logger.logger.debug(
                    f"Could not delete oldest embed: {e}")

        embed = await self._create_now_playing_embed(guild_id)
        await interaction.response.send_message(embed=embed)
        message = await interaction.original_response()

        # Adding new msg to list
        self.now_playing_messages[guild_id].append(message)
        self.main_logger.logger.debug(
            f"New embed added. Total embed quantity: {len(self.now_playing_messages[guild_id])}")

        initial_track = self.current_track[guild_id].get('title')
        self.main_logger.logger.debug(f"Tracking track: {initial_track}")

        # Start background update task
        existing_task = self.now_playing_tasks.get(guild_id)
        if existing_task and not existing_task.done():
            existing_task.cancel()

        task = asyncio.create_task(
            self._update_now_playing(guild_id, message, initial_track, 0)
        )
        self.now_playing_tasks[guild_id] = task

    async def _create_now_playing_embed(self, guild_id: int) -> Embed:
        """Создаёт embed для now playing"""
        track = self.current_track[guild_id]
        title = track.get('title', 'Unknown')
        duration = track.get('duration', 0)
        url = track.get('url', '')
        thumbnail = track.get('thumbnail')

        # Check playing status
        vc: Optional[VoiceClient] = discord.utils.get(
            self.bot.voice_clients, guild__id=guild_id)
        is_paused = vc and vc.is_paused()

        # Emoji depends on status
        status_emoji = "⏸️" if is_paused else "🎵"

        embed = Embed(
            title=f"{status_emoji} Now Playing",  # ← Динамический emoji
            description=f"### **[{title}]({url})**" if url else f"### **{title}**",
            color=0xf39c12 if is_paused else 0x1db954  # Оранжевый при паузе
        )

        if thumbnail:
            embed.set_image(url=thumbnail)

        progress = self.get_playback_progress(guild_id)
        if progress and duration > 0:
            elapsed_str = self.format_time(progress['elapsed'])
            duration_str = self.format_time(progress['duration'])
            bar = self.create_progress_bar(progress['percentage'], length=25)

            # Добавляем индикатор паузы
            # Adding pause indicator
            pause_indicator = " **(PAUSED)**" if is_paused else ""

            embed.add_field(
                name="",
                value=f"**`{elapsed_str}`** {bar} **`{duration_str}`**{pause_indicator}",
                inline=False
            )

        # Footer
        queue = self._get_queue(guild_id)
        footer_parts = []

        if queue:
            footer_parts.append(f"📋 {len(queue)} track(s) in queue")

        if track.get('requested_by'):
            footer_parts.append(
                f"Requested by {track['requested_by'].display_name}")

        if not is_paused:
            footer_parts.append("🔄 Auto-updating every 5s")

        if footer_parts:
            embed.set_footer(text=" • ".join(footer_parts))

        return embed

    async def cleanup_guild_messages(self, guild_id: int) -> None:
        """Очищает все now playing сообщения для гильдии"""
        if guild_id in self.now_playing_messages:
            for message in self.now_playing_messages[guild_id]:
                try:
                    await message.delete()
                except:
                    pass
            self.now_playing_messages[guild_id].clear()

    def format_time(self, seconds: float) -> str:
        """Formatting seconds in MM:SS"""
        if not seconds:
            return "0:00"
        seconds = int(seconds)
        minutes, secs = divmod(seconds, 60)
        return f"{minutes}:{secs:02d}"

    def create_progress_bar(self, percentage: float, length: int = 25) -> str:
        """Creating animated progress-bar"""
        percentage = max(0, min(100, percentage))
        filled = int(length * percentage / 100)

        # Different emojis depends on condition
        if percentage < 5:
            return '▱' * length
        elif percentage > 95:
            return '▰' * length
        else:
            # Используем разные символы для плавности
            # Using different symbols to create more smoothness moves
            bar_parts = []
            for i in range(length):
                if i < filled - 1:
                    bar_parts.append('▰')
                elif i == filled - 1:
                    bar_parts.append('🔘')
                else:
                    bar_parts.append('▱')
            return ''.join(bar_parts)

    def get_playback_progress(self, guild_id: int) -> Optional[Dict[str, float]]:
        """Получить прогресс воспроизведения"""
        if guild_id not in self.current_track:
            return None

        track = self.current_track[guild_id]
        start_time = track.get('start_time')
        duration = track.get('duration')

        if not start_time or not duration or duration == 0:
            return None

        # Check pause
        vc: Optional[VoiceClient] = discord.utils.get(
            self.bot.voice_clients, guild__id=guild_id)
        if vc and vc.is_paused() and 'paused_at' in track:
            # If paused, using saved time
            elapsed = track['paused_at']
        else:
            # Calculate the elapsed time
            elapsed = time.time() - start_time

        # Limit the elapsed track duration
        elapsed = min(elapsed, duration)

        return {
            'elapsed': elapsed,
            'duration': duration,
            'percentage': (elapsed / duration) * 100
        }

    def _get_queue(self, guild_id: int) -> List[Any]:
        """Safety get guild_id"""
        return self.vc_queues.get(guild_id, [])
