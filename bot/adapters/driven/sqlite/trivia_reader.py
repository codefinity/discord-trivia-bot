"""Reads questions, games, rounds and scores with plain SQL (read side; driven adapter for the TriviaReader port).

The queries read the tables the write side defines in
adapters/driven/sqlalchemy/models.py, and build read models straight from the
rows. The connection is opened with PRAGMA query_only, so SQLite itself refuses
any write that slips in here.
"""

from datetime import UTC, datetime
from pathlib import Path
from typing import Self

import aiosqlite

from bot.core.domain.game import EndReason, GameStatus
from bot.core.domain.question import Choice, QuestionStatus
from bot.core.ports.driven.trivia_reader import TriviaReader
from bot.core.ports.driving.queries.curation import QuestionSummary
from bot.core.ports.driving.queries.game import AnswerResult, GameSummary, PlayerScore, RoundCard

# A question as asked in a game, with its game's channel and topic, and how many answered.
# Column order matches RoundCard's fields; get_round relies on it.
_ROUND_SQL = """
SELECT
    r.id, r.game_id, g.channel_id, g.topic, r.number,
    q.text, q.choice_a, q.choice_b, q.choice_c, q.choice_d, q.answer, q.hint, q.submitted_by,
    r.closed_at IS NOT NULL AS closed, r.winner_id,
    (SELECT COUNT(*) FROM answers AS a WHERE a.round_id = r.id) AS answers
FROM rounds AS r
JOIN games AS g ON g.id = r.game_id
JOIN questions AS q ON q.id = r.question_id
WHERE r.id = :round_id
"""

_ANSWER_SQL = """
SELECT a.round_id, a.user_id, a.choice, a.correct, r.winner_id
FROM answers AS a
JOIN rounds AS r ON r.id = a.round_id
WHERE a.round_id = :round_id AND a.user_id = :user_id
"""

# Column order matches GameSummary's fields; _to_game relies on it.
_GAME_SQL = """
SELECT
    g.id, g.guild_id, g.channel_id, g.topic, g.status, g.end_reason, g.started_by, g.ended_by,
    (SELECT COUNT(*) FROM rounds AS r WHERE r.game_id = g.id) AS questions_asked
FROM games AS g
"""
_ONE_GAME_SQL = _GAME_SQL + "WHERE g.id = :game_id"
_RUNNING_GAMES_SQL = _GAME_SQL + "WHERE g.status = 'running'\nORDER BY g.id"

# Points are the rounds a player won. Of two players with as many points, the
# one whose last point came in an earlier round reached that score first.
_LEADERBOARD_SQL = """
SELECT r.winner_id, COUNT(*) AS points
FROM rounds AS r
WHERE r.game_id = :game_id AND r.winner_id IS NOT NULL
GROUP BY r.winner_id
ORDER BY points DESC, MAX(r.number), r.winner_id
LIMIT :limit
"""

# Column order matches QuestionSummary's fields; _to_question relies on it.
_QUESTION_SQL = """
SELECT
    q.id, q.guild_id, q.topic, q.text, q.choice_a, q.choice_b, q.choice_c, q.choice_d, q.answer,
    q.hint, q.status, q.submitted_by, q.submitted_at, q.reviewed_by, q.reviewed_at
FROM questions AS q
"""
_ONE_QUESTION_SQL = _QUESTION_SQL + "WHERE q.id = :question_id"
_TOPIC_QUESTIONS_SQL = _QUESTION_SQL + "WHERE q.topic = :topic\nORDER BY q.id"


class SqliteTriviaReader(TriviaReader):
    def __init__(self, connection: aiosqlite.Connection) -> None:
        self._db = connection

    @classmethod
    async def open(cls, path: Path | str) -> Self:
        """Open the database file for reading. The write side must have created its tables first."""
        connection = await aiosqlite.connect(path)
        try:
            await connection.execute("PRAGMA query_only = ON")
        except BaseException:
            await connection.close()
            raise
        return cls(connection)

    async def close(self) -> None:
        await self._db.close()

    async def get_round(self, round_id: int) -> RoundCard | None:
        row = await self._one(_ROUND_SQL, {"round_id": round_id})
        if row is None:
            return None
        (
            round_id,
            game_id,
            channel_id,
            topic,
            number,
            text,
            a,
            b,
            c,
            d,
            answer,
            hint,
            submitted_by,
            closed,
            winner_id,
            answers,
        ) = row
        return RoundCard(
            round_id=round_id,
            game_id=game_id,
            channel_id=channel_id,
            topic=topic,
            number=number,
            text=text,
            choices=(a, b, c, d),
            answer=Choice(answer),
            hint=hint,
            submitted_by=submitted_by,
            closed=bool(closed),
            winner_id=winner_id,
            answers=answers,
        )

    async def get_answer(self, *, round_id: int, user_id: int) -> AnswerResult | None:
        row = await self._one(_ANSWER_SQL, {"round_id": round_id, "user_id": user_id})
        if row is None:
            return None
        round_id, user_id, choice, correct, winner_id = row
        return AnswerResult(
            round_id=round_id,
            user_id=user_id,
            choice=Choice(choice),
            correct=bool(correct),
            winner_id=winner_id,
        )

    async def get_game(self, game_id: int) -> GameSummary | None:
        row = await self._one(_ONE_GAME_SQL, {"game_id": game_id})
        return _to_game(row) if row is not None else None

    async def list_running_games(self) -> list[GameSummary]:
        return [_to_game(row) for row in await self._all(_RUNNING_GAMES_SQL, {})]

    async def leaderboard(self, game_id: int, limit: int) -> list[PlayerScore]:
        rows = await self._all(_LEADERBOARD_SQL, {"game_id": game_id, "limit": limit})
        return [PlayerScore(user_id=user_id, points=points) for user_id, points in rows]

    async def get_question(self, question_id: int) -> QuestionSummary | None:
        row = await self._one(_ONE_QUESTION_SQL, {"question_id": question_id})
        return _to_question(row) if row is not None else None

    async def list_questions(self, topic: str) -> list[QuestionSummary]:
        return [_to_question(row) for row in await self._all(_TOPIC_QUESTIONS_SQL, {"topic": topic})]

    async def _one(self, sql: str, parameters: dict) -> aiosqlite.Row | None:
        async with self._db.execute(sql, parameters) as cursor:
            return await cursor.fetchone()

    async def _all(self, sql: str, parameters: dict) -> list[aiosqlite.Row]:
        async with self._db.execute(sql, parameters) as cursor:
            return list(await cursor.fetchall())


def _to_game(row: aiosqlite.Row | tuple) -> GameSummary:
    game_id, guild_id, channel_id, topic, status, end_reason, started_by, ended_by, questions_asked = row
    return GameSummary(
        game_id=game_id,
        guild_id=guild_id,
        channel_id=channel_id,
        topic=topic,
        status=GameStatus(status),
        end_reason=EndReason(end_reason) if end_reason is not None else None,
        started_by=started_by,
        ended_by=ended_by,
        questions_asked=questions_asked,
    )


def _to_question(row: aiosqlite.Row | tuple) -> QuestionSummary:
    (
        question_id,
        guild_id,
        topic,
        text,
        a,
        b,
        c,
        d,
        answer,
        hint,
        status,
        submitted_by,
        submitted_at,
        reviewed_by,
        reviewed_at,
    ) = row
    return QuestionSummary(
        question_id=question_id,
        guild_id=guild_id,
        topic=topic,
        text=text,
        choices=(a, b, c, d),
        answer=Choice(answer),
        hint=hint,
        status=QuestionStatus(status),
        submitted_by=submitted_by,
        submitted_at=_utc(submitted_at),
        reviewed_by=reviewed_by,
        reviewed_at=_utc(reviewed_at) if reviewed_at is not None else None,
    )


def _utc(text: str) -> datetime:
    """SQLite keeps CURRENT_TIMESTAMP as text in UTC, such as '2026-12-20 09:30:00'."""
    return datetime.fromisoformat(text).replace(tzinfo=UTC)
