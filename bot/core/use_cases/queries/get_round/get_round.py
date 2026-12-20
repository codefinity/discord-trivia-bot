"""The question card: a question as asked in a game, open or closed."""

from bot.core.domain.errors import QuestionClosed
from bot.core.ports.driven.trivia_reader import TriviaReader
from bot.core.ports.driving.queries.game import GetRoundRequest, GetRoundUseCase, RoundCard


class GetRound(GetRoundUseCase):
    def __init__(self, *, reader: TriviaReader) -> None:
        self._reader = reader

    async def execute(self, request: GetRoundRequest) -> RoundCard:
        card = await self._reader.get_round(request.round_id)
        if card is None:
            raise QuestionClosed
        return card
