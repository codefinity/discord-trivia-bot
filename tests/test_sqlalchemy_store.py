"""The write side (SQLAlchemy) against a real SQLite file: the series, one running game per channel, answers, races."""

import asyncio
from dataclasses import replace

import pytest
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError

from bot.adapters.driven.sqlalchemy.database import Database
from bot.adapters.driven.sqlalchemy.game_repository import SqlAlchemyGameRepository
from bot.adapters.driven.sqlalchemy.question_repository import SqlAlchemyQuestionRepository
from bot.adapters.driven.sqlalchemy.round_repository import SqlAlchemyRoundRepository
from bot.core.domain.game import EndReason, GameStatus, NewGame
from bot.core.domain.question import Choice, NewQuestion, QuestionStatus, Verdict

GUILD_ID = 1234567890123456789
CHANNEL_ID = 1234567890123456790
OTHER_CHANNEL_ID = 1234567890123456791
MEMBER_ID = 1234567890123456792
OTHER_MEMBER_ID = 1234567890123456793
ADMIN_ID = 1234567890123456794


class Write:
    def __init__(self, database: Database) -> None:
        self.database = database
        self.questions = SqlAlchemyQuestionRepository(database.sessions)
        self.games = SqlAlchemyGameRepository(database.sessions)
        self.rounds = SqlAlchemyRoundRepository(database.sessions)

    async def question(self, topic="Literature", text="Who wrote Emma?", status=QuestionStatus.APPROVED) -> int:
        question_id = await self.questions.add(
            NewQuestion(
                guild_id=GUILD_ID,
                topic=topic,
                text=text,
                choices=("Austen", "Brontë", "Eliot", "Shelley"),
                answer=Choice.A,
                hint="Persuasion",
                submitted_by=MEMBER_ID,
            )
        )
        if status is not QuestionStatus.PENDING:
            question = await self.questions.get(question_id)
            verdict = Verdict.APPROVE if status is QuestionStatus.APPROVED else Verdict.REJECT
            assert await self.questions.save_review(question.review(verdict, ADMIN_ID))
        return question_id

    async def game(self, channel_id=CHANNEL_ID, topic="Literature") -> int | None:
        return await self.games.start(NewGame(guild_id=GUILD_ID, channel_id=channel_id, topic=topic, started_by=MEMBER_ID))


def with_database(tmp_path, steps):
    async def run():
        database = await Database.open(tmp_path / "bot.db")
        try:
            return await steps(Write(database))
        finally:
            await database.close()

    return asyncio.run(run())


def test_a_question_round_trips_and_its_review_is_saved_once(tmp_path):
    async def steps(write):
        question_id = await write.question(status=QuestionStatus.PENDING)
        question = await write.questions.get(question_id)
        first = await write.questions.save_review(question.review(Verdict.APPROVE, ADMIN_ID))
        second = await write.questions.save_review(question.review(Verdict.REJECT, ADMIN_ID))
        return question, await write.questions.get(question_id), first, second

    pending, approved, first, second = with_database(tmp_path, steps)

    assert (pending.choices, pending.answer, pending.hint, pending.status) == (
        ("Austen", "Brontë", "Eliot", "Shelley"),
        Choice.A,
        "Persuasion",
        QuestionStatus.PENDING,
    )
    assert (approved.status, approved.reviewed_by, first, second) == (QuestionStatus.APPROVED, ADMIN_ID, True, False)


def test_the_series_follows_the_order_added_per_channel_and_starts_again(tmp_path):
    async def steps(write):
        first = await write.question()
        await write.question(status=QuestionStatus.PENDING)
        await write.question(topic="Science")
        second = await write.question(text="Who wrote Persuasion?")
        game_id = await write.game()
        asked = []
        for _ in range(3):
            question = await write.questions.next_in_series(topic="Literature", channel_id=CHANNEL_ID)
            round_id = await write.rounds.add(game_id=game_id, question_id=question.question_id)
            await write.rounds.close(round_id)
            asked.append(question.question_id)
        elsewhere = await write.questions.next_in_series(topic="Literature", channel_id=OTHER_CHANNEL_ID)
        none = await write.questions.next_in_series(topic="History", channel_id=CHANNEL_ID)
        return asked, [first, second, first], elsewhere.question_id, first, none

    asked, expected, elsewhere, first, none = with_database(tmp_path, steps)

    assert asked == expected
    assert elsewhere == first
    assert none is None


def test_a_channel_runs_one_game_at_a_time(tmp_path):
    async def steps(write):
        first = await write.game()
        second = await write.game()
        elsewhere = await write.game(OTHER_CHANNEL_ID)
        game = await write.games.get(first)
        ended = await write.games.save_end(game.stop(MEMBER_ID))
        ended_again = await write.games.save_end(game.end(EndReason.INTERRUPTED))
        again = await write.game()
        return first, second, elsewhere, ended, ended_again, again, await write.games.get(first), await write.games.running_in(CHANNEL_ID)

    first, second, elsewhere, ended, ended_again, again, stopped, running = with_database(tmp_path, steps)

    assert first is not None and second is None and elsewhere is not None
    assert (ended, ended_again) == (True, False)
    assert (stopped.status, stopped.end_reason, stopped.ended_by) == (GameStatus.ENDED, EndReason.STOPPED, MEMBER_ID)
    assert running.game_id == again


def test_rounds_are_numbered_per_game_and_only_while_it_runs(tmp_path):
    async def steps(write):
        question_id = await write.question()
        game_id, other_id = await write.game(), await write.game(OTHER_CHANNEL_ID)
        rounds = [await write.rounds.add(game_id=game_id, question_id=question_id) for _ in range(2)]
        other = await write.rounds.add(game_id=other_id, question_id=question_id)
        game = await write.games.get(game_id)
        await write.games.save_end(game.end(EndReason.UNANSWERED))
        after_end = await write.rounds.add(game_id=game_id, question_id=question_id)
        return [(await write.rounds.get(round_id)).number for round_id in rounds + [other]], after_end

    numbers, after_end = with_database(tmp_path, steps)

    assert numbers == [1, 2, 1]
    assert after_end is None


def test_one_answer_each_and_none_once_the_round_closes(tmp_path):
    async def steps(write):
        game_id = await write.game()
        round_id = await write.rounds.add(game_id=game_id, question_id=await write.question())
        first = await write.rounds.record_answer(round_id=round_id, user_id=MEMBER_ID, choice=Choice.B, correct=False)
        again = await write.rounds.record_answer(round_id=round_id, user_id=MEMBER_ID, choice=Choice.A, correct=True)
        await write.rounds.close(round_id)
        late = await write.rounds.record_answer(round_id=round_id, user_id=OTHER_MEMBER_ID, choice=Choice.A, correct=True)
        return first, again, late, await write.rounds.get(round_id)

    first, again, late, round_ = with_database(tmp_path, steps)

    assert (first, again, late) == (True, False, False)
    assert (round_.closed, round_.winner_id) == (True, None)


def test_only_the_first_award_wins_and_closes_the_round(tmp_path):
    async def steps(write):
        game_id = await write.game()
        round_id = await write.rounds.add(game_id=game_id, question_id=await write.question())
        for user_id in (MEMBER_ID, OTHER_MEMBER_ID):
            await write.rounds.record_answer(round_id=round_id, user_id=user_id, choice=Choice.A, correct=True)
        first = await write.rounds.award(round_id=round_id, user_id=MEMBER_ID)
        second = await write.rounds.award(round_id=round_id, user_id=OTHER_MEMBER_ID)
        return first, second, await write.rounds.get(round_id)

    first, second, round_ = with_database(tmp_path, steps)

    assert (first, second, round_.winner_id, round_.closed) == (True, False, MEMBER_ID, True)


def test_unanswered_rounds_are_counted_back_from_the_last(tmp_path):
    async def steps(write):
        question_id = await write.question()
        game_id = await write.game()
        counts = []
        for answered in (False, True, False, False, False):
            round_id = await write.rounds.add(game_id=game_id, question_id=question_id)
            if answered:
                await write.rounds.record_answer(round_id=round_id, user_id=MEMBER_ID, choice=Choice.C, correct=False)
            await write.rounds.close(round_id)
            counts.append(await write.rounds.unanswered_in_a_row(game_id))
        return counts

    assert with_database(tmp_path, steps) == [1, 0, 1, 2, 3]


def test_close_open_closes_only_that_games_open_round(tmp_path):
    async def steps(write):
        question_id = await write.question()
        game_id, other_id = await write.game(), await write.game(OTHER_CHANNEL_ID)
        here = await write.rounds.add(game_id=game_id, question_id=question_id)
        there = await write.rounds.add(game_id=other_id, question_id=question_id)
        await write.rounds.close_open(game_id)
        return (await write.rounds.get(here)).closed, (await write.rounds.get(there)).closed

    assert with_database(tmp_path, steps) == (True, False)


def test_the_schema_refuses_what_the_domain_never_writes(tmp_path):
    async def steps(write):
        question_id = await write.question()
        game_id = await write.game()
        bad = [
            f"UPDATE questions SET answer = 'E' WHERE id = {question_id}",
            f"UPDATE questions SET status = 'approved', reviewed_by = NULL WHERE id = {question_id}",
            f"UPDATE questions SET hint = '' WHERE id = {question_id}",
            f"UPDATE games SET status = 'ended' WHERE id = {game_id}",
            f"INSERT INTO rounds (game_id, question_id, number, winner_id) VALUES ({game_id}, {question_id}, 1, 5)",
            f"INSERT INTO rounds (game_id, question_id, number) VALUES (999, {question_id}, 1)",
        ]
        refused = []
        for statement in bad:
            try:
                async with write.database.sessions.begin() as session:
                    await session.execute(text(statement))
            except IntegrityError:
                refused.append(statement)
        return bad, refused

    bad, refused = with_database(tmp_path, steps)
    assert refused == bad


def test_reopening_the_database_keeps_everything(tmp_path):
    async def first(write):
        return await write.question()

    async def second(write):
        return await write.questions.get(question_id)

    question_id = with_database(tmp_path, first)
    assert with_database(tmp_path, second).question_id == question_id
