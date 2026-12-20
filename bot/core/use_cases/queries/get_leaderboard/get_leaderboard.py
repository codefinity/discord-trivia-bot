"""The scores: a game's top five players, shown after every ten questions and when it ends."""

from bot.core.domain.game import LEADERBOARD_SIZE
from bot.core.ports.driven.trivia_reader import TriviaReader
from bot.core.ports.driving.queries.game import GetLeaderboardRequest, GetLeaderboardUseCase, PlayerScore


class GetLeaderboard(GetLeaderboardUseCase):
    def __init__(self, *, reader: TriviaReader) -> None:
        self._reader = reader

    async def execute(self, request: GetLeaderboardRequest) -> list[PlayerScore]:
        return await self._reader.leaderboard(request.game_id, LEADERBOARD_SIZE)
