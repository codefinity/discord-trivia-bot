"""Replies and error handling shared by the Discord UI."""

import logging
from typing import TYPE_CHECKING, cast

import discord

from bot.core.domain.errors import (
    AlreadyAnswered,
    CannotStopGame,
    CannotViewChannel,
    DomainError,
    GameAlreadyRunning,
    InvalidChoices,
    InvalidHint,
    InvalidQuestion,
    NoAdminChannel,
    NoGameRunning,
    NoQuestions,
    NotAnAdmin,
    NotAnswered,
    NotATriviaChannel,
    QuestionClosed,
    QuestionNotFound,
    QuestionNotPending,
)
from bot.core.domain.question import CHOICE_MAX_LENGTH, HINT_MAX_LENGTH, QUESTION_MAX_LENGTH

if TYPE_CHECKING:
    from bot.adapters.driving.discord.client import TriviaClient

log = logging.getLogger(__name__)


def client_of(interaction: discord.Interaction) -> "TriviaClient":
    return cast("TriviaClient", interaction.client)


def explain(error: DomainError) -> str:
    """Tell the member, in plain words, why the bot refused."""
    match error:
        case NotATriviaChannel():
            return "This isn't a trivia channel. Use `/trivia` in one of the trivia channels instead."
        case CannotViewChannel():
            return "You can't see that channel, so you can't play or contribute there."
        case NoQuestions(topic=topic):
            return (
                f"There are no approved {topic} questions yet, so there's nothing to ask. "
                "Contribute one with `/trivia contribute`!"
            )
        case GameAlreadyRunning():
            return "A game is already running in this channel. Jump in, or use `/trivia stop` to end it."
        case NoGameRunning():
            return "There's no game running in this channel. Start one with `/trivia start`."
        case CannotStopGame():
            return "Only the member who started the game, or an admin, can stop it."
        case QuestionClosed():
            return "This question is over. Wait for the next one!"
        case AlreadyAnswered():
            return "You've already answered this question: one try each."
        case NotAnswered():
            return "You haven't answered this question."
        case InvalidQuestion():
            return f"The question must be 1 to {QUESTION_MAX_LENGTH} characters long, and not only spaces."
        case InvalidChoices():
            return f"Write four different choices, each 1 to {CHOICE_MAX_LENGTH} characters long."
        case InvalidHint():
            return f"The hint must be 1 to {HINT_MAX_LENGTH} characters long, and not only spaces."
        case NotAnAdmin():
            return (
                "Only admins can review questions: members who can see this server's admin channel, "
                "or who have the Manage Server permission."
            )
        case NoAdminChannel():
            return (
                "This server has no admin channel to review questions, so contributions are closed for "
                "now. Ask an admin to set one up."
            )
        case QuestionNotFound():
            return "I couldn't find that question."
        case QuestionNotPending(status=status):
            return f"That question has already been {status}."
        case _:
            return "I couldn't do that."


async def reply(interaction: discord.Interaction, message: str) -> None:
    """Send a reply only the member can see, whether or not the interaction was answered yet."""
    if interaction.response.is_done():
        await interaction.followup.send(message, ephemeral=True)
    else:
        await interaction.response.send_message(message, ephemeral=True)


async def refuse(interaction: discord.Interaction, error: DomainError) -> None:
    await reply(interaction, explain(error))


async def report_failure(interaction: discord.Interaction, error: Exception) -> None:
    """Log an unexpected error and tell the member something went wrong."""
    log.error("Handling an interaction failed", exc_info=error)
    try:
        await reply(interaction, "Something went wrong. Please try again.")
    except discord.HTTPException:
        log.warning("Could not tell the member that something went wrong", exc_info=True)
