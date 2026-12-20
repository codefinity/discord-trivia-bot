"""The games still running, which the bot ends at start-up: a restart interrupted them."""

from bot.core.ports.driven.trivia_reader import TriviaReader
from bot.core.ports.driving.queries.game import GameSummary, ListRunningGamesRequest, ListRunningGamesUseCase


class ListRunningGames(ListRunningGamesUseCase):
    def __init__(self, *, reader: TriviaReader) -> None:
        self._reader = reader

    async def execute(self, request: ListRunningGamesRequest) -> list[GameSummary]:
        return await self._reader.list_running_games()
