"""The database schema, as SQLAlchemy ORM models (write side).

The write side owns the schema: Database.open creates any missing table from
these models each time the bot starts. The read side (adapters/driven/sqlite/)
reads the same tables with plain SQL, so a change here must be made there too;
tests/test_sqlite_trivia_reader.py runs that SQL against these tables.

Discord IDs (snowflakes) are BIGINT: they fit in a signed 64-bit integer,
which is what both SQLite and Postgres use for BIGINT. Times are UTC, set by
the database with CURRENT_TIMESTAMP so they all have the same format.
"""

from datetime import datetime
from enum import StrEnum

from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
    func,
)
from sqlalchemy import text as sql
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

from bot.core.domain.game import EndReason, GameStatus
from bot.core.domain.question import (
    CHOICE_MAX_LENGTH,
    HINT_MAX_LENGTH,
    QUESTION_MAX_LENGTH,
    TOPIC_MAX_LENGTH,
    Choice,
    QuestionStatus,
)


def _one_of(column: str, values: type[StrEnum]) -> str:
    return f"{column} IN ({', '.join(repr(value.value) for value in values)})"


def _length(column: str, maximum: int) -> str:
    return f"length({column}) BETWEEN 1 AND {maximum}"


class Base(DeclarativeBase):
    pass


class QuestionRow(Base):
    """One row for each question, whatever its review: contributed by a member, or added by the seed script."""

    __tablename__ = "questions"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    # The server it was contributed in, whose admins review it. NULL for the
    # questions the seed script added (and approved at once); nobody can
    # review those (ReviewQuestion refuses them).
    guild_id: Mapped[int | None] = mapped_column(BigInteger)
    topic: Mapped[str] = mapped_column(String(TOPIC_MAX_LENGTH))  # as named in TOPIC_CHANNELS
    text: Mapped[str] = mapped_column(Text)
    choice_a: Mapped[str] = mapped_column(Text)
    choice_b: Mapped[str] = mapped_column(Text)
    choice_c: Mapped[str] = mapped_column(Text)
    choice_d: Mapped[str] = mapped_column(Text)
    answer: Mapped[str] = mapped_column(String(1))  # a Choice value: the correct one
    hint: Mapped[str] = mapped_column(Text)
    status: Mapped[str] = mapped_column(String(16))  # a QuestionStatus value
    submitted_by: Mapped[int] = mapped_column(BigInteger)  # Discord user ID
    submitted_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.current_timestamp())
    reviewed_by: Mapped[int | None] = mapped_column(BigInteger)  # Discord user ID of the admin
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime)

    __table_args__ = (
        CheckConstraint(_one_of("status", QuestionStatus), name="ck_questions_status"),
        CheckConstraint(_one_of("answer", Choice), name="ck_questions_answer"),
        CheckConstraint(_length("topic", TOPIC_MAX_LENGTH), name="ck_questions_topic"),
        CheckConstraint(_length("text", QUESTION_MAX_LENGTH), name="ck_questions_text"),
        CheckConstraint(
            " AND ".join(_length(f"choice_{c.lower()}", CHOICE_MAX_LENGTH) for c in Choice),
            name="ck_questions_choices",
        ),
        CheckConstraint(_length("hint", HINT_MAX_LENGTH), name="ck_questions_hint"),
        # A question has a reviewer and a review time exactly when it is no longer pending.
        CheckConstraint(
            "(status = 'pending' AND reviewed_by IS NULL AND reviewed_at IS NULL)"
            " OR (status <> 'pending' AND reviewed_by IS NOT NULL AND reviewed_at IS NOT NULL)",
            name="ck_questions_review",
        ),
        # Finding a topic's approved questions, in order.
        Index("ix_questions_topic_status", "topic", "status"),
    )


class GameRow(Base):
    """One row for each game played in a trivia channel, from /trivia start until it ended."""

    __tablename__ = "games"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    guild_id: Mapped[int] = mapped_column(BigInteger)
    channel_id: Mapped[int] = mapped_column(BigInteger)
    topic: Mapped[str] = mapped_column(String(TOPIC_MAX_LENGTH))  # the channel's topic when it started
    status: Mapped[str] = mapped_column(String(16))  # a GameStatus value
    end_reason: Mapped[str | None] = mapped_column(String(16))  # an EndReason value, once ended
    started_by: Mapped[int] = mapped_column(BigInteger)  # Discord user ID
    started_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.current_timestamp())
    ended_by: Mapped[int | None] = mapped_column(BigInteger)  # who used /trivia stop
    ended_at: Mapped[datetime | None] = mapped_column(DateTime)

    __table_args__ = (
        CheckConstraint(_one_of("status", GameStatus), name="ck_games_status"),
        CheckConstraint(f"end_reason IS NULL OR {_one_of('end_reason', EndReason)}", name="ck_games_end_reason"),
        # A game has an end reason and an end time exactly when it has ended.
        CheckConstraint(
            "(status = 'running' AND end_reason IS NULL AND ended_at IS NULL)"
            " OR (status = 'ended' AND end_reason IS NOT NULL AND ended_at IS NOT NULL)",
            name="ck_games_end",
        ),
        # Who stopped it is known exactly when a member stopped it.
        CheckConstraint(
            "(end_reason = 'stopped' AND ended_by IS NOT NULL)"
            " OR (COALESCE(end_reason, '') <> 'stopped' AND ended_by IS NULL)",
            name="ck_games_ended_by",
        ),
        # One running game per channel: a second /trivia start fails here.
        Index(
            "ux_games_running_channel_id",
            "channel_id",
            unique=True,
            sqlite_where=sql("status = 'running'"),
            postgresql_where=sql("status = 'running'"),
        ),
        # Finding the channel's games, for the last question it asked.
        Index("ix_games_channel_id", "channel_id"),
    )


class RoundRow(Base):
    """One row for each question asked in a game: when, until when, and who won the point."""

    __tablename__ = "rounds"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    game_id: Mapped[int] = mapped_column(ForeignKey("games.id"))
    question_id: Mapped[int] = mapped_column(ForeignKey("questions.id"))
    number: Mapped[int] = mapped_column(Integer)  # 1 for the game's first question
    asked_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.current_timestamp())
    closed_at: Mapped[datetime | None] = mapped_column(DateTime)  # NULL while open for answers
    winner_id: Mapped[int | None] = mapped_column(BigInteger)  # Discord user ID: the first correct answer

    __table_args__ = (
        # Also finds a game's rounds.
        UniqueConstraint("game_id", "number", name="uq_rounds_game_id_number"),
        CheckConstraint("number >= 1", name="ck_rounds_number"),
        # A won question is closed.
        CheckConstraint("winner_id IS NULL OR closed_at IS NOT NULL", name="ck_rounds_winner"),
        # Finding the rounds that asked a question.
        Index("ix_rounds_question_id", "question_id"),
    )


class AnswerRow(Base):
    """A member's answer to a question asked in a game. One try each: the primary key allows one row."""

    __tablename__ = "answers"

    round_id: Mapped[int] = mapped_column(ForeignKey("rounds.id"), primary_key=True)
    user_id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    choice: Mapped[str] = mapped_column(String(1))  # a Choice value
    correct: Mapped[bool] = mapped_column(Boolean)
    answered_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.current_timestamp())

    __table_args__ = (CheckConstraint(_one_of("choice", Choice), name="ck_answers_choice"),)
