"""The review card: a contributed question as admins see it, and the admin channel it goes to."""

from bot.core.domain.errors import QuestionNotFound
from bot.core.ports.driven.chat_platform import ChatPlatform
from bot.core.ports.driven.trivia_reader import TriviaReader
from bot.core.ports.driving.queries.curation import GetReviewCardRequest, GetReviewCardUseCase, ReviewCard
from bot.core.use_cases.access import admin_channel, is_admin


class GetReviewCard(GetReviewCardUseCase):
    def __init__(
        self, *, platform: ChatPlatform, reader: TriviaReader, admin_channel_ids: frozenset[int]
    ) -> None:
        self._platform = platform
        self._reader = reader
        self._admin_channel_ids = admin_channel_ids

    async def execute(self, request: GetReviewCardRequest) -> ReviewCard:
        question = await self._reader.get_question(request.question_id)
        if question is None or question.guild_id is None:
            raise QuestionNotFound  # None, or it came with the bot and was never reviewed.
        # The contributor, to post the card, or an admin, to redraw it after a
        # review. Anyone else need not know the question exists, nor its answer.
        if request.actor_id != question.submitted_by and not await is_admin(
            self._platform, self._admin_channel_ids, guild_id=question.guild_id, user_id=request.actor_id
        ):
            raise QuestionNotFound
        admins = await admin_channel(self._platform, self._admin_channel_ids, question.guild_id)
        return ReviewCard(question=question, admin_channel_id=admins.channel_id if admins is not None else None)
