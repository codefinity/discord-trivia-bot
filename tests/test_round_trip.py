"""Every feature end to end, through main.build_use_cases, on the real database adapters.

Commands go through the write side (SQLAlchemy) and queries through the read
side (plain SQL), on one SQLite file, as when the bot runs. Only Discord is faked.
"""

import asyncio

import pytest

from bot.adapters.driven.sqlalchemy.database import Database
from bot.adapters.driven.sqlalchemy.game_repository import SqlAlchemyGameRepository
from bot.adapters.driven.sqlalchemy.question_repository import SqlAlchemyQuestionRepository
from bot.adapters.driven.sqlalchemy.round_repository import SqlAlchemyRoundRepository
from bot.adapters.driven.sqlite.trivia_reader import SqliteTriviaReader
from bot.core.domain.errors import AlreadyAnswered, GameAlreadyRunning, NoQuestions, QuestionClosed
from bot.core.domain.game import MAX_UNANSWERED_IN_A_ROW, EndReason, GameStatus
from bot.core.domain.question import Choice, Verdict
from bot.core.ports.driving.commands.curation import ReviewQuestionRequest, SubmitQuestionRequest
from bot.core.ports.driving.commands.game import (
    AnswerQuestionRequest,
    AskNextQuestionRequest,
    CloseRoundRequest,
    EndInterruptedGameRequest,
    StartGameRequest,
    StopGameRequest,
)
from bot.core.ports.driving.queries.curation import GetReviewCardRequest
from bot.core.ports.driving.queries.game import (
    GetAnswerRequest,
    GetGameRequest,
    GetLeaderboardRequest,
    GetRoundRequest,
    ListRunningGamesRequest,
    PlayerScore,
)
from main import build_use_cases
from tests.fakes import (
    ADMIN_CHANNEL_ID,
    ADMIN_CHANNEL_IDS,
    ADMIN_ID,
    LIT_CHANNEL_ID,
    MEMBER_ID,
    OTHER_LIT_CHANNEL_ID,
    OTHER_MEMBER_ID,
    THIRD_MEMBER_ID,
    TOPIC_CHANNELS,
    FakeChatPlatform,
)


def test_contribute_approve_play_score_and_stop(tmp_path):
    async def run():
        path = tmp_path / "bot.db"
        database = await Database.open(path)
        reader = await SqliteTriviaReader.open(path)
        try:
            bot = build_use_cases(
                platform=FakeChatPlatform(),
                questions=SqlAlchemyQuestionRepository(database.sessions),
                games=SqlAlchemyGameRepository(database.sessions),
                rounds=SqlAlchemyRoundRepository(database.sessions),
                reader=reader,
                topic_channels=TOPIC_CHANNELS,
                admin_channel_ids=ADMIN_CHANNEL_IDS,
            )

            # Nothing to ask yet.
            with pytest.raises(NoQuestions):
                await bot.start_game.execute(StartGameRequest(actor_id=MEMBER_ID, channel_id=LIT_CHANNEL_ID))

            # A member contributes two questions; an admin approves them.
            async def contribute(text, answer):
                return await bot.submit_question.execute(
                    SubmitQuestionRequest(
                        actor_id=OTHER_MEMBER_ID,
                        channel_id=OTHER_LIT_CHANNEL_ID,
                        text=text,
                        choices=("Austen", "Brontë", "Eliot", "Shelley"),
                        answer=answer,
                        hint="An English novelist.",
                    )
                )

            first, second = await contribute("Who wrote Emma?", Choice.A), await contribute("Who wrote Middlemarch?", Choice.C)
            card = await bot.get_review_card.execute(GetReviewCardRequest(actor_id=OTHER_MEMBER_ID, question_id=first))
            assert card.admin_channel_id == ADMIN_CHANNEL_ID
            for question_id in (first, second):
                await bot.review_question.execute(
                    ReviewQuestionRequest(actor_id=ADMIN_ID, question_id=question_id, verdict=Verdict.APPROVE)
                )

            # A game in another Literature channel asks them, in series.
            game_id = await bot.start_game.execute(StartGameRequest(actor_id=MEMBER_ID, channel_id=LIT_CHANNEL_ID))
            with pytest.raises(GameAlreadyRunning):
                await bot.start_game.execute(StartGameRequest(actor_id=OTHER_MEMBER_ID, channel_id=LIT_CHANNEL_ID))

            round_id = await bot.ask_next_question.execute(AskNextQuestionRequest(game_id=game_id))
            shown = await bot.get_round.execute(GetRoundRequest(round_id=round_id))
            assert (shown.text, shown.number, shown.closed) == ("Who wrote Emma?", 1, False)

            async def answer(user_id, choice):
                await bot.answer_question.execute(AnswerQuestionRequest(user_id=user_id, round_id=round_id, choice=choice))

            await answer(THIRD_MEMBER_ID, Choice.B)
            with pytest.raises(AlreadyAnswered):
                await answer(THIRD_MEMBER_ID, Choice.A)
            await answer(MEMBER_ID, Choice.A)
            with pytest.raises(QuestionClosed):
                await answer(OTHER_MEMBER_ID, Choice.A)
            result = await bot.get_answer.execute(GetAnswerRequest(user_id=MEMBER_ID, round_id=round_id))
            assert result.won
            await bot.close_round.execute(CloseRoundRequest(round_id=round_id))  # The runner; changes nothing.

            # The second question times out; the third starts the series again.
            round_id = await bot.ask_next_question.execute(AskNextQuestionRequest(game_id=game_id))
            assert (await bot.get_round.execute(GetRoundRequest(round_id=round_id))).text == "Who wrote Middlemarch?"
            await bot.close_round.execute(CloseRoundRequest(round_id=round_id))
            round_id = await bot.ask_next_question.execute(AskNextQuestionRequest(game_id=game_id))
            assert (await bot.get_round.execute(GetRoundRequest(round_id=round_id))).text == "Who wrote Emma?"

            scores = await bot.get_leaderboard.execute(GetLeaderboardRequest(game_id=game_id))
            assert scores == [PlayerScore(MEMBER_ID, 1)]

            await bot.stop_game.execute(StopGameRequest(actor_id=MEMBER_ID, channel_id=LIT_CHANNEL_ID))
            game = await bot.get_game.execute(GetGameRequest(game_id=game_id))
            assert (game.status, game.end_reason, game.questions_asked) == (GameStatus.ENDED, EndReason.STOPPED, 3)
            assert (await bot.get_round.execute(GetRoundRequest(round_id=round_id))).closed

            # A new game, nobody answering: it stops by itself after twenty questions.
            game_id = await bot.start_game.execute(StartGameRequest(actor_id=OTHER_MEMBER_ID, channel_id=LIT_CHANNEL_ID))
            for _ in range(MAX_UNANSWERED_IN_A_ROW):
                round_id = await bot.ask_next_question.execute(AskNextQuestionRequest(game_id=game_id))
                await bot.close_round.execute(CloseRoundRequest(round_id=round_id))
            game = await bot.get_game.execute(GetGameRequest(game_id=game_id))
            assert (game.status, game.end_reason) == (GameStatus.ENDED, EndReason.UNANSWERED)
            assert await bot.ask_next_question.execute(AskNextQuestionRequest(game_id=game_id)) is None

            # A game a restart interrupted.
            game_id = await bot.start_game.execute(StartGameRequest(actor_id=MEMBER_ID, channel_id=LIT_CHANNEL_ID))
            running = await bot.list_running_games.execute(ListRunningGamesRequest())
            assert [game.game_id for game in running] == [game_id]
            await bot.end_interrupted_game.execute(EndInterruptedGameRequest(game_id=game_id))
            assert await bot.list_running_games.execute(ListRunningGamesRequest()) == []
        finally:
            await reader.close()
            await database.close()

    asyncio.run(run())
