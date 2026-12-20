"""/trivia contribute: a member contributes a question to the channel's topic. It waits for an admin."""

from collections.abc import Mapping

from bot.core.domain.errors import NoAdminChannel
from bot.core.domain.question import NewQuestion, clean_choices, clean_hint, clean_text
from bot.core.ports.driven.chat_platform import ChatPlatform
from bot.core.ports.driven.question_repository import QuestionRepository
from bot.core.ports.driving.commands.curation import SubmitQuestionRequest, SubmitQuestionUseCase
from bot.core.use_cases.access import admin_channel, require_trivia_channel, require_viewer


class SubmitQuestion(SubmitQuestionUseCase):
    def __init__(
        self,
        *,
        platform: ChatPlatform,
        questions: QuestionRepository,
        topic_channels: Mapping[int, str],
        admin_channel_ids: frozenset[int],
    ) -> None:
        self._platform = platform
        self._questions = questions
        self._topic_channels = topic_channels
        self._admin_channel_ids = admin_channel_ids

    async def execute(self, request: SubmitQuestionRequest) -> int:
        channel, topic = await require_trivia_channel(self._platform, self._topic_channels, request.channel_id)
        # Only a member who can see the channel may add to its topic.
        await require_viewer(self._platform, channel, request.actor_id)
        # The review card goes to the server's admin channel; without one,
        # the question would wait forever.
        if await admin_channel(self._platform, self._admin_channel_ids, channel.guild_id) is None:
            raise NoAdminChannel
        return await self._questions.add(
            NewQuestion(
                guild_id=channel.guild_id,
                topic=topic,
                text=clean_text(request.text),
                choices=clean_choices(request.choices),
                answer=request.answer,
                hint=clean_hint(request.hint),
                submitted_by=request.actor_id,
            )
        )
