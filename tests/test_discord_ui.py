"""The Discord cards and buttons, and the message for every refusal (no connection to Discord)."""

import asyncio
from datetime import UTC, datetime

import pytest

from bot.adapters.driving.discord.client import TriviaClient
from bot.adapters.driving.discord.ui.contribute import Action, CardButton
from bot.adapters.driving.discord.ui.game import (
    AnswerButton,
    answer_message,
    end_embed,
    leaderboard_embed,
    question_embed,
    question_view,
    result_embed,
)
from bot.adapters.driving.discord.ui.messages import explain
from bot.adapters.driving.discord.ui.review import ReviewButton
from bot.core.domain import errors
from bot.core.domain.errors import DomainError, NoQuestions, QuestionNotPending
from bot.core.domain.game import EndReason, GameStatus
from bot.core.domain.question import Choice, QuestionStatus, Verdict
from bot.core.ports.driving.queries.game import AnswerResult, GameSummary, PlayerScore, RoundCard

CARD = RoundCard(
    round_id=77,
    game_id=5,
    channel_id=10,
    topic="Literature",
    number=3,
    text="Who wrote Emma?",
    choices=("Brontë", "Austen", "Eliot", "Shelley"),
    answer=Choice.B,
    hint="Also Persuasion.",
    submitted_by=987654321098765432,
    closed=False,
    winner_id=None,
    answers=0,
)
CLOSES_AT = datetime(2026, 12, 20, 12, 0, 30, tzinfo=UTC)


def parse(button_class, custom_id):
    """What a click on a button with this custom ID acts on, as discord.py rebuilds it after a restart."""
    match = button_class.__discord_ui_compiled_template__.fullmatch(custom_id)
    assert match is not None, custom_id
    return asyncio.run(button_class.from_custom_id(None, None, match))


@pytest.mark.parametrize("choice", list(Choice))
def test_an_answer_button_carries_its_round_and_choice(choice):
    button = parse(AnswerButton, AnswerButton(1234567890123, choice).custom_id)
    assert (button.round_id, button.choice) == (1234567890123, choice)


@pytest.mark.parametrize("action", list(Action))
def test_a_contribute_button_carries_its_channel_and_action(action):
    button = parse(CardButton, CardButton(1234567890123456789, action).custom_id)
    assert (button.channel_id, button.action) == (1234567890123456789, action)


@pytest.mark.parametrize("verdict", list(Verdict))
def test_a_review_button_carries_its_question_and_verdict(verdict):
    button = parse(ReviewButton, ReviewButton(42, verdict).custom_id)
    assert (button.question_id, button.verdict) == (42, verdict)


def test_the_question_card_shows_the_choices_and_a_countdown_and_the_hint_only_when_asked():
    plain, hinted = question_embed(CARD, CLOSES_AT), question_embed(CARD, CLOSES_AT, hint=True)

    assert plain.title == "Question 3 · Literature"
    assert plain.description.startswith("Who wrote Emma?\n\n")
    assert "\N{REGIONAL INDICATOR SYMBOL LETTER B} Austen" in plain.description
    assert f"<t:{int(CLOSES_AT.timestamp())}:R>" in plain.description
    assert plain.fields == [] and [field.value for field in hinted.fields] == ["Also Persuasion."]
    assert [button.item.label for button in question_view(CARD).children] == ["A", "B", "C", "D"]


def test_the_closed_card_reveals_the_answer_and_the_winner():
    won = result_embed(RoundCard(**{**CARD.__dict__, "closed": True, "winner_id": 111, "answers": 1}))
    lost = result_embed(RoundCard(**{**CARD.__dict__, "closed": True, "answers": 3}))

    assert "\N{WHITE HEAVY CHECK MARK} **Austen**" in won.description
    assert "<@111> got it first and wins the point!" in won.description
    assert won.footer.text == "1 answer."
    assert "Nobody got it this time." in lost.description and lost.footer.text == "3 answers."
    assert {field.name: field.value for field in lost.fields} == {
        "Answer": "B. Austen",
        "Contributed by": "<@987654321098765432>",
    }


def test_the_leaderboard_has_medals_for_the_first_three():
    scores = [PlayerScore(user, points) for user, points in [(1, 5), (2, 4), (3, 3), (4, 1), (5, 1)]]

    embed = leaderboard_embed(scores, 20)

    assert embed.title == "\N{TROPHY} Top 5 after 20 questions"
    assert embed.description.splitlines() == [
        "\N{FIRST PLACE MEDAL} <@1> · 5 points",
        "\N{SECOND PLACE MEDAL} <@2> · 4 points",
        "\N{THIRD PLACE MEDAL} <@3> · 3 points",
        "**4.** <@4> · 1 point",
        "**5.** <@5> · 1 point",
    ]
    assert leaderboard_embed([], 10).description == "Nobody has scored yet."


@pytest.mark.parametrize(
    ("reason", "says"),
    [
        (EndReason.STOPPED, "<@100> stopped the game."),
        (EndReason.UNANSWERED, "Nobody answered 20 questions in a row"),
        (EndReason.NO_QUESTIONS, "no Literature questions left"),
        (EndReason.INTERRUPTED, "The game was interrupted"),
    ],
)
def test_the_end_card_says_why_the_game_ended(reason, says):
    game = GameSummary(5, 1, 10, "Literature", GameStatus.ENDED, reason, 100, 100 if reason is EndReason.STOPPED else None, 12)

    embed = end_embed(game, [PlayerScore(100, 2)])

    assert says in embed.description
    assert "Final scores after 12 questions" in embed.description and "<@100> · 2 points" in embed.description


@pytest.mark.parametrize(
    ("result", "message"),
    [
        (AnswerResult(1, 100, Choice.A, correct=True, winner_id=100), "Correct! You win the point."),
        (AnswerResult(1, 100, Choice.A, correct=True, winner_id=200), "Correct, but <@200> was faster."),
        (AnswerResult(1, 100, Choice.A, correct=True, winner_id=None), "Correct, but time was up."),
        (AnswerResult(1, 100, Choice.B, correct=False, winner_id=None), "Sorry, that's not it."),
    ],
)
def test_a_member_is_told_privately_how_their_answer_went(result, message):
    assert message in answer_message(result)


def test_the_bot_registers_trivia_with_start_stop_and_contribute():
    client = TriviaClient(topic_channels={10: "Literature"}, admin_channel_ids=frozenset(), question_seconds=30)

    [trivia] = client.tree.get_commands()

    assert trivia.name == "trivia" and trivia.guild_only
    assert [command.name for command in trivia.commands] == ["start", "stop", "contribute"]


def domain_errors():
    for name in dir(errors):
        value = getattr(errors, name)
        if isinstance(value, type) and issubclass(value, DomainError) and value is not DomainError:
            if value is QuestionNotPending:
                yield value(QuestionStatus.APPROVED)
            elif value is NoQuestions:
                yield value("Literature")
            else:
                yield value()


@pytest.mark.parametrize("error", list(domain_errors()), ids=lambda error: type(error).__name__)
def test_every_refusal_has_its_own_message(error):
    assert explain(error) != explain(DomainError())
