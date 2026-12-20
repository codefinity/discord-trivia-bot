"""Stores the questions asked in games, and their answers, with SQLAlchemy (write side; RoundRepository port).

Each change is a single statement whose WHERE makes the check and the change
one step, so two clicks, or a click and the clock, cannot both win.
"""

from sqlalchemy import BigInteger, Boolean, Integer, String, exists, func, insert, literal, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker
from sqlalchemy.orm import aliased

from bot.adapters.driven.sqlalchemy.models import AnswerRow, GameRow, RoundRow
from bot.core.domain.game import GameStatus, Round
from bot.core.domain.question import Choice
from bot.core.ports.driven.round_repository import RoundRepository


class SqlAlchemyRoundRepository(RoundRepository):
    def __init__(self, sessions: async_sessionmaker[AsyncSession]) -> None:
        self._sessions = sessions

    async def add(self, *, game_id: int, question_id: int) -> int | None:
        earlier = aliased(RoundRow)
        next_number = (
            select(func.coalesce(func.max(earlier.number), 0) + 1)
            .where(earlier.game_id == game_id)
            .scalar_subquery()
        )
        running = exists().where(GameRow.id == game_id, GameRow.status == GameStatus.RUNNING.value)
        statement = (
            insert(RoundRow)
            .from_select(
                ["game_id", "question_id", "number"],
                select(literal(game_id, Integer), literal(question_id, Integer), next_number).where(running),
            )
            .returning(RoundRow.id)
        )  # asked_at is filled in by the database default.
        async with self._sessions.begin() as session:
            return (await session.execute(statement)).scalar_one_or_none()

    async def get(self, round_id: int) -> Round | None:
        async with self._sessions() as session:
            row = await session.get(RoundRow, round_id)
            if row is None:
                return None
            return Round(
                round_id=row.id,
                game_id=row.game_id,
                question_id=row.question_id,
                number=row.number,
                closed=row.closed_at is not None,
                winner_id=row.winner_id,
            )

    async def record_answer(self, *, round_id: int, user_id: int, choice: Choice, correct: bool) -> bool:
        still_open = exists().where(RoundRow.id == round_id, RoundRow.closed_at.is_(None))
        statement = insert(AnswerRow).from_select(
            ["round_id", "user_id", "choice", "correct"],
            select(
                literal(round_id, Integer),
                literal(user_id, BigInteger),
                literal(choice.value, String),
                literal(correct, Boolean),
            ).where(still_open),
        )  # answered_at is filled in by the database default.
        try:
            async with self._sessions.begin() as session:
                result = await session.execute(statement)
                return result.rowcount == 1  # 0 if the round has closed
        except IntegrityError:
            # The primary key (round_id, user_id): they answered already.
            return False

    async def award(self, *, round_id: int, user_id: int) -> bool:
        statement = (
            update(RoundRow)
            .where(RoundRow.id == round_id, RoundRow.closed_at.is_(None))
            .values(winner_id=user_id, closed_at=func.current_timestamp())
            .execution_options(synchronize_session=False)
        )
        async with self._sessions.begin() as session:
            return (await session.execute(statement)).rowcount == 1

    async def close(self, round_id: int) -> None:
        await self._close(RoundRow.id == round_id)

    async def close_open(self, game_id: int) -> None:
        await self._close(RoundRow.game_id == game_id)

    async def _close(self, which) -> None:
        statement = (
            update(RoundRow)
            .where(which, RoundRow.closed_at.is_(None))
            .values(closed_at=func.current_timestamp())
            .execution_options(synchronize_session=False)
        )
        async with self._sessions.begin() as session:
            await session.execute(statement)

    async def unanswered_in_a_row(self, game_id: int) -> int:
        # The rounds after the last one anybody answered, right or wrong.
        answered = aliased(RoundRow)
        last_answered = (
            select(func.coalesce(func.max(answered.number), 0))
            .join(AnswerRow, AnswerRow.round_id == answered.id)
            .where(answered.game_id == game_id)
            .scalar_subquery()
        )
        statement = (
            select(func.count())
            .select_from(RoundRow)
            .where(RoundRow.game_id == game_id, RoundRow.number > last_answered)
        )
        async with self._sessions() as session:
            return (await session.execute(statement)).scalar_one()
