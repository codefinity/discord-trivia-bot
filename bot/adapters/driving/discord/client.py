"""The Discord client: receives events and interactions from Discord and hands them to the core (driving adapter)."""

import logging
from collections.abc import Mapping

import discord
from discord import app_commands

from bot.adapters.driving.discord.ui.commands import trivia
from bot.adapters.driving.discord.ui.contribute import CardButton, SentDrafts
from bot.adapters.driving.discord.ui.game import (
    AnswerButton,
    GameRunners,
    announce_interrupted,
    end_interrupted_games,
)
from bot.adapters.driving.discord.ui.messages import report_failure
from bot.adapters.driving.discord.ui.permissions import CHAT_CHANNELS, lacks_access, missing_permissions
from bot.adapters.driving.discord.ui.review import ReviewButton, check_admin_channels
from bot.adapters.driving.discord.use_cases import DiscordUseCases

log = logging.getLogger(__name__)


class TriviaClient(discord.Client):
    def __init__(
        self,
        *,
        topic_channels: Mapping[int, str],
        admin_channel_ids: frozenset[int],
        question_seconds: float,
    ) -> None:
        intents = discord.Intents.none()
        intents.guilds = True  # servers and their channels
        # Privileged (turned on in the Developer Portal): every member's roles,
        # to check what they can see, from the cache instead of asking Discord
        # at every click.
        intents.members = True
        super().__init__(intents=intents)
        self.topic_channels = topic_channels  # channel ID -> its topic
        # Where each server's admins review contributions (ui/review.py).
        self.admin_channel_ids = admin_channel_ids
        self.question_seconds = question_seconds
        self.tree = app_commands.CommandTree(self)
        self.tree.add_command(trivia)
        self.tree.error(self._on_app_command_error)
        # The games playing now, one runner per channel (ui/game.py).
        self.games = GameRunners()
        # The /trivia contribute cards already submitted, so a second click doesn't submit them again.
        self.sent_drafts = SentDrafts()
        self._interrupted: list[int] = []
        self._use_cases: DiscordUseCases | None = None

    # The use cases need a ChatPlatform, which needs this client, so main.py
    # sets them after creating the client instead of passing them in.
    @property
    def use_cases(self) -> DiscordUseCases:
        if self._use_cases is None:
            raise RuntimeError("main.py must set use_cases before the bot starts")
        return self._use_cases

    @use_cases.setter
    def use_cases(self, use_cases: DiscordUseCases) -> None:
        self._use_cases = use_cases

    async def setup_hook(self) -> None:
        # Handle clicks on every button (A to D, the contribute card's, Approve
        # and Reject), including those sent before a restart.
        self.add_dynamic_items(AnswerButton, CardButton, ReviewButton)
        # A game lives in this process: those still running were cut off when
        # the bot stopped. End them before anyone can start a new one; their
        # channels are told once the bot is connected (on_ready).
        self._interrupted = await end_interrupted_games(self)
        # Register /trivia with Discord. It replaces the bot's global commands
        # with the ones in the tree, so it is safe to run on every start.
        await self.tree.sync()

    async def on_ready(self) -> None:
        # Also called after Discord drops the connection and the bot reconnects.
        for channel_id, topic in sorted(self.topic_channels.items()):
            channel = self.get_channel(channel_id)
            if not isinstance(channel, CHAT_CHANNELS):
                log.error(
                    "Trivia channel %s in TOPIC_CHANNELS is not a text or voice channel the bot can see",
                    channel_id,
                )
                continue
            missing = missing_permissions(channel)
            if missing:
                log.warning("Can't play %s trivia: %s.", topic, lacks_access(channel, missing))
            else:
                log.info("Playing %s trivia in %r in %r", topic, channel.name, channel.guild.name)
        # Where the review cards of contributions go.
        check_admin_channels(self)
        interrupted, self._interrupted = self._interrupted, []
        await announce_interrupted(self, interrupted)

    async def close(self) -> None:
        await self.games.close()
        await super().close()

    async def _on_app_command_error(
        self, interaction: discord.Interaction, error: app_commands.AppCommandError
    ) -> None:
        original = error.original if isinstance(error, app_commands.CommandInvokeError) else error
        await report_failure(interaction, original)
