"""Stores questions with the SQLAlchemy ORM (write side; driven adapter for the QuestionRepository port)."""

from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from bot.adapters.driven.sqlalchemy.models import GameRow, QuestionRow, RoundRow
from bot.core.domain.question import Choice, NewQuestion, Question, QuestionStatus
from bot.core.ports.driven.question_repository import QuestionRepository


class SqlAlchemyQuestionRepository(QuestionRepository):
    def __init__(self, sessions: async_sessionmaker[AsyncSession]) -> None:
        self._sessions = sessions

    async def add(self, question: NewQuestion) -> int:
        a, b, c, d = question.choices
        row = QuestionRow(
            guild_id=question.guild_id,
            topic=question.topic,
            text=question.text,
            choice_a=a,
            choice_b=b,
            choice_c=c,
            choice_d=d,
            answer=question.answer.value,
            hint=question.hint,
            status=QuestionStatus.PENDING.value,
            submitted_by=question.submitted_by,
        )  # submitted_at is filled in by the database default.
        async with self._sessions.begin() as session:
            session.add(row)
            await session.flush()  # assigns the ID
            return row.id

    async def get(self, question_id: int) -> Question | None:
        async with self._sessions() as session:
            row = await session.get(QuestionRow, question_id)
            return _to_question(row) if row is not None else None

    async def save_review(self, question: Question) -> bool:
        # The WHERE on status makes the check and the change one step, so two
        # admins reviewing at once cannot both succeed.
        statement = (
            update(QuestionRow)
            .where(QuestionRow.id == question.question_id, QuestionRow.status == QuestionStatus.PENDING.value)
            .values(
                status=question.status.value,
                reviewed_by=question.reviewed_by,
                reviewed_at=func.current_timestamp(),
            )
            .execution_options(synchronize_session=False)
        )
        async with self._sessions.begin() as session:
            result = await session.execute(statement)
            return result.rowcount == 1

    async def next_in_series(self, *, topic: str, channel_id: int) -> Question | None:
        # The question the channel asked last, in any of its games.
        last_asked = (
            select(RoundRow.question_id)
            .join(GameRow, GameRow.id == RoundRow.game_id)
            .where(GameRow.channel_id == channel_id)
            .order_by(RoundRow.id.desc())
            .limit(1)
            .scalar_subquery()
        )
        approved = (
            select(QuestionRow)
            .where(QuestionRow.topic == topic, QuestionRow.status == QuestionStatus.APPROVED.value)
            .order_by(QuestionRow.id)  # the order they were added
            .limit(1)
        )
        async with self._sessions() as session:
            row = (await session.scalars(approved.where(QuestionRow.id > func.coalesce(last_asked, 0)))).first()
            if row is None:
                # Past the last question (or none asked yet): start the series again.
                row = (await session.scalars(approved)).first()
            return _to_question(row) if row is not None else None


def _to_question(row: QuestionRow) -> Question:
    return Question(
        question_id=row.id,
        guild_id=row.guild_id,
        topic=row.topic,
        text=row.text,
        choices=(row.choice_a, row.choice_b, row.choice_c, row.choice_d),
        answer=Choice(row.answer),
        hint=row.hint,
        submitted_by=row.submitted_by,
        status=QuestionStatus(row.status),
        reviewed_by=row.reviewed_by,
    )
