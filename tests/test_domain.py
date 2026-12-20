"""The domain's rules: a question's text, choices, hint, topic and review; a game's end; when scores are shown."""

import pytest

from bot.core.domain.errors import InvalidChoices, InvalidHint, InvalidQuestion, NoGameRunning, QuestionNotPending
from bot.core.domain.game import (
    LEADERBOARD_EVERY,
    MAX_UNANSWERED_IN_A_ROW,
    EndReason,
    Game,
    GameStatus,
    is_abandoned,
    shows_leaderboard_after,
)
from bot.core.domain.question import (
    CHOICE_MAX_LENGTH,
    HINT_MAX_LENGTH,
    QUESTION_MAX_LENGTH,
    TOPIC_MAX_LENGTH,
    Choice,
    Question,
    QuestionStatus,
    Verdict,
    clean_choices,
    clean_hint,
    clean_text,
    clean_topic,
)


def question(status=QuestionStatus.PENDING) -> Question:
    return Question(
        question_id=1,
        guild_id=1,
        topic="Literature",
        text="Who wrote Emma?",
        choices=("Austen", "Brontë", "Eliot", "Shelley"),
        answer=Choice.A,
        hint="Pride and Prejudice",
        submitted_by=100,
        status=status,
        reviewed_by=None,
    )


def game(status=GameStatus.RUNNING) -> Game:
    return Game(
        game_id=1,
        guild_id=1,
        channel_id=10,
        topic="Literature",
        started_by=100,
        status=status,
        end_reason=None if status is GameStatus.RUNNING else EndReason.STOPPED,
        ended_by=None,
    )


def test_the_text_keeps_its_line_breaks_but_not_surrounding_space():
    assert clean_text("  Who wrote\nEmma?  ") == "Who wrote\nEmma?"


@pytest.mark.parametrize("raw", ["", "   \n ", "x" * (QUESTION_MAX_LENGTH + 1)])
def test_a_blank_or_too_long_text_is_refused(raw):
    with pytest.raises(InvalidQuestion):
        clean_text(raw)


def test_choices_are_each_put_on_one_line():
    assert clean_choices([" Jane  Austen ", "B\nrontë", "Eliot", "Shelley"]) == ("Jane Austen", "B rontë", "Eliot", "Shelley")


@pytest.mark.parametrize(
    "raw",
    [
        ["a", "b", "c"],  # three
        ["a", "b", "c", "d", "e"],  # five
        ["a", "b", "c", "  "],  # a blank one
        ["a", "b", "c", "x" * (CHOICE_MAX_LENGTH + 1)],  # a too long one
        ["Paris", "London", "paris", "Rome"],  # the same twice, ignoring case
    ],
)
def test_four_different_short_choices_are_required(raw):
    with pytest.raises(InvalidChoices):
        clean_choices(raw)


def test_the_hint_is_put_on_one_line():
    assert clean_hint(" She also\n wrote  Emma. ") == "She also wrote Emma."


@pytest.mark.parametrize("raw", ["", "  ", "x" * (HINT_MAX_LENGTH + 1)])
def test_a_blank_or_too_long_hint_is_refused(raw):
    with pytest.raises(InvalidHint):
        clean_hint(raw)


def test_a_topic_is_put_on_one_line_and_must_be_short():
    assert clean_topic("  General   Knowledge ") == "General Knowledge"
    with pytest.raises(ValueError):
        clean_topic("   ")
    with pytest.raises(ValueError):
        clean_topic("x" * (TOPIC_MAX_LENGTH + 1))


def test_each_choice_has_its_place():
    assert [choice.index for choice in Choice] == [0, 1, 2, 3]


def test_only_the_answer_is_correct():
    assert [question().is_correct(choice) for choice in Choice] == [True, False, False, False]


@pytest.mark.parametrize(("verdict", "status"), [(Verdict.APPROVE, QuestionStatus.APPROVED), (Verdict.REJECT, QuestionStatus.REJECTED)])
def test_a_review_records_the_verdict_and_the_reviewer(verdict, status):
    reviewed = question().review(verdict, 900)
    assert (reviewed.status, reviewed.reviewed_by) == (status, 900)


@pytest.mark.parametrize("status", [QuestionStatus.APPROVED, QuestionStatus.REJECTED])
def test_a_review_is_final(status):
    with pytest.raises(QuestionNotPending) as refused:
        question(status).review(Verdict.APPROVE, 900)
    assert refused.value.status is status


def test_a_stopped_game_records_who_stopped_it():
    stopped = game().stop(100)
    assert (stopped.status, stopped.end_reason, stopped.ended_by) == (GameStatus.ENDED, EndReason.STOPPED, 100)


def test_a_game_that_ends_by_itself_has_no_one_who_stopped_it():
    ended = game().end(EndReason.UNANSWERED)
    assert (ended.running, ended.end_reason, ended.ended_by) == (False, EndReason.UNANSWERED, None)


def test_an_ended_game_cannot_end_again():
    with pytest.raises(NoGameRunning):
        game(GameStatus.ENDED).stop(100)
    with pytest.raises(NoGameRunning):
        game(GameStatus.ENDED).end(EndReason.INTERRUPTED)


def test_the_scores_are_shown_after_every_tenth_question():
    shown = [number for number in range(0, 35) if shows_leaderboard_after(number)]
    assert LEADERBOARD_EVERY == 10
    assert shown == [10, 20, 30]


def test_a_game_is_abandoned_after_twenty_unanswered_questions_in_a_row():
    assert MAX_UNANSWERED_IN_A_ROW == 20
    assert not is_abandoned(19)
    assert is_abandoned(20)
