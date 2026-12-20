"""Contributing questions and reviewing them, through the use cases over fakes."""

import asyncio

import pytest

from bot.core.domain.errors import (
    CannotViewChannel,
    InvalidChoices,
    InvalidHint,
    InvalidQuestion,
    NoAdminChannel,
    NotAnAdmin,
    NotATriviaChannel,
    QuestionNotFound,
    QuestionNotPending,
)
from bot.core.domain.question import Choice, QuestionStatus, Verdict
from bot.core.ports.driving.commands.curation import ReviewQuestionRequest, SubmitQuestionRequest
from bot.core.ports.driving.commands.game import StartGameRequest
from bot.core.ports.driving.queries.curation import GetReviewCardRequest
from tests.fakes import (
    ADMIN_CHANNEL_ID,
    ADMIN_ID,
    ELSEWHERE_ADMIN_CHANNEL_ID,
    ELSEWHERE_CHANNEL_ID,
    GONE_CHANNEL_ID,
    GUILD_ID,
    HIDDEN_CHANNEL_ID,
    LIT_CHANNEL_ID,
    LITERATURE,
    MANAGER_ID,
    MEMBER_ID,
    OTHER_ADMIN_ID,
    OTHER_MEMBER_ID,
    PLAIN_CHANNEL_ID,
    SCIENCE,
    SCIENCE_CHANNEL_ID,
    STRANGER_ID,
    add_question,
)

CHOICES = ("Jane Austen", "Charlotte Brontë", "George Eliot", "Mary Shelley")


def run(coroutine):
    return asyncio.run(coroutine)


def submit(bot, *, channel_id=LIT_CHANNEL_ID, actor_id=MEMBER_ID, text="Who wrote Emma?", choices=CHOICES, answer=Choice.A, hint="Also Persuasion."):
    return run(
        bot.submit_question.execute(
            SubmitQuestionRequest(actor_id=actor_id, channel_id=channel_id, text=text, choices=choices, answer=answer, hint=hint)
        )
    )


def review(bot, question_id, actor_id=ADMIN_ID, verdict=Verdict.APPROVE):
    run(bot.review_question.execute(ReviewQuestionRequest(actor_id=actor_id, question_id=question_id, verdict=verdict)))


def review_card(bot, question_id, actor_id=ADMIN_ID):
    return run(bot.get_review_card.execute(GetReviewCardRequest(actor_id=actor_id, question_id=question_id)))


# --- /trivia contribute ---------------------------------------------------------


def test_a_contributed_question_waits_for_review_in_the_channels_topic(bot, store):
    question_id = submit(bot, channel_id=SCIENCE_CHANNEL_ID, text="  What is H2O?\n", choices=(" Water ", "Salt", "Air", "Fire"), hint=" Wet. ")

    question = store.question_rows[question_id]
    assert (question.topic, question.guild_id, question.submitted_by) == (SCIENCE, GUILD_ID, MEMBER_ID)
    assert (question.text, question.choices, question.hint) == ("What is H2O?", ("Water", "Salt", "Air", "Fire"), "Wet.")
    assert (question.answer, question.status) == (Choice.A, QuestionStatus.PENDING)


@pytest.mark.parametrize(
    ("change", "error"),
    [
        ({"text": "   "}, InvalidQuestion),
        ({"choices": CHOICES[:3]}, InvalidChoices),
        ({"choices": ("Austen", "AUSTEN", "Eliot", "Shelley")}, InvalidChoices),
        ({"hint": ""}, InvalidHint),
        ({"channel_id": PLAIN_CHANNEL_ID}, NotATriviaChannel),
        ({"channel_id": GONE_CHANNEL_ID}, NotATriviaChannel),
        ({"channel_id": HIDDEN_CHANNEL_ID}, CannotViewChannel),
        ({"actor_id": STRANGER_ID}, CannotViewChannel),
    ],
)
def test_a_contribution_is_refused_unless_it_follows_the_rules(bot, store, change, error):
    with pytest.raises(error):
        submit(bot, **change)
    assert store.question_rows == {}


def test_contributions_need_an_admin_channel_in_the_server(bot, store, platform):
    platform.channels[ADMIN_CHANNEL_ID] = platform.channels[ADMIN_CHANNEL_ID].__class__(
        ADMIN_CHANNEL_ID, GUILD_ID, "admins", everyone_can_view=True
    )  # Every member could see it, so it doesn't count.

    with pytest.raises(NoAdminChannel):
        submit(bot)
    submit(bot, channel_id=ELSEWHERE_CHANNEL_ID)  # The other server has one.


# --- Review --------------------------------------------------------------------------


@pytest.mark.parametrize("admin_id", [ADMIN_ID, MANAGER_ID])
def test_an_admin_approves_a_question_and_the_topics_games_ask_it(bot, store, admin_id):
    question_id = submit(bot)

    review(bot, question_id, admin_id)

    assert (store.question_rows[question_id].status, store.question_rows[question_id].reviewed_by) == (
        QuestionStatus.APPROVED,
        admin_id,
    )
    run(bot.start_game.execute(StartGameRequest(actor_id=MEMBER_ID, channel_id=LIT_CHANNEL_ID)))


def test_a_rejected_question_is_never_asked(bot, store):
    question_id = submit(bot)
    review(bot, question_id, verdict=Verdict.REJECT)

    assert store.question_rows[question_id].status is QuestionStatus.REJECTED
    assert run(store.questions.next_in_series(topic=LITERATURE, channel_id=LIT_CHANNEL_ID)) is None


@pytest.mark.parametrize("actor_id", [MEMBER_ID, OTHER_MEMBER_ID, OTHER_ADMIN_ID, STRANGER_ID])
def test_only_an_admin_of_the_questions_server_reviews_it(bot, store, actor_id):
    question_id = submit(bot)

    with pytest.raises(NotAnAdmin):
        review(bot, question_id, actor_id)
    assert store.question_rows[question_id].status is QuestionStatus.PENDING


def test_a_review_is_final(bot, store):
    question_id = submit(bot)
    review(bot, question_id)

    with pytest.raises(QuestionNotPending) as refused:
        review(bot, question_id, MANAGER_ID, Verdict.REJECT)
    assert refused.value.status is QuestionStatus.APPROVED


def test_of_two_admins_reviewing_at_once_the_first_wins(bot, store):
    question_id = submit(bot)

    def other_admin_rejects_first(question):
        # Another admin's review is saved just before this one's.
        store.question_rows[question_id] = store.question_rows[question_id].review(Verdict.REJECT, MANAGER_ID)

    store.before_save_review = other_admin_rejects_first
    with pytest.raises(QuestionNotPending) as refused:
        review(bot, question_id, ADMIN_ID, Verdict.APPROVE)

    assert refused.value.status is QuestionStatus.REJECTED
    assert store.question_rows[question_id].reviewed_by == MANAGER_ID


def test_unknown_questions_and_those_that_came_with_the_bot_cannot_be_reviewed(bot, store):
    seeded = add_question(store, guild_id=None)
    with pytest.raises(QuestionNotFound):
        review(bot, 12345)
    with pytest.raises(QuestionNotFound):
        review(bot, seeded, MANAGER_ID)


# --- The review card ---------------------------------------------------------------


def test_the_review_card_goes_to_the_admin_channel_of_the_questions_server(bot):
    here = review_card(bot, submit(bot), MEMBER_ID)
    there = review_card(bot, submit(bot, channel_id=ELSEWHERE_CHANNEL_ID), MEMBER_ID)

    assert (here.admin_channel_id, here.question.topic, here.question.answer) == (ADMIN_CHANNEL_ID, LITERATURE, Choice.A)
    assert there.admin_channel_id == ELSEWHERE_ADMIN_CHANNEL_ID


@pytest.mark.parametrize("actor_id", [MEMBER_ID, ADMIN_ID, MANAGER_ID])
def test_the_contributor_and_admins_see_the_review_card(bot, actor_id):
    assert review_card(bot, submit(bot), actor_id).question.submitted_by == MEMBER_ID


@pytest.mark.parametrize("actor_id", [OTHER_MEMBER_ID, OTHER_ADMIN_ID])
def test_nobody_else_sees_a_review_card_or_its_answer(bot, actor_id):
    question_id = submit(bot)
    with pytest.raises(QuestionNotFound):
        review_card(bot, question_id, actor_id)
