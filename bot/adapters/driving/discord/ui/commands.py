"""The /trivia command, with its subcommands: /trivia start, /trivia stop and /trivia contribute.

Discord shows the subcommands as soon as a member types /trivia. Each one
works only in a trivia channel; the core refuses the others.
"""

import discord
from discord import app_commands

from bot.adapters.driving.discord.ui.contribute import contribute
from bot.adapters.driving.discord.ui.game import start_game, stop_game

trivia = app_commands.Group(
    name="trivia",
    description="Play trivia in this channel, or contribute a question to its topic.",
    guild_only=True,
)


@trivia.command(name="start", description="Start a trivia game of this channel's topic.")
async def start(interaction: discord.Interaction) -> None:
    await start_game(interaction)


@trivia.command(name="stop", description="Stop this channel's trivia game (if you started it, or are an admin).")
async def stop(interaction: discord.Interaction) -> None:
    await stop_game(interaction)


@trivia.command(name="contribute", description="Contribute a question to this channel's topic. An admin reviews it.")
async def contribute_command(interaction: discord.Interaction) -> None:
    await contribute(interaction)
