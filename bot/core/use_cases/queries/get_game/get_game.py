"""A game's state, for the game runner: whether it still runs, why it ended, how many questions it asked."""

from bot.core.domain.errors import NoGameRunning
from bot.core.ports.driven.trivia_reader import TriviaReader
from bot.core.ports.driving.queries.game import GameSummary, GetGameRequest, GetGameUseCase


class GetGame(GetGameUseCase):
    def __init__(self, *, reader: TriviaReader) -> None:
        self._reader = reader

    async def execute(self, request: GetGameRequest) -> GameSummary:
        game = await self._reader.get_game(request.game_id)
        if game is None:
            raise NoGameRunning
        return game
