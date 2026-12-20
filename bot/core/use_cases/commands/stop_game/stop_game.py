"""/trivia stop: the member who started the channel's game, or an admin, stops it."""

from collections.abc import Mapping

from bot.core.domain.errors import CannotStopGame, NoGameRunning
from bot.core.ports.driven.chat_platform import ChatPlatform
from bot.core.ports.driven.game_repository import GameRepository
from bot.core.ports.driven.round_repository import RoundRepository
from bot.core.ports.driving.commands.game import StopGameRequest, StopGameUseCase
from bot.core.use_cases.access import is_admin, require_trivia_channel


class StopGame(StopGameUseCase):
    def __init__(
        self,
        *,
        platform: ChatPlatform,
        games: GameRepository,
        rounds: RoundRepository,
        topic_channels: Mapping[int, str],
        admin_channel_ids: frozenset[int],
    ) -> None:
        self._platform = platform
        self._games = games
        self._rounds = rounds
        self._topic_channels = topic_channels
        self._admin_channel_ids = admin_channel_ids

    async def execute(self, request: StopGameRequest) -> int:
        channel, _ = await require_trivia_channel(self._platform, self._topic_channels, request.channel_id)
        game = await self._games.running_in(channel.channel_id)
        if game is None:
            raise NoGameRunning
        # Anyone else could spoil a game they are not playing; admins can end any game.
        if request.actor_id != game.started_by and not await is_admin(
            self._platform, self._admin_channel_ids, guild_id=game.guild_id, user_id=request.actor_id
        ):
            raise CannotStopGame
        if not await self._games.save_end(game.stop(request.actor_id)):
            raise NoGameRunning  # It ended in the meantime, by another stop or by itself.
        # Late clicks on the question on screen are refused from now on.
        await self._rounds.close_open(game.game_id)
        return game.game_id
