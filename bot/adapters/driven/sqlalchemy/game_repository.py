"""Stores games with the SQLAlchemy ORM (write side; driven adapter for the GameRepository port)."""

from sqlalchemy import func, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from bot.adapters.driven.sqlalchemy.models import GameRow
from bot.core.domain.game import EndReason, Game, GameStatus, NewGame
from bot.core.ports.driven.game_repository import GameRepository


class SqlAlchemyGameRepository(GameRepository):
    def __init__(self, sessions: async_sessionmaker[AsyncSession]) -> None:
        self._sessions = sessions

    async def start(self, game: NewGame) -> int | None:
        row = GameRow(
            guild_id=game.guild_id,
            channel_id=game.channel_id,
            topic=game.topic,
            status=GameStatus.RUNNING.value,
            started_by=game.started_by,
        )  # started_at is filled in by the database default.
        try:
            async with self._sessions.begin() as session:
                session.add(row)
                await session.flush()  # assigns the ID
                return row.id
        except IntegrityError:
            # The unique index on running games' channels: the channel has one.
            return None

    async def get(self, game_id: int) -> Game | None:
        async with self._sessions() as session:
            row = await session.get(GameRow, game_id)
            return _to_game(row) if row is not None else None

    async def running_in(self, channel_id: int) -> Game | None:
        statement = select(GameRow).where(
            GameRow.channel_id == channel_id, GameRow.status == GameStatus.RUNNING.value
        )
        async with self._sessions() as session:
            row = (await session.scalars(statement)).first()
            return _to_game(row) if row is not None else None

    async def save_end(self, game: Game) -> bool:
        # The WHERE on status makes the check and the change one step: of a
        # stop and a game ending by itself at once, only the first counts.
        statement = (
            update(GameRow)
            .where(GameRow.id == game.game_id, GameRow.status == GameStatus.RUNNING.value)
            .values(
                status=game.status.value,
                end_reason=game.end_reason.value if game.end_reason is not None else None,
                ended_by=game.ended_by,
                ended_at=func.current_timestamp(),
            )
            .execution_options(synchronize_session=False)
        )
        async with self._sessions.begin() as session:
            result = await session.execute(statement)
            return result.rowcount == 1


def _to_game(row: GameRow) -> Game:
    return Game(
        game_id=row.id,
        guild_id=row.guild_id,
        channel_id=row.channel_id,
        topic=row.topic,
        started_by=row.started_by,
        status=GameStatus(row.status),
        end_reason=EndReason(row.end_reason) if row.end_reason is not None else None,
        ended_by=row.ended_by,
    )
