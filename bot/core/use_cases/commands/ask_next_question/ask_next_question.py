"""The game runner asks the channel's next question: the series goes in order, and starts again after the last."""

from bot.core.domain.game import EndReason
from bot.core.ports.driven.game_repository import GameRepository
from bot.core.ports.driven.question_repository import QuestionRepository
from bot.core.ports.driven.round_repository import RoundRepository
from bot.core.ports.driving.commands.game import AskNextQuestionRequest, AskNextQuestionUseCase


class AskNextQuestion(AskNextQuestionUseCase):
    def __init__(
        self, *, games: GameRepository, questions: QuestionRepository, rounds: RoundRepository
    ) -> None:
        self._games = games
        self._questions = questions
        self._rounds = rounds

    async def execute(self, request: AskNextQuestionRequest) -> int | None:
        game = await self._games.get(request.game_id)
        if game is None or not game.running:
            return None
        # The series belongs to the channel, so it carries on where the
        # channel's last game left off, whoever starts the next one.
        question = await self._questions.next_in_series(topic=game.topic, channel_id=game.channel_id)
        if question is None:
            # StartGame checks there is one; this happens only if the topic
            # lost its questions since, which approved questions never do.
            await self._games.save_end(game.end(EndReason.NO_QUESTIONS))
            return None
        # None if the game was stopped since it was read: nothing is asked.
        return await self._rounds.add(game_id=game.game_id, question_id=question.question_id)
