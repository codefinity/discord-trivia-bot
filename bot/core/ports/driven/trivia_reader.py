"""Read side: port for the read models the queries return.

The implementation reads the tables the write side keeps, with plain SQL, and
returns read models straight from the rows: no domain entities, and nothing is
ever changed (see docs/Architecture.md, Commands and Queries).
"""

from abc import ABC, abstractmethod

from bot.core.ports.driving.queries.curation import QuestionSummary
from bot.core.ports.driving.queries.game import AnswerResult, GameSummary, PlayerScore, RoundCard


class TriviaReader(ABC):
    @abstractmethod
    async def get_round(self, round_id: int) -> RoundCard | None:
        """Return the round with its question, or None if there is no such round."""

    @abstractmethod
    async def get_answer(self, *, round_id: int, user_id: int) -> AnswerResult | None:
        """Return the user's answer to the round, or None if they have not answered it."""

    @abstractmethod
    async def get_game(self, game_id: int) -> GameSummary | None:
        """Return the game, or None if there is no such game."""

    @abstractmethod
    async def list_running_games(self) -> list[GameSummary]:
        """Return the games still running, oldest first."""

    @abstractmethod
    async def leaderboard(self, game_id: int, limit: int) -> list[PlayerScore]:
        """Return the game's players with points, most first, at most limit of them.

        Of two players with as many points, the one who reached that score
        first (in an earlier round) comes first.
        """

    @abstractmethod
    async def get_question(self, question_id: int) -> QuestionSummary | None:
        """Return the question with its review, or None if there is no such question."""

    @abstractmethod
    async def list_questions(self, topic: str) -> list[QuestionSummary]:
        """Return the topic's questions, whatever their review, in the order they were added."""
