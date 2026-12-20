"""Playing, through the use cases over fakes: start and stop, the series, answers, the clock and the scores."""

import asyncio
from dataclasses import replace

import pytest

from bot.core.domain.errors import (
    AlreadyAnswered,
    CannotStopGame,
    CannotViewChannel,
    GameAlreadyRunning,
    NoGameRunning,
    NoQuestions,
    NotAnswered,
    NotATriviaChannel,
    QuestionClosed,
)
from bot.core.domain.game import MAX_UNANSWERED_IN_A_ROW, EndReason, GameStatus
from bot.core.domain.question import Choice, QuestionStatus
from bot.core.ports.driving.commands.game import (
    AnswerQuestionRequest,
    AskNextQuestionRequest,
    CloseRoundRequest,
    EndInterruptedGameRequest,
    StartGameRequest,
    StopGameRequest,
)
from bot.core.ports.driving.queries.game import (
    GetAnswerRequest,
    GetGameRequest,
    GetLeaderboardRequest,
    GetRoundRequest,
    ListRunningGamesRequest,
    PlayerScore,
)
from tests.fakes import (
    ADMIN_ID,
    ELSEWHERE_CHANNEL_ID,
    GONE_CHANNEL_ID,
    GUILD_ID,
    HIDDEN_CHANNEL_ID,
    LIT_CHANNEL_ID,
    LITERATURE,
    MANAGER_ID,
    MEMBER_ID,
    OTHER_ADMIN_ID,
    OTHER_LIT_CHANNEL_ID,
    OTHER_MEMBER_ID,
    PLAIN_CHANNEL_ID,
    SCIENCE,
    SCIENCE_CHANNEL_ID,
    STRANGER_ID,
    THIRD_MEMBER_ID,
    add_question,
)


def run(coroutine):
    return asyncio.run(coroutine)


def start(bot, channel_id=LIT_CHANNEL_ID, actor_id=MEMBER_ID) -> int:
    return run(bot.start_game.execute(StartGameRequest(actor_id=actor_id, channel_id=channel_id)))


def stop(bot, channel_id=LIT_CHANNEL_ID, actor_id=MEMBER_ID) -> int:
    return run(bot.stop_game.execute(StopGameRequest(actor_id=actor_id, channel_id=channel_id)))


def ask(bot, game_id) -> int | None:
    return run(bot.ask_next_question.execute(AskNextQuestionRequest(game_id=game_id)))


def answer(bot, round_id, user_id=MEMBER_ID, choice=Choice.A) -> None:
    run(bot.answer_question.execute(AnswerQuestionRequest(user_id=user_id, round_id=round_id, choice=choice)))


def close(bot, round_id) -> None:
    run(bot.close_round.execute(CloseRoundRequest(round_id=round_id)))


def card(bot, round_id):
    return run(bot.get_round.execute(GetRoundRequest(round_id=round_id)))


def game_of(bot, game_id):
    return run(bot.get_game.execute(GetGameRequest(game_id=game_id)))


def asked_question(store, round_id) -> int:
    return store.round_rows[round_id].question_id


# --- /trivia start ----------------------------------------------------------------


def test_a_member_starts_a_game_of_the_channels_topic(bot, store):
    add_question(store)

    game = game_of(bot, start(bot))

    assert (game.channel_id, game.guild_id, game.topic, game.started_by) == (LIT_CHANNEL_ID, GUILD_ID, LITERATURE, MEMBER_ID)
    assert (game.status, game.questions_asked) == (GameStatus.RUNNING, 0)


@pytest.mark.parametrize(
    ("channel_id", "actor_id", "error"),
    [
        (PLAIN_CHANNEL_ID, MEMBER_ID, NotATriviaChannel),
        (GONE_CHANNEL_ID, MEMBER_ID, NotATriviaChannel),
        (HIDDEN_CHANNEL_ID, MEMBER_ID, CannotViewChannel),
        (LIT_CHANNEL_ID, STRANGER_ID, CannotViewChannel),
    ],
)
def test_a_game_starts_only_in_a_trivia_channel_the_member_can_see(bot, store, channel_id, actor_id, error):
    add_question(store)
    with pytest.raises(error):
        start(bot, channel_id, actor_id)


def test_a_game_needs_an_approved_question_of_its_topic(bot, store):
    add_question(store, status=QuestionStatus.PENDING)
    add_question(store, status=QuestionStatus.REJECTED)
    add_question(store, topic=SCIENCE)

    with pytest.raises(NoQuestions) as refused:
        start(bot)
    assert refused.value.topic == LITERATURE


def test_a_channel_plays_one_game_at_a_time_but_each_channel_its_own(bot, store):
    add_question(store)
    start(bot)

    with pytest.raises(GameAlreadyRunning):
        start(bot, actor_id=OTHER_MEMBER_ID)
    start(bot, OTHER_LIT_CHANNEL_ID)  # Another channel of the same topic.


# --- The series -------------------------------------------------------------------


def test_questions_come_in_the_order_they_were_added_and_start_again_after_the_last(bot, store):
    first, second, third = (add_question(store) for _ in range(3))
    game_id = start(bot)

    asked = []
    for _ in range(5):
        round_id = ask(bot, game_id)
        asked.append(asked_question(store, round_id))
        close(bot, round_id)

    assert asked == [first, second, third, first, second]


def test_the_series_asks_only_the_channels_topic_and_approved_questions(bot, store):
    first = add_question(store)
    add_question(store, status=QuestionStatus.PENDING)
    add_question(store, topic=SCIENCE)
    last = add_question(store)
    game_id = start(bot)

    asked = [asked_question(store, ask(bot, game_id)) for _ in range(3)]

    assert asked == [first, last, first]


def test_a_new_game_carries_on_where_the_channels_last_game_left_off(bot, store):
    first, second, third = (add_question(store) for _ in range(3))
    game_id = start(bot)
    close(bot, ask(bot, game_id))
    stop(bot)

    round_id = ask(bot, start(bot, actor_id=OTHER_MEMBER_ID))

    assert asked_question(store, round_id) == second
    assert card(bot, round_id).number == 1  # The new game's first question.


def test_each_channel_has_its_own_series(bot, store):
    first, second = add_question(store), add_question(store)
    here, there = start(bot), start(bot, OTHER_LIT_CHANNEL_ID)
    close(bot, ask(bot, here))

    assert asked_question(store, ask(bot, there)) == first


def test_a_new_approved_question_joins_the_end_of_the_series(bot, store):
    first = add_question(store)
    game_id = start(bot)
    close(bot, ask(bot, game_id))
    added = add_question(store)

    assert asked_question(store, ask(bot, game_id)) == added


def test_an_ended_game_asks_nothing(bot, store):
    add_question(store)
    game_id = start(bot)
    stop(bot)

    assert ask(bot, game_id) is None


def test_a_game_whose_topic_lost_its_questions_ends(bot, store):
    question_id = add_question(store)
    game_id = start(bot)
    del store.question_rows[question_id]  # Approved questions are never removed; this simulates it.

    assert ask(bot, game_id) is None
    assert game_of(bot, game_id).end_reason is EndReason.NO_QUESTIONS


# --- Answers ------------------------------------------------------------------------


def test_the_first_correct_answer_wins_the_point_and_closes_the_question(bot, store):
    add_question(store, answer=Choice.C)
    round_id = ask(bot, start(bot))

    answer(bot, round_id, MEMBER_ID, Choice.A)
    answer(bot, round_id, OTHER_MEMBER_ID, Choice.C)

    shown = card(bot, round_id)
    assert (shown.closed, shown.winner_id, shown.answers) == (True, OTHER_MEMBER_ID, 2)
    with pytest.raises(QuestionClosed):
        answer(bot, round_id, THIRD_MEMBER_ID, Choice.C)


def test_each_member_gets_one_try(bot, store):
    add_question(store, answer=Choice.C)
    round_id = ask(bot, start(bot))
    answer(bot, round_id, MEMBER_ID, Choice.A)

    with pytest.raises(AlreadyAnswered):
        answer(bot, round_id, MEMBER_ID, Choice.C)
    assert not card(bot, round_id).closed


def test_the_member_is_told_how_their_answer_went(bot, store):
    add_question(store, answer=Choice.B)
    round_id = ask(bot, start(bot))
    answer(bot, round_id, MEMBER_ID, Choice.A)
    answer(bot, round_id, OTHER_MEMBER_ID, Choice.B)

    wrong = run(bot.get_answer.execute(GetAnswerRequest(user_id=MEMBER_ID, round_id=round_id)))
    right = run(bot.get_answer.execute(GetAnswerRequest(user_id=OTHER_MEMBER_ID, round_id=round_id)))

    assert (wrong.choice, wrong.correct, wrong.won) == (Choice.A, False, False)
    assert (right.choice, right.correct, right.won) == (Choice.B, True, True)
    with pytest.raises(NotAnswered):
        run(bot.get_answer.execute(GetAnswerRequest(user_id=THIRD_MEMBER_ID, round_id=round_id)))


def test_of_two_correct_answers_at_once_only_the_first_wins(bot, store):
    add_question(store, answer=Choice.A)
    round_id = ask(bot, start(bot))

    def faster_member_wins(round_id, user_id):
        # Another member's correct answer is recorded and wins, just before this one's award.
        store.answer_rows[(round_id, OTHER_MEMBER_ID)] = (Choice.A, True)
        store.round_rows[round_id] = replace(store.round_rows[round_id], closed=True, winner_id=OTHER_MEMBER_ID)

    store.before_award = faster_member_wins
    answer(bot, round_id, MEMBER_ID, Choice.A)

    slower = run(bot.get_answer.execute(GetAnswerRequest(user_id=MEMBER_ID, round_id=round_id)))
    assert (slower.correct, slower.won, slower.winner_id) == (True, False, OTHER_MEMBER_ID)


def test_only_members_who_can_see_the_channel_may_answer(bot, store):
    add_question(store)
    round_id = ask(bot, start(bot))

    with pytest.raises(CannotViewChannel):
        answer(bot, round_id, STRANGER_ID)


def test_a_closed_or_unknown_question_takes_no_answer(bot, store):
    add_question(store)
    round_id = ask(bot, start(bot))
    close(bot, round_id)

    with pytest.raises(QuestionClosed):
        answer(bot, round_id)
    with pytest.raises(QuestionClosed):
        answer(bot, 12345)
    with pytest.raises(QuestionClosed):
        card(bot, 12345)


# --- The clock, and games nobody plays -------------------------------------------


def test_time_running_out_closes_the_question_without_a_winner(bot, store):
    add_question(store)
    round_id = ask(bot, start(bot))

    close(bot, round_id)

    assert (card(bot, round_id).closed, card(bot, round_id).winner_id) == (True, None)


def test_a_game_nobody_answers_for_twenty_questions_in_a_row_stops(bot, store):
    add_question(store)
    game_id = start(bot)
    for number in range(1, MAX_UNANSWERED_IN_A_ROW + 1):
        assert game_of(bot, game_id).status is GameStatus.RUNNING, number
        close(bot, ask(bot, game_id))

    game = game_of(bot, game_id)
    assert (game.status, game.end_reason, game.questions_asked) == (GameStatus.ENDED, EndReason.UNANSWERED, 20)
    assert ask(bot, game_id) is None


def test_any_answer_even_a_wrong_one_restarts_the_count(bot, store):
    add_question(store, answer=Choice.A)
    game_id = start(bot)
    for _ in range(MAX_UNANSWERED_IN_A_ROW - 1):
        close(bot, ask(bot, game_id))
    round_id = ask(bot, game_id)
    answer(bot, round_id, MEMBER_ID, Choice.B)  # Wrong, but somebody is playing.
    close(bot, round_id)
    for _ in range(MAX_UNANSWERED_IN_A_ROW - 1):
        close(bot, ask(bot, game_id))

    assert game_of(bot, game_id).status is GameStatus.RUNNING


def test_closing_a_question_twice_counts_it_once(bot, store):
    add_question(store)
    game_id = start(bot)
    for _ in range(MAX_UNANSWERED_IN_A_ROW - 1):
        round_id = ask(bot, game_id)
        close(bot, round_id)
        close(bot, round_id)

    assert game_of(bot, game_id).status is GameStatus.RUNNING


# --- /trivia stop ----------------------------------------------------------------


def test_the_member_who_started_the_game_stops_it(bot, store):
    add_question(store)
    game_id = start(bot)
    round_id = ask(bot, game_id)

    assert stop(bot) == game_id

    game = game_of(bot, game_id)
    assert (game.status, game.end_reason, game.ended_by) == (GameStatus.ENDED, EndReason.STOPPED, MEMBER_ID)
    with pytest.raises(QuestionClosed):  # Late clicks on the question on screen.
        answer(bot, round_id)


@pytest.mark.parametrize("admin_id", [ADMIN_ID, MANAGER_ID])
def test_an_admin_stops_anyones_game(bot, store, admin_id):
    add_question(store)
    start(bot)

    stop(bot, actor_id=admin_id)


@pytest.mark.parametrize("actor_id", [OTHER_MEMBER_ID, OTHER_ADMIN_ID, STRANGER_ID])
def test_nobody_else_stops_a_game(bot, store, actor_id):
    add_question(store)
    start(bot)

    with pytest.raises(CannotStopGame):
        stop(bot, actor_id=actor_id)


def test_stopping_needs_a_running_game_in_a_trivia_channel(bot, store):
    add_question(store)
    with pytest.raises(NoGameRunning):
        stop(bot)
    with pytest.raises(NotATriviaChannel):
        stop(bot, PLAIN_CHANNEL_ID)
    start(bot)
    stop(bot)
    with pytest.raises(NoGameRunning):
        stop(bot)


# --- Scores ------------------------------------------------------------------------


def test_the_scores_rank_the_most_points_first_then_who_reached_them_first(bot, store):
    add_question(store, answer=Choice.A)
    game_id = start(bot)
    winners = [MEMBER_ID, OTHER_MEMBER_ID, OTHER_MEMBER_ID, MEMBER_ID, THIRD_MEMBER_ID, None]
    for winner in winners:
        round_id = ask(bot, game_id)
        if winner is not None:
            answer(bot, round_id, winner, Choice.A)
        close(bot, round_id)

    scores = run(bot.get_leaderboard.execute(GetLeaderboardRequest(game_id=game_id)))

    # Both have 2 points; OTHER_MEMBER reached 2 in round 3, MEMBER in round 4.
    assert scores == [PlayerScore(OTHER_MEMBER_ID, 2), PlayerScore(MEMBER_ID, 2), PlayerScore(THIRD_MEMBER_ID, 1)]


def test_the_scores_show_the_top_five_of_this_game_only(bot, store, platform):
    add_question(store, answer=Choice.A)
    players = list(range(200, 207))
    platform.members[GUILD_ID].update(players)
    earlier = start(bot)
    for player in players:
        round_id = ask(bot, earlier)
        answer(bot, round_id, player, Choice.A)
    stop(bot)
    game_id = start(bot)

    assert run(bot.get_leaderboard.execute(GetLeaderboardRequest(game_id=game_id))) == []
    assert [score.user_id for score in run(bot.get_leaderboard.execute(GetLeaderboardRequest(game_id=earlier)))] == players[:5]


# --- After a restart --------------------------------------------------------------


def test_the_games_a_restart_interrupted_are_ended_and_their_questions_closed(bot, store):
    add_question(store)
    game_id = start(bot)
    round_id = ask(bot, game_id)
    start(bot, ELSEWHERE_CHANNEL_ID)

    running = run(bot.list_running_games.execute(ListRunningGamesRequest()))
    assert [game.channel_id for game in running] == [LIT_CHANNEL_ID, ELSEWHERE_CHANNEL_ID]

    run(bot.end_interrupted_game.execute(EndInterruptedGameRequest(game_id=game_id)))
    run(bot.end_interrupted_game.execute(EndInterruptedGameRequest(game_id=game_id)))  # Changes nothing.

    assert game_of(bot, game_id).end_reason is EndReason.INTERRUPTED
    assert card(bot, round_id).closed
    assert [game.channel_id for game in run(bot.list_running_games.execute(ListRunningGamesRequest()))] == [
        ELSEWHERE_CHANNEL_ID
    ]
    start(bot)  # The channel can play again.


def test_a_science_channel_plays_science(bot, store):
    add_question(store)
    science = add_question(store, topic=SCIENCE)

    round_id = ask(bot, start(bot, SCIENCE_CHANNEL_ID))

    assert asked_question(store, round_id) == science
    assert card(bot, round_id).topic == SCIENCE
