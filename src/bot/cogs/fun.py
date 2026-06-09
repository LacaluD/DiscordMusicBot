"""Fun slash commands: random member choice and team generation tools."""

from __future__ import annotations

import asyncio
import secrets
import time
from typing import Optional, List, Dict, Any, Callable, cast

import discord
from discord import Embed
from discord.ext import commands
from discord import app_commands

from src.utils.checks import (
    slash_check_guild_only,
    slash_check_user_in_voice,
    slash_check_user_same_channel_as_bot,
)


class TeamRerollView(discord.ui.View):
    """View with a reroll button for team generation messages"""

    def __init__(
        self,
        guild_id: int,
        handle_reroll_button: Callable[..., Any],
        timeout: float = 900.0,
    ) -> None:
        """Initialize the per-guild reroll button view."""
        super().__init__(timeout=timeout)
        self.guild_id = guild_id
        self.handle_reroll_button = handle_reroll_button

    @discord.ui.button(label="Reroll", style=discord.ButtonStyle.primary, emoji="🔁")
    async def reroll_button(
        self, interaction: discord.Interaction, _button: discord.ui.Button
    ) -> None:
        """Trigger a reroll using the guild session bound to this view."""
        await self.handle_reroll_button(interaction, expected_guild_id=self.guild_id)


class FunCog(commands.Cog):
    """Cog with entertainment and team-splitting commands."""

    def __init__(self, bot: commands.Bot):
        """Initialize fun cog state and dependencies."""
        self.bot = bot
        self.team_session: Dict[int, Dict[str, Any]] = {}
        self._rng = secrets.SystemRandom()

    @app_commands.checks.cooldown(1, 4.0, key=lambda i: (i.guild_id, i.user.id))
    @app_commands.command(name="random", description="Choses random voice chat member")
    @app_commands.check(slash_check_guild_only)
    @app_commands.check(slash_check_user_in_voice)
    @app_commands.check(slash_check_user_same_channel_as_bot)
    async def random_member_in_voice(self, interaction: discord.Interaction) -> None:
        """Joke method to choose one voice chat memeber out of all members in voice chat"""
        member = cast(discord.Member, interaction.user)
        voice_state = member.voice
        if voice_state is None or voice_state.channel is None:
            return
        voice_channel = voice_state.channel

        # Exclude command caller; prefer non-bots.
        candidates = [
            member
            for member in voice_channel.members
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
            await response_message.edit(content=f"🎡 Spinning the wheel{dots}")
            progress = i / (frame_count - 1)
            delay = start_delay + (end_delay - start_delay) * progress
            await asyncio.sleep(delay)

        selected_member = self._rng.choice(candidates)

        await response_message.edit(
            content=f"🏆 Randomly chosen member: **{selected_member.display_name}**"
        )

    @app_commands.checks.cooldown(1, 8.0, key=lambda i: (i.guild_id, i.user.id))
    @app_commands.command(
        name="create_teams", description="Create n teams with same qty of members"
    )
    @app_commands.describe(
        teams_qty="Qty of teams to create",
        mode="Team creation mode",
        team_size="Members limit in each team (optional)",
    )
    @app_commands.choices(
        mode=[
            app_commands.Choice(name="create", value="create"),
            app_commands.Choice(name="draft", value="draft"),
        ]
    )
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
        member = cast(discord.Member, interaction.user)
        voice_state = member.voice
        if voice_state is None or voice_state.channel is None:
            return
        voice_channel = voice_state.channel

        active_members = [member for member in voice_channel.members if not member.bot]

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

        self._rng.shuffle(active_members)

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
            guild = cast(discord.Guild, interaction.guild)
            channel = cast(discord.TextChannel, interaction.channel)

            message: discord.Message = await interaction.followup.send(
                embed=embed,
                view=self._create_team_reroll_view(guild.id),
                wait=True,
            )
            self._save_team_session(
                guild_id=guild.id,
                teams_qty=teams_qty,
                mode="create",
                team_size=max_per_team,
                members=active_members,
                channel_id=channel.id,
                message_id=message.id,
            )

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
        guild = cast(discord.Guild, interaction.guild)

        view = self._create_team_reroll_view(guild.id)
        message: discord.Message
        if target_message is not None:
            await target_message.edit(embed=embed, view=view)
            message = target_message
        else:
            message = await interaction.followup.send(embed=embed, view=view, wait=True)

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
            title_prefix=(
                "✅ Draft Complete" if source == "create_teams" else "🔁 Draft Rerolled"
            ),
            progress_text=f"{assigned_count}/{len(members)} members placed",
        )
        guild = cast(discord.Guild, interaction.guild)
        await message.edit(
            embed=final_embed, view=self._create_team_reroll_view(guild.id)
        )

        channel = cast(discord.TextChannel, interaction.channel)
        self._save_team_session(
            guild_id=guild.id,
            teams_qty=teams_qty,
            mode="draft",
            team_size=team_size,
            members=members,
            channel_id=channel.id,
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
            color=0x2ECC71 if is_final else 0x3498DB,
        )

        def _format_member_block(members: List[discord.Member]) -> str:
            """Render a team's members in a compact, readable multiline block."""
            if not members:
                return "- *(empty)*"

            # Extra spacing between rows for better readability in embeds.
            rows = [
                f"`{idx}.` **{member.display_name}**"
                for idx, member in enumerate(members, start=1)
            ]
            text = "\n\n".join(rows)
            if len(text) > 1000:
                text = text[:997] + "..."
            return text

        mode_text = "Draft" if mode == "draft" else "Create"
        capacity_text = str(team_size) if team_size is not None else "Unlimited"
        embed.description = (
            f"**Mode:** {mode_text}\n"
            f"**Teams:** {teams_qty}\n"
            f"**Team size:** {capacity_text}"
        )

        if progress_text:
            embed.add_field(name="Progress", value=f"`{progress_text}`", inline=False)

        for idx, team in enumerate(teams, start=1):
            names = _format_member_block(team)
            embed.add_field(
                name=f"Team {idx}  •  {len(team)} member(s)",
                value=names,
                inline=False,
            )

        if leftovers:
            leftovers_rows = [
                f"`{idx}.` **{member.display_name}**"
                for idx, member in enumerate(leftovers, start=1)
            ]
            leftovers_text = "\n\n".join(leftovers_rows)
            if len(leftovers_text) > 1000:
                leftovers_text = leftovers_text[:997] + "..."
            embed.add_field(
                name=f"Left without team ({len(leftovers)})",
                value=leftovers_text,
                inline=False,
            )

        return embed

    def _create_team_reroll_view(self, guild_id: int) -> TeamRerollView:
        """Create per-guild reroll button view for team embeds"""
        return TeamRerollView(
            guild_id=guild_id, handle_reroll_button=self.handle_reroll_button
        )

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

    async def _reroll_teams_from_session(
        self,
        interaction: discord.Interaction,
        target_message: Optional[discord.Message] = None,
    ) -> None:
        """Reroll teams using stored guild session and optionally update existing message"""
        guild = cast(discord.Guild, interaction.guild)
        guild_id = guild.id
        session = self.team_session[guild_id]
        teams_qty = session["teams_qty"]
        selected_mode = session["mode"]
        max_per_team = session.get("team_size")

        member = cast(discord.Member, interaction.user)
        voice_state = member.voice
        if voice_state is None or voice_state.channel is None:
            return
        voice_channel = voice_state.channel
        active_members = [member for member in voice_channel.members if not member.bot]

        if len(active_members) < 2:
            await interaction.followup.send(
                "⚠️ Need at least 2 non-bot members in voice channel.",
                ephemeral=True,
            )
            return

        self._rng.shuffle(active_members)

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
        message: discord.Message
        if target_message is not None:
            await target_message.edit(embed=embed, view=view)
            message = target_message
        else:
            message = await interaction.followup.send(embed=embed, view=view, wait=True)

        channel = cast(discord.TextChannel, interaction.channel)
        self._save_team_session(
            guild_id=guild_id,
            teams_qty=teams_qty,
            mode=selected_mode,
            team_size=max_per_team,
            members=active_members,
            channel_id=channel.id,
            message_id=message.id,
        )

    async def handle_reroll_button(
        self, interaction: discord.Interaction, expected_guild_id: int
    ) -> None:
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
        target_message = (
            interaction.message
            if isinstance(interaction.message, discord.Message)
            else None
        )
        await self._reroll_teams_from_session(
            interaction, target_message=target_message
        )


async def setup(bot: commands.Bot) -> None:
    """Register the fun cog on bot startup."""
    await bot.add_cog(FunCog(bot))
