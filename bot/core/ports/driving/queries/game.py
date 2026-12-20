"""Query ports for playing: what the question cards, the answers, the scores and the game's end show."""

from abc import ABC, abstractmethod
from dataclasses import dataclass

from bot.core.domain.game import EndReason, GameStatus
from bot.core.domain.question import Choice, Choices


@dataclass(frozen=True)
class GetRoundRequest:
    round_id: int


@dataclass(frozen=True)
class GetAnswerRequest:
    user_id: int
    round_id: int


@dataclass(frozen=True)
class GetGameRequest:
    game_id: int


@dataclass(frozen=True)
class GetLeaderboardRequest:
    game_id: int


@dataclass(frozen=True)
class ListRunningGamesRequest:
    pass


@dataclass(frozen=True)
class RoundCard:
    """A question as asked in a game: what its card shows while it is open, and once it has closed."""

    round_id: int
    game_id: int
    channel_id: int
    topic: str
    number: int
    """Its place in the game: 1 for the game's first question."""
    text: str
    choices: Choices
    answer: Choice
    """The correct choice. The card reveals it only once the question has closed."""
    hint: str
    submitted_by: int
    """The Discord user ID of the member who contributed the question."""
    closed: bool
    winner_id: int | None
    """The member who answered correctly first, or None."""
    answers: int
    """How many members answered, right or wrong."""


@dataclass(frozen=True)
class AnswerResult:
    """A member's answer to a question, and whether it won them the point."""

    round_id: int
    user_id: int
    choice: Choice
    correct: bool
    winner_id: int | None
    """Who won the point, if anyone has yet: this member, or someone faster."""

    @property
    def won(self) -> bool:
        return self.winner_id == self.user_id


@dataclass(frozen=True)
class GameSummary:
    game_id: int
    guild_id: int
    channel_id: int
    topic: str
    status: GameStatus
    end_reason: EndReason | None
    started_by: int
    ended_by: int | None
    questions_asked: int


@dataclass(frozen=True)
class PlayerScore:
    user_id: int
    points: int
    """How many questions of the game they answered correctly first."""


class GetRoundUseCase(ABC):
    @abstractmethod
    async def execute(self, request: GetRoundRequest) -> RoundCard:
        """Return the question's card. Raises QuestionClosed if there is no such round."""


class GetAnswerUseCase(ABC):
    @abstractmethod
    async def execute(self, request: GetAnswerRequest) -> AnswerResult:
        """Return the member's answer to the question. Raises NotAnswered if they have not answered it."""


class GetGameUseCase(ABC):
    @abstractmethod
    async def execute(self, request: GetGameRequest) -> GameSummary:
        """Return the game: whether it is running, why it ended, how many questions it asked.

        Raises NoGameRunning if there is no such game.
        """


class GetLeaderboardUseCase(ABC):
    @abstractmethod
    async def execute(self, request: GetLeaderboardRequest) -> list[PlayerScore]:
        """Return the game's top players (LEADERBOARD_SIZE at most), most points first.

        Of two players with as many points, the one who reached that score first comes first.
        """


class ListRunningGamesUseCase(ABC):
    @abstractmethod
    async def execute(self, request: ListRunningGamesRequest) -> list[GameSummary]:
        """Return every game still running, in the order they started."""
