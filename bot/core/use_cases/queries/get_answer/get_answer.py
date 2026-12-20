"""What a member is told after clicking a choice: right or wrong, and whether it won them the point."""

from bot.core.domain.errors import NotAnswered
from bot.core.ports.driven.trivia_reader import TriviaReader
from bot.core.ports.driving.queries.game import AnswerResult, GetAnswerRequest, GetAnswerUseCase


class GetAnswer(GetAnswerUseCase):
    def __init__(self, *, reader: TriviaReader) -> None:
        self._reader = reader

    async def execute(self, request: GetAnswerRequest) -> AnswerResult:
        answer = await self._reader.get_answer(round_id=request.round_id, user_id=request.user_id)
        if answer is None:
            raise NotAnswered
        return answer
