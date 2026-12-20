"""Write side: port for storing games: which channel plays, who started it, and how it ended."""

from abc import ABC, abstractmethod

from bot.core.domain.game import Game, NewGame


class GameRepository(ABC):
    @abstractmethod
    async def start(self, game: NewGame) -> int | None:
        """Save a new running game, record when it started, and return its ID.

        Return None, and change nothing, if the channel has a game running
        already: a channel plays one game at a time.
        """

    @abstractmethod
    async def get(self, game_id: int) -> Game | None:
        """Return the game, or None if there is none with this ID."""

    @abstractmethod
    async def running_in(self, channel_id: int) -> Game | None:
        """Return the channel's running game, or None if it has none."""

    @abstractmethod
    async def save_end(self, game: Game) -> bool:
        """Save that the game ended (its reason, and who stopped it), and record that it ended now.

        Return False, and change nothing, if the stored game has already ended:
        it was stopped, or ended, in the meantime.
        """
