"""The trivia game: one channel plays its topic's questions, in series, until it is stopped or abandoned."""

from __future__ import annotations

from dataclasses import dataclass, replace
from enum import StrEnum

from bot.core.domain.errors import NoGameRunning

LEADERBOARD_EVERY = 10
"""The scores are shown after every this many questions of a game."""
LEADERBOARD_SIZE = 5
"""How many players the scores show: the top five."""
MAX_UNANSWERED_IN_A_ROW = 20
"""A game nobody answers for this many questions in a row stops by itself."""


class GameStatus(StrEnum):
    RUNNING = "running"
    ENDED = "ended"


class EndReason(StrEnum):
    """Why a game ended."""

    STOPPED = "stopped"
    """A member used /trivia stop."""
    UNANSWERED = "unanswered"
    """Nobody answered MAX_UNANSWERED_IN_A_ROW questions in a row."""
    NO_QUESTIONS = "no_questions"
    """The topic had no approved question left to ask."""
    INTERRUPTED = "interrupted"
    """The bot restarted, or could no longer post in the channel."""


@dataclass(frozen=True)
class NewGame:
    """A game as started, before the repository gives it an ID. It starts running."""

    guild_id: int
    channel_id: int
    topic: str
    """The channel's topic when the game started. Its questions are the ones asked."""
    started_by: int


@dataclass(frozen=True)
class Game:
    game_id: int
    guild_id: int
    channel_id: int
    topic: str
    started_by: int
    status: GameStatus
    end_reason: EndReason | None
    ended_by: int | None
    """Who stopped it with /trivia stop, or None."""

    @property
    def running(self) -> bool:
        return self.status is GameStatus.RUNNING

    def stop(self, member_id: int) -> Game:
        """Return the game stopped by the member, or raise NoGameRunning if it has already ended."""
        if not self.running:
            raise NoGameRunning
        return replace(self, status=GameStatus.ENDED, end_reason=EndReason.STOPPED, ended_by=member_id)

    def end(self, reason: EndReason) -> Game:
        """Return the game ended for a reason no member chose, or raise NoGameRunning if it has already ended."""
        if not self.running:
            raise NoGameRunning
        return replace(self, status=GameStatus.ENDED, end_reason=reason, ended_by=None)


@dataclass(frozen=True)
class Round:
    """One question asked in a game: open for answers until someone gets it, its time runs out, or the game ends."""

    round_id: int
    game_id: int
    question_id: int
    number: int
    """Its place in the game: 1 for the game's first question."""
    closed: bool
    winner_id: int | None
    """The member who answered correctly first, who wins the point. None if nobody did."""


def shows_leaderboard_after(number: int) -> bool:
    """Whether the scores are shown after the game's question with this number: after every tenth."""
    return number > 0 and number % LEADERBOARD_EVERY == 0


def is_abandoned(unanswered_in_a_row: int) -> bool:
    """Whether a game whose last questions nobody answered, this many in a row, should stop."""
    return unanswered_in_a_row >= MAX_UNANSWERED_IN_A_ROW
