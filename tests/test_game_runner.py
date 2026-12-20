"""The game in a channel: /trivia start and stop, the runner's clock, the hint, answers, the scores (no Discord).

The runner runs on real use cases over the fakes, with questions that last a
fraction of a second.
"""

import asyncio
import logging
from types import SimpleNamespace

import discord
import pytest

import bot.adapters.driving.discord.ui.game as game_ui
from bot.adapters.driving.discord.ui.game import (
    AnswerButton,
    announce_interrupted,
    answer,
    end_interrupted_games,
    start_game,
    stop_game,
)
from bot.core.domain.game import MAX_UNANSWERED_IN_A_ROW, EndReason, GameStatus
from bot.core.domain.question import Choice
from bot.core.ports.driving.commands.game import AskNextQuestionRequest, StartGameRequest
from tests.discord_fakes import CAN_POST, FakeInteraction, FakeTextChannel, FakeVoiceChannel, connect, eventually
from tests.fakes import (
    LIT_CHANNEL_ID,
    MEMBER_ID,
    OTHER_MEMBER_ID,
    PLAIN_CHANNEL_ID,
    THIRD_MEMBER_ID,
    add_question,
)


@pytest.fixture(autouse=True)
def no_breaks(monkeypatch):
    monkeypatch.setattr(game_ui, "BREAK_SECONDS", 0)


def books() -> FakeTextChannel:
    return FakeTextChannel(LIT_CHANNEL_ID, name="books")


def round_of(message) -> int:
    """The round a posted question card is for, from its A button's custom ID."""
    button = message.kwargs["view"].children[0]
    assert isinstance(button, AnswerButton)
    return button.round_id


def questions_posted(channel) -> list:
    return [message for message in channel.sent if message.kwargs.get("view") is not None]


async def start(client, user_id=MEMBER_ID, channel_id=LIT_CHANNEL_ID) -> FakeInteraction:
    interaction = FakeInteraction(client, user_id, channel_id=channel_id)
    await start_game(interaction)
    return interaction


async def stop(client, user_id=MEMBER_ID) -> FakeInteraction:
    interaction = FakeInteraction(client, user_id, channel_id=LIT_CHANNEL_ID)
    await stop_game(interaction)
    return interaction


async def click(client, message, choice, user_id) -> FakeInteraction:
    interaction = FakeInteraction(client, user_id, channel_id=LIT_CHANNEL_ID, message=message)
    await answer(interaction, round_of(message), choice)
    return interaction


async def finish(client) -> None:
    runner = client.games.get(LIT_CHANNEL_ID)
    if runner is not None and runner.task is not None:
        await asyncio.wait_for(runner.task, 5)


def test_start_posts_the_game_then_a_question_its_hint_halfway_and_its_answer(platform, store):
    add_question(store, text="Who wrote Emma?", answer=Choice.B, choices=("Brontë", "Austen", "Eliot", "Shelley"), hint="Bath")
    channel = books()
    client = connect(platform, store, channel, question_seconds=0.2)

    async def scenario():
        interaction = await start(client)
        assert interaction.response.deferred == {"ephemeral": True, "thinking": True}
        assert interaction.followup.sent[0][1] == {"ephemeral": True}
        await eventually(lambda: questions_posted(channel) and len(questions_posted(channel)[0].edits) >= 2)
        await stop(client)
        await finish(client)

    asyncio.run(scenario())

    start_card, question = channel.sent[0], questions_posted(channel)[0]
    assert "<@100> started a game" in start_card.embed.description and start_card.kwargs["allowed_mentions"].users is False
    asked = question.kwargs["embed"]
    assert asked.title == "Question 1 · Literature"
    assert "Who wrote Emma?" in asked.description and "Austen" in asked.description and "Time's up <t:" in asked.description
    assert asked.fields == []  # No hint at first.
    assert [button.custom_id for button in question.kwargs["view"].children] == [
        f"trivia:answer:{round_of(question)}:{choice}" for choice in "ABCD"
    ]
    hint, result = question.edits[0], question.edits[1]
    assert [(field.name, field.value) for field in hint["embed"].fields] == [("\N{ELECTRIC LIGHT BULB} Hint", "Bath")]
    assert result["view"] is None
    assert "Nobody got it" in result["embed"].description
    assert [(field.name, field.value) for field in result["embed"].fields][0] == ("Answer", "B. Austen")


def test_the_first_correct_answer_ends_the_question_at_once(platform, store):
    add_question(store, answer=Choice.A)
    channel = books()
    client = connect(platform, store, channel, question_seconds=30)

    async def scenario():
        await start(client)
        await eventually(lambda: questions_posted(channel))
        question = questions_posted(channel)[0]
        wrong = await click(client, question, Choice.C, OTHER_MEMBER_ID)
        assert question.edits == []  # A wrong answer leaves it open.
        right = await click(client, question, Choice.A, MEMBER_ID)
        await eventually(lambda: question.edits)  # Long before its 30 seconds.
        late = await click(client, question, Choice.A, THIRD_MEMBER_ID)
        await stop(client)
        await finish(client)
        return question, wrong, right, late

    question, wrong, right, late = asyncio.run(scenario())

    assert wrong.followup.sent == [
        ("\N{CROSS MARK} Sorry, that's not it. You can't answer this question again.", {"ephemeral": True})
    ]
    assert right.followup.sent == [("\N{WHITE HEAVY CHECK MARK} Correct! You win the point.", {"ephemeral": True})]
    assert late.replies() == ["This question is over. Wait for the next one!"]
    result = question.edits[0]["embed"]
    assert "<@100> got it first and wins the point!" in result.description
    assert result.footer.text == "2 answers."


def test_a_member_gets_one_try(platform, store):
    add_question(store, answer=Choice.A)
    channel = books()
    client = connect(platform, store, channel, question_seconds=30)

    async def scenario():
        await start(client)
        await eventually(lambda: questions_posted(channel))
        question = questions_posted(channel)[0]
        await click(client, question, Choice.B, MEMBER_ID)
        again = await click(client, question, Choice.A, MEMBER_ID)
        await stop(client)
        await finish(client)
        return again

    assert asyncio.run(scenario()).replies() == ["You've already answered this question: one try each."]


def test_the_top_five_are_shown_after_every_ten_questions(platform, store):
    for _ in range(3):
        add_question(store, answer=Choice.A)
    channel = books()
    client = connect(platform, store, channel, question_seconds=0.02)

    async def scenario():
        await start(client)
        await eventually(lambda: len(questions_posted(channel)) >= 2)
        await click(client, questions_posted(channel)[1], Choice.A, OTHER_MEMBER_ID)
        await eventually(lambda: any((embed.title or "").startswith("\N{TROPHY} Top 5") for embed in channel.embeds()))
        await stop(client)
        await finish(client)

    asyncio.run(scenario())

    titles = [embed.title or "" for embed in channel.embeds()]
    board = next(i for i, title in enumerate(titles) if title.startswith("\N{TROPHY} Top 5"))
    assert titles[board] == "\N{TROPHY} Top 5 after 10 questions"
    assert titles[:board].count("Question 1 · Literature") == 1
    assert sum(title.startswith("Question ") for title in titles[:board]) == 10
    assert channel.embeds()[board].description == "\N{FIRST PLACE MEDAL} <@101> · 1 point"


def test_a_game_nobody_answers_stops_after_twenty_questions_with_its_scores(platform, store):
    add_question(store)
    channel = books()
    client = connect(platform, store, channel, question_seconds=0.02)

    async def scenario():
        await start(client)
        await eventually(lambda: client.games.get(LIT_CHANNEL_ID) is None)

    asyncio.run(scenario())

    assert len(questions_posted(channel)) == MAX_UNANSWERED_IN_A_ROW
    end = channel.sent[-1].embed
    assert end.title == "Game over · Literature"
    assert f"Nobody answered {MAX_UNANSWERED_IN_A_ROW} questions in a row" in end.description
    assert "Final scores after 20 questions" in end.description and "Nobody has scored yet." in end.description
    [game] = store.game_rows.values()
    assert game.end_reason is EndReason.UNANSWERED


def test_stop_ends_the_question_at_once_and_posts_the_final_scores(platform, store):
    add_question(store)
    channel = books()
    client = connect(platform, store, channel, question_seconds=30)

    async def scenario():
        await start(client)
        await eventually(lambda: questions_posted(channel))
        refused = await stop(client, OTHER_MEMBER_ID)
        stopped = await stop(client)
        await asyncio.wait_for(client.games.get(LIT_CHANNEL_ID).task, 2)  # Long before its 30 seconds.
        return refused, stopped

    refused, stopped = asyncio.run(scenario())

    assert refused.replies() == ["Only the member who started the game, or an admin, can stop it."]
    assert stopped.replies() == ["You stopped the game. The final scores are on their way."]
    assert questions_posted(channel)[0].edits[-1]["view"] is None
    assert "<@100> stopped the game." in channel.sent[-1].embed.description
    assert client.games.get(LIT_CHANNEL_ID) is None


@pytest.mark.parametrize(
    ("channel_id", "setup", "message"),
    [
        (PLAIN_CHANNEL_ID, None, "This isn't a trivia channel."),
        (LIT_CHANNEL_ID, "running", "A game is already running in this channel."),
        (LIT_CHANNEL_ID, "empty", "There are no approved Literature questions yet"),
    ],
)
def test_start_says_why_it_refuses(platform, store, channel_id, setup, message):
    if setup != "empty":
        add_question(store)
    client = connect(platform, store, books())
    if setup == "running":
        asyncio.run(client.use_cases.start_game.execute(StartGameRequest(actor_id=OTHER_MEMBER_ID, channel_id=LIT_CHANNEL_ID)))

    interaction = asyncio.run(start(client, channel_id=channel_id))

    assert interaction.replies()[0].startswith(message)
    assert client.games.get(channel_id) is None


def test_start_refuses_a_channel_the_bot_cannot_post_in(platform, store, caplog):
    add_question(store)
    client = connect(platform, store, FakeTextChannel(LIT_CHANNEL_ID, granted=("view_channel",)))

    with caplog.at_level(logging.WARNING):
        interaction = asyncio.run(start(client))

    assert interaction.replies() == [
        "I can't post questions in this channel: I need Send Messages, Embed Links here. "
        "Ask an admin to allow them for me (Edit Channel > Permissions)."
    ]
    assert store.game_rows == {}
    assert "lacks Send Messages, Embed Links" in caplog.text


def test_a_game_plays_in_a_voice_channels_text_chat(platform, store):
    add_question(store, answer=Choice.A)
    room = FakeVoiceChannel(LIT_CHANNEL_ID, name="Books & Literature: 1", granted=(*CAN_POST, "connect"))
    client = connect(platform, store, room, question_seconds=30)

    async def scenario():
        await start(client)
        await eventually(lambda: questions_posted(room))
        right = await click(client, questions_posted(room)[0], Choice.A, MEMBER_ID)
        await eventually(lambda: questions_posted(room)[0].edits)
        await stop(client)
        await finish(client)
        return right

    right = asyncio.run(scenario())

    assert right.followup.sent == [("\N{WHITE HEAVY CHECK MARK} Correct! You win the point.", {"ephemeral": True})]
    assert "<@100> got it first" in questions_posted(room)[0].edits[0]["embed"].description
    assert room.sent[-1].embed.title == "Game over · Literature"


def test_a_voice_channel_also_needs_connect_for_its_text_chat(platform, store, caplog):
    add_question(store)
    client = connect(platform, store, FakeVoiceChannel(LIT_CHANNEL_ID, granted=CAN_POST))

    with caplog.at_level(logging.WARNING):
        interaction = asyncio.run(start(client))

    assert interaction.replies()[0].startswith("I can't post questions in this channel: I need Connect here.")
    assert store.game_rows == {}
    assert "lacks Connect" in caplog.text


def test_a_game_the_bot_can_no_longer_post_in_ends_as_interrupted(platform, store, caplog):
    add_question(store)
    channel = books()
    client = connect(platform, store, channel)
    channel.fail_with = discord.Forbidden(SimpleNamespace(status=403, reason="Forbidden"), "Missing Access")

    async def scenario():
        await start(client)
        await eventually(lambda: client.games.get(LIT_CHANNEL_ID) is None)

    with caplog.at_level(logging.ERROR):
        asyncio.run(scenario())

    [game] = store.game_rows.values()
    assert (game.status, game.end_reason) == (GameStatus.ENDED, EndReason.INTERRUPTED)
    assert "failed; ending it" in caplog.text


def test_games_a_restart_interrupted_are_ended_then_announced(platform, store):
    add_question(store)
    channel = books()
    client = connect(platform, store, channel)

    async def scenario():
        game_id = await client.use_cases.start_game.execute(StartGameRequest(actor_id=MEMBER_ID, channel_id=LIT_CHANNEL_ID))
        round_id = await client.use_cases.ask_next_question.execute(AskNextQuestionRequest(game_id=game_id))
        ended = await end_interrupted_games(client)
        await announce_interrupted(client, ended)
        return game_id, round_id, ended

    game_id, round_id, ended = asyncio.run(scenario())

    assert ended == [game_id]
    assert store.game_rows[game_id].end_reason is EndReason.INTERRUPTED
    assert store.round_rows[round_id].closed
    assert "The game was interrupted" in channel.sent[-1].embed.description


def test_a_win_on_another_question_does_not_wake_the_runner(platform, store):
    add_question(store)
    channel = books()
    client = connect(platform, store, channel, question_seconds=30)

    async def scenario():
        await start(client)
        await eventually(lambda: questions_posted(channel))
        runner = client.games.get(LIT_CHANNEL_ID)
        client.games.round_won(LIT_CHANNEL_ID, round_of(questions_posted(channel)[0]) + 1)
        await asyncio.sleep(0.05)
        still_open = questions_posted(channel)[0].edits == []
        await stop(client)
        await finish(client)
        return still_open, runner

    still_open, runner = asyncio.run(scenario())
    assert still_open
