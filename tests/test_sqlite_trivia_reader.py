"""The read side (plain SQL) against tables that the write side (SQLAlchemy) created and filled.

This also checks that the read side's SQL still matches the schema in
adapters/driven/sqlalchemy/models.py.
"""

import asyncio
import sqlite3
from datetime import UTC, datetime, timedelta

import pytest

from bot.adapters.driven.sqlalchemy.database import Database
from bot.adapters.driven.sqlite.trivia_reader import SqliteTriviaReader
from bot.core.domain.game import EndReason, GameStatus
from bot.core.domain.question import Choice, QuestionStatus
from bot.core.ports.driving.queries.game import AnswerResult, PlayerScore
from tests.test_sqlalchemy_store import ADMIN_ID, CHANNEL_ID, GUILD_ID, MEMBER_ID, OTHER_CHANNEL_ID, OTHER_MEMBER_ID, Write


def run_with_reader(path, steps):
    """Fill the database through the write side, then run steps(write, reader)."""

    async def run():
        database = await Database.open(path)
        reader = await SqliteTriviaReader.open(path)
        try:
            return await steps(Write(database), reader)
        finally:
            await reader.close()
            await database.close()

    return asyncio.run(run())


def test_get_round_shows_the_question_its_game_and_how_it_went(tmp_path):
    async def steps(write, reader):
        question_id = await write.question()
        game_id = await write.game()
        round_id = await write.rounds.add(game_id=game_id, question_id=question_id)
        open_card = await reader.get_round(round_id)
        await write.rounds.record_answer(round_id=round_id, user_id=OTHER_MEMBER_ID, choice=Choice.B, correct=False)
        await write.rounds.record_answer(round_id=round_id, user_id=MEMBER_ID, choice=Choice.A, correct=True)
        await write.rounds.award(round_id=round_id, user_id=MEMBER_ID)
        return game_id, open_card, await reader.get_round(round_id), await reader.get_round(round_id + 1)

    game_id, open_card, won, missing = run_with_reader(tmp_path / "bot.db", steps)

    assert (open_card.game_id, open_card.channel_id, open_card.topic, open_card.number) == (game_id, CHANNEL_ID, "Literature", 1)
    assert (open_card.text, open_card.choices, open_card.answer, open_card.hint) == (
        "Who wrote Emma?",
        ("Austen", "Brontë", "Eliot", "Shelley"),
        Choice.A,
        "Persuasion",
    )
    assert (open_card.submitted_by, open_card.closed, open_card.winner_id, open_card.answers) == (MEMBER_ID, False, None, 0)
    assert (won.closed, won.winner_id, won.answers) == (True, MEMBER_ID, 2)
    assert missing is None


def test_get_answer_says_whether_it_was_right_and_who_won(tmp_path):
    async def steps(write, reader):
        game_id = await write.game()
        round_id = await write.rounds.add(game_id=game_id, question_id=await write.question())
        await write.rounds.record_answer(round_id=round_id, user_id=OTHER_MEMBER_ID, choice=Choice.D, correct=False)
        await write.rounds.record_answer(round_id=round_id, user_id=MEMBER_ID, choice=Choice.A, correct=True)
        await write.rounds.award(round_id=round_id, user_id=MEMBER_ID)
        return (
            round_id,
            await reader.get_answer(round_id=round_id, user_id=OTHER_MEMBER_ID),
            await reader.get_answer(round_id=round_id, user_id=MEMBER_ID),
            await reader.get_answer(round_id=round_id, user_id=ADMIN_ID),
        )

    round_id, wrong, right, none = run_with_reader(tmp_path / "bot.db", steps)

    assert wrong == AnswerResult(round_id, OTHER_MEMBER_ID, Choice.D, correct=False, winner_id=MEMBER_ID)
    assert right == AnswerResult(round_id, MEMBER_ID, Choice.A, correct=True, winner_id=MEMBER_ID)
    assert right.won and not wrong.won
    assert none is None


def test_games_show_their_state_and_how_many_questions_they_asked(tmp_path):
    async def steps(write, reader):
        question_id = await write.question()
        first, second = await write.game(), await write.game(OTHER_CHANNEL_ID, topic="Science")
        for _ in range(3):
            await write.rounds.add(game_id=first, question_id=question_id)
        game = await write.games.get(first)
        before = await reader.list_running_games()
        await write.games.save_end(game.stop(MEMBER_ID))
        return first, second, before, await reader.list_running_games(), await reader.get_game(first), await reader.get_game(999)

    first, second, before, after, stopped, missing = run_with_reader(tmp_path / "bot.db", steps)

    assert [game.game_id for game in before] == [first, second]
    assert [game.game_id for game in after] == [second]
    assert (stopped.guild_id, stopped.channel_id, stopped.topic, stopped.started_by) == (GUILD_ID, CHANNEL_ID, "Literature", MEMBER_ID)
    assert (stopped.status, stopped.end_reason, stopped.ended_by, stopped.questions_asked) == (
        GameStatus.ENDED,
        EndReason.STOPPED,
        MEMBER_ID,
        3,
    )
    assert after[0].end_reason is None and after[0].questions_asked == 0
    assert missing is None


def test_the_leaderboard_ranks_points_then_who_reached_them_first_and_stops_at_the_limit(tmp_path):
    async def steps(write, reader):
        question_id = await write.question()
        game_id, other_game = await write.game(), await write.game(OTHER_CHANNEL_ID)
        winners = [MEMBER_ID, OTHER_MEMBER_ID, OTHER_MEMBER_ID, MEMBER_ID, ADMIN_ID, None]
        for winner in winners:
            round_id = await write.rounds.add(game_id=game_id, question_id=question_id)
            if winner is not None:
                await write.rounds.record_answer(round_id=round_id, user_id=winner, choice=Choice.A, correct=True)
                await write.rounds.award(round_id=round_id, user_id=winner)
            await write.rounds.close(round_id)
        return await reader.leaderboard(game_id, 5), await reader.leaderboard(game_id, 2), await reader.leaderboard(other_game, 5)

    top, top_two, other = run_with_reader(tmp_path / "bot.db", steps)

    assert top == [PlayerScore(OTHER_MEMBER_ID, 2), PlayerScore(MEMBER_ID, 2), PlayerScore(ADMIN_ID, 1)]
    assert top_two == top[:2]
    assert other == []


def test_questions_come_with_their_review_and_times_in_utc(tmp_path):
    async def steps(write, reader):
        approved = await write.question()
        pending = await write.question(text="Who wrote Persuasion?", status=QuestionStatus.PENDING)
        await write.question(topic="Science", text="What is H2O?")
        return (
            await reader.get_question(approved),
            await reader.get_question(pending),
            await reader.list_questions("Literature"),
            await reader.get_question(999),
        )

    approved, pending, literature, missing = run_with_reader(tmp_path / "bot.db", steps)

    now = datetime.now(UTC)
    assert (approved.guild_id, approved.topic, approved.answer, approved.status, approved.reviewed_by) == (
        GUILD_ID,
        "Literature",
        Choice.A,
        QuestionStatus.APPROVED,
        ADMIN_ID,
    )
    assert approved.submitted_at.tzinfo is UTC and abs(now - approved.submitted_at) < timedelta(minutes=1)
    assert approved.reviewed_at is not None and approved.reviewed_at.tzinfo is UTC
    assert (pending.status, pending.reviewed_by, pending.reviewed_at) == (QuestionStatus.PENDING, None, None)
    assert [question.text for question in literature] == ["Who wrote Emma?", "Who wrote Persuasion?"]
    assert missing is None


def test_the_read_side_cannot_write(tmp_path):
    async def steps(write, reader):
        await write.question()
        with pytest.raises(sqlite3.OperationalError):
            await reader._db.execute("DELETE FROM questions")

    run_with_reader(tmp_path / "bot.db", steps)
