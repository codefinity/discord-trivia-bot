"""A member clicks one of a question's four choices: one try each, and the first correct answer wins the point."""

from bot.core.domain.errors import AlreadyAnswered, CannotViewChannel, QuestionClosed
from bot.core.ports.driven.chat_platform import ChatPlatform
from bot.core.ports.driven.game_repository import GameRepository
from bot.core.ports.driven.question_repository import QuestionRepository
from bot.core.ports.driven.round_repository import RoundRepository
from bot.core.ports.driving.commands.game import AnswerQuestionRequest, AnswerQuestionUseCase


class AnswerQuestion(AnswerQuestionUseCase):
    def __init__(
        self,
        *,
        platform: ChatPlatform,
        games: GameRepository,
        questions: QuestionRepository,
        rounds: RoundRepository,
    ) -> None:
        self._platform = platform
        self._games = games
        self._questions = questions
        self._rounds = rounds

    async def execute(self, request: AnswerQuestionRequest) -> None:
        round_ = await self._rounds.get(request.round_id)
        if round_ is None:
            raise QuestionClosed  # A button from a database that no longer has it.
        game = await self._games.get(round_.game_id)
        if game is None:
            raise QuestionClosed
        # The buttons are in the channel, but a click proves nothing by itself.
        access = await self._platform.member_access(
            guild_id=game.guild_id, channel_id=game.channel_id, user_id=request.user_id
        )
        if not access.can_view_channel:
            raise CannotViewChannel
        if round_.closed:
            raise QuestionClosed
        question = await self._questions.get(round_.question_id)
        if question is None:
            raise QuestionClosed
        correct = question.is_correct(request.choice)
        if not await self._rounds.record_answer(
            round_id=round_.round_id, user_id=request.user_id, choice=request.choice, correct=correct
        ):
            # Either they answered already, or the question closed a moment ago.
            current = await self._rounds.get(round_.round_id)
            raise QuestionClosed if current is None or current.closed else AlreadyAnswered
        if correct:
            # Of two correct answers at once, the database lets only the first
            # close the round; the other is recorded as correct, without the point.
            await self._rounds.award(round_id=round_.round_id, user_id=request.user_id)
