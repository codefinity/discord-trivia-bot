"""The review card: an admin approves a pending question, so its topic's channels start to ask it, or rejects it."""

from bot.core.domain.errors import QuestionNotFound, QuestionNotPending
from bot.core.ports.driven.chat_platform import ChatPlatform
from bot.core.ports.driven.question_repository import QuestionRepository
from bot.core.ports.driving.commands.curation import ReviewQuestionRequest, ReviewQuestionUseCase
from bot.core.use_cases.access import require_admin


class ReviewQuestion(ReviewQuestionUseCase):
    def __init__(
        self,
        *,
        platform: ChatPlatform,
        questions: QuestionRepository,
        admin_channel_ids: frozenset[int],
    ) -> None:
        self._platform = platform
        self._questions = questions
        self._admin_channel_ids = admin_channel_ids

    async def execute(self, request: ReviewQuestionRequest) -> None:
        question = await self._questions.get(request.question_id)
        # A question that came with the bot has no server, and was approved when it was added.
        if question is None or question.guild_id is None:
            raise QuestionNotFound
        # The question's own server decides, where it was contributed.
        await require_admin(
            self._platform, self._admin_channel_ids, guild_id=question.guild_id, user_id=request.actor_id
        )
        reviewed = question.review(request.verdict, request.actor_id)  # QuestionNotPending
        if not await self._questions.save_review(reviewed):
            # Another admin reviewed it in the meantime; their review stands.
            current = await self._questions.get(request.question_id)
            raise QuestionNotPending(current.status if current is not None else reviewed.status)
