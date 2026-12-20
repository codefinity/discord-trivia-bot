"""/trivia start: a member starts a game of the channel's topic."""

from collections.abc import Mapping

from bot.core.domain.errors import GameAlreadyRunning, NoQuestions
from bot.core.domain.game import NewGame
from bot.core.ports.driven.chat_platform import ChatPlatform
from bot.core.ports.driven.game_repository import GameRepository
from bot.core.ports.driven.question_repository import QuestionRepository
from bot.core.ports.driving.commands.game import StartGameRequest, StartGameUseCase
from bot.core.use_cases.access import require_trivia_channel, require_viewer


class StartGame(StartGameUseCase):
    def __init__(
        self,
        *,
        platform: ChatPlatform,
        games: GameRepository,
        questions: QuestionRepository,
        topic_channels: Mapping[int, str],
    ) -> None:
        self._platform = platform
        self._games = games
        self._questions = questions
        self._topic_channels = topic_channels

    async def execute(self, request: StartGameRequest) -> int:
        channel, topic = await require_trivia_channel(self._platform, self._topic_channels, request.channel_id)
        await require_viewer(self._platform, channel, request.actor_id)
        # A game with nothing to ask would end at once: say so instead.
        if await self._questions.next_in_series(topic=topic, channel_id=channel.channel_id) is None:
            raise NoQuestions(topic)
        game_id = await self._games.start(
            NewGame(
                guild_id=channel.guild_id,
                channel_id=channel.channel_id,
                topic=topic,
                started_by=request.actor_id,
            )
        )
        if game_id is None:
            raise GameAlreadyRunning  # One game per channel; the database allows only one running.
        return game_id
