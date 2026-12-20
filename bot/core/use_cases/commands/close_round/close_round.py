"""The game runner closes a question when its time is up, and the game stops if nobody has been answering."""

from bot.core.domain.game import EndReason, is_abandoned
from bot.core.ports.driven.game_repository import GameRepository
from bot.core.ports.driven.round_repository import RoundRepository
from bot.core.ports.driving.commands.game import CloseRoundRequest, CloseRoundUseCase


class CloseRound(CloseRoundUseCase):
    def __init__(self, *, games: GameRepository, rounds: RoundRepository) -> None:
        self._games = games
        self._rounds = rounds

    async def execute(self, request: CloseRoundRequest) -> None:
        round_ = await self._rounds.get(request.round_id)
        if round_ is None:
            return
        # A won question is closed already; this changes nothing then.
        await self._rounds.close(round_.round_id)
        game = await self._games.get(round_.game_id)
        if game is None or not game.running:
            return
        # Counted from the rounds themselves, so closing twice counts once.
        if is_abandoned(await self._rounds.unanswered_in_a_row(game.game_id)):
            await self._games.save_end(game.end(EndReason.UNANSWERED))
