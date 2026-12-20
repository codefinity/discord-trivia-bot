"""Write side: port for storing the questions asked in each game (rounds), their answers and their winners."""

from abc import ABC, abstractmethod

from bot.core.domain.game import Round
from bot.core.domain.question import Choice


class RoundRepository(ABC):
    @abstractmethod
    async def add(self, *, game_id: int, question_id: int) -> int | None:
        """Record that the question is asked now, as the game's next one, and return the round's ID.

        Rounds are numbered from 1 in each game. Return None, and change
        nothing, if the game is no longer running.
        """

    @abstractmethod
    async def get(self, round_id: int) -> Round | None:
        """Return the round, or None if there is none with this ID."""

    @abstractmethod
    async def record_answer(self, *, round_id: int, user_id: int, choice: Choice, correct: bool) -> bool:
        """Record the user's answer to the round, and when they gave it.

        Return False, and change nothing, if the user has answered it already,
        or the round has closed.
        """

    @abstractmethod
    async def award(self, *, round_id: int, user_id: int) -> bool:
        """Make the user the round's winner, and close it now.

        Return False, and change nothing, if the round has closed already: for
        example, someone else won it a moment before.
        """

    @abstractmethod
    async def close(self, round_id: int) -> None:
        """Close the round now, without a winner. Nothing changes if it is closed already."""

    @abstractmethod
    async def close_open(self, game_id: int) -> None:
        """Close the game's open round, if it has one, without a winner."""

    @abstractmethod
    async def unanswered_in_a_row(self, game_id: int) -> int:
        """Return how many of the game's rounds, counting back from the last, nobody answered at all."""
