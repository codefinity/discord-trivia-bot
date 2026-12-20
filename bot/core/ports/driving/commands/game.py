"""Command ports for playing: starting and stopping a game, asking its questions, answering them.

Members start, stop and answer. The game runner in the Discord adapter, which
keeps the time, asks each question and closes it; at start-up the bot ends the
games a restart interrupted.
"""

from abc import ABC, abstractmethod
from dataclasses import dataclass

from bot.core.domain.question import Choice


@dataclass(frozen=True)
class StartGameRequest:
    actor_id: int
    """The member who used /trivia start."""
    channel_id: int


@dataclass(frozen=True)
class StopGameRequest:
    actor_id: int
    """The member who used /trivia stop."""
    channel_id: int


@dataclass(frozen=True)
class AskNextQuestionRequest:
    game_id: int


@dataclass(frozen=True)
class AnswerQuestionRequest:
    user_id: int
    round_id: int
    choice: Choice


@dataclass(frozen=True)
class CloseRoundRequest:
    round_id: int


@dataclass(frozen=True)
class EndInterruptedGameRequest:
    game_id: int


class StartGameUseCase(ABC):
    @abstractmethod
    async def execute(self, request: StartGameRequest) -> int:
        """Start a game of the channel's topic, and return its ID.

        Raises NotATriviaChannel, CannotViewChannel unless the member can see
        the channel, NoQuestions if the topic has no approved question, and
        GameAlreadyRunning if the channel has a game running.
        """


class StopGameUseCase(ABC):
    @abstractmethod
    async def execute(self, request: StopGameRequest) -> int:
        """Stop the channel's game, close its open question, and return the game's ID.

        Raises NotATriviaChannel, NoGameRunning, and CannotStopGame unless the
        member started the game or is an admin of its server.
        """


class AskNextQuestionUseCase(ABC):
    @abstractmethod
    async def execute(self, request: AskNextQuestionRequest) -> int | None:
        """Ask the channel's next question in the series, and return the round's ID.

        Questions come in the order they were added, and after the last the
        series starts again from the first. Return None if the game has ended,
        or if its topic has no approved question left, which ends it.
        """


class AnswerQuestionUseCase(ABC):
    @abstractmethod
    async def execute(self, request: AnswerQuestionRequest) -> None:
        """Record the member's answer. The first correct answer wins the point, and closes the question.

        Raises QuestionClosed if the question is no longer open, CannotViewChannel
        unless the member can see the game's channel, and AlreadyAnswered if they
        have answered it already: one try each.
        """


class CloseRoundUseCase(ABC):
    @abstractmethod
    async def execute(self, request: CloseRoundRequest) -> None:
        """Close the question once its time is up (nothing changes if it is closed already).

        If nobody has answered the game's last MAX_UNANSWERED_IN_A_ROW questions,
        the game ends.
        """


class EndInterruptedGameUseCase(ABC):
    @abstractmethod
    async def execute(self, request: EndInterruptedGameRequest) -> None:
        """End a game the bot can no longer run (it restarted, or cannot post), and close its open question.

        Nothing changes if the game has ended already.
        """
