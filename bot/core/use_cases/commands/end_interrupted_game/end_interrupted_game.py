"""The bot ends a game it can no longer run: after a restart, or when it can no longer post in the channel."""

from bot.core.domain.game import EndReason
from bot.core.ports.driven.game_repository import GameRepository
from bot.core.ports.driven.round_repository import RoundRepository
from bot.core.ports.driving.commands.game import EndInterruptedGameRequest, EndInterruptedGameUseCase


class EndInterruptedGame(EndInterruptedGameUseCase):
    def __init__(self, *, games: GameRepository, rounds: RoundRepository) -> None:
        self._games = games
        self._rounds = rounds

    async def execute(self, request: EndInterruptedGameRequest) -> None:
        game = await self._games.get(request.game_id)
        if game is None or not game.running:
            return
        await self._games.save_end(game.end(EndReason.INTERRUPTED))
        # Its question on screen stays there; clicks on it are refused from now on.
        await self._rounds.close_open(game.game_id)
