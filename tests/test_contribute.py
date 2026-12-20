"""/trivia contribute's card: its two forms, Submit and Discard, and the review card it sends (no Discord)."""

import asyncio

import discord

from bot.adapters.driving.discord.ui.contribute import (
    ANSWER_FIELD,
    TO_WRITE_FIELD,
    Action,
    CardButton,
    ChoicesModal,
    Draft,
    QuestionModal,
    card_embed,
    contribute,
)
from bot.core.domain.question import Choice, QuestionStatus
from tests.discord_fakes import FakeInteraction, FakeMessage, FakeTextChannel, connect
from tests.fakes import ADMIN_CHANNEL_ID, LIT_CHANNEL_ID, MEMBER_ID, PLAIN_CHANNEL_ID, SCIENCE_CHANNEL_ID

COMPLETE = Draft(
    text="Who wrote Emma?",
    hint="Also Persuasion.",
    choices=("Jane Austen", "Charlotte Brontë", "George Eliot", "Mary Shelley"),
    answer=Choice.A,
)


def card_message(draft: Draft, topic="Literature", message_id=5000) -> FakeMessage:
    return FakeMessage(message_id, embeds=[card_embed(topic, draft)])


def click(client, action, message, user_id=MEMBER_ID, channel_id=LIT_CHANNEL_ID) -> FakeInteraction:
    interaction = FakeInteraction(client, user_id, channel_id=channel_id, message=message)
    asyncio.run(CardButton(channel_id, action).callback(interaction))
    return interaction


def buttons(view) -> list[tuple[str, bool]]:
    return [(button.item.label, button.item.disabled) for button in view.children]


def test_contribute_answers_with_an_empty_card_for_the_channels_topic(platform, store):
    client = connect(platform, store)
    interaction = FakeInteraction(client, MEMBER_ID, channel_id=SCIENCE_CHANNEL_ID)

    asyncio.run(contribute(interaction))

    [(content, kwargs)] = interaction.response.sent
    assert "**Science** trivia" in content and kwargs["ephemeral"] is True
    assert kwargs["embed"].title == "A new Science question"
    assert [field.name for field in kwargs["embed"].fields] == [TO_WRITE_FIELD]
    assert buttons(kwargs["view"]) == [("Question", False), ("Choices", False), ("Submit", True), ("Discard", False)]
    assert kwargs["view"].children[0].custom_id == f"trivia:contribute:{SCIENCE_CHANNEL_ID}:question"


def test_contribute_is_refused_outside_a_trivia_channel(platform, store):
    client = connect(platform, store)
    interaction = FakeInteraction(client, MEMBER_ID, channel_id=PLAIN_CHANNEL_ID)

    asyncio.run(contribute(interaction))

    assert interaction.replies()[0].startswith("This isn't a trivia channel.")


def test_the_card_keeps_the_whole_draft(platform, store):
    assert Draft.of(card_message(COMPLETE)) == COMPLETE
    assert Draft.of(card_message(Draft())) == Draft()
    assert Draft.of(None) == Draft()


def test_the_question_form_opens_filled_and_updates_only_its_part_of_the_card(platform, store):
    client = connect(platform, store)
    half = Draft(choices=COMPLETE.choices, answer=Choice.B)
    opened = click(client, Action.QUESTION, card_message(half))
    modal = opened.response.modal
    assert isinstance(modal, QuestionModal)
    assert (modal.text_input.default, modal.hint_input.default) == (None, None)

    modal.text_input._value = "  Who wrote\nEmma?  "
    modal.hint_input._value = " Also\n Persuasion. "
    sent = FakeInteraction(client, MEMBER_ID, channel_id=LIT_CHANNEL_ID, message=card_message(half))
    asyncio.run(modal.on_submit(sent))

    edited = sent.response.edited
    assert Draft.of(FakeMessage(embeds=[edited["embed"]])) == Draft(
        text="Who wrote\nEmma?", hint="Also Persuasion.", choices=COMPLETE.choices, answer=Choice.B
    )
    assert buttons(edited["view"])[2] == ("Submit", False)


def test_the_choices_form_opens_filled_and_sets_the_choices_and_the_correct_one(platform, store):
    client = connect(platform, store)
    opened = click(client, Action.CHOICES, card_message(COMPLETE))
    modal = opened.response.modal
    assert isinstance(modal, ChoicesModal)
    assert [modal.choice_inputs[choice].default for choice in Choice] == list(COMPLETE.choices)
    assert [option.default for option in modal.answer_select.options] == [True, False, False, False]
    assert len(modal.children) == 5  # Discord's limit for a form.

    for choice, text in zip(Choice, ["Austen", " Brontë ", "Eliot", "Shelley"], strict=True):
        modal.choice_inputs[choice]._value = text
    modal.answer_select._values = ["C"]
    sent = FakeInteraction(client, MEMBER_ID, channel_id=LIT_CHANNEL_ID, message=card_message(Draft(text="Q?")))
    asyncio.run(modal.on_submit(sent))

    edited = sent.response.edited
    draft = Draft.of(FakeMessage(embeds=[edited["embed"]]))
    assert (draft.text, draft.choices, draft.answer) == ("Q?", ("Austen", "Brontë", "Eliot", "Shelley"), Choice.C)
    assert {field.name: field.value for field in edited["embed"].fields}[ANSWER_FIELD] == "C"
    assert buttons(edited["view"])[2] == ("Submit", True)  # The hint is still to write.


def test_submit_saves_the_question_posts_its_review_card_and_turns_the_card_green(platform, store):
    admins = FakeTextChannel(ADMIN_CHANNEL_ID, name="admins")
    client = connect(platform, store, admins)

    interaction = click(client, Action.SUBMIT, card_message(COMPLETE))

    [question] = store.question_rows.values()
    assert (question.text, question.choices, question.answer, question.hint) == (
        COMPLETE.text,
        COMPLETE.choices,
        COMPLETE.answer,
        COMPLETE.hint,
    )
    assert (question.topic, question.status, question.submitted_by) == ("Literature", QuestionStatus.PENDING, MEMBER_ID)
    [edit] = interaction.edits
    assert edit["content"].startswith("Thanks! Your question was sent for review.")
    assert (edit["embed"].colour, edit["view"]) == (discord.Colour.green(), None)
    [card] = admins.sent
    assert card.content == "A new Literature question is waiting for review."


def test_a_second_click_on_submit_does_not_submit_twice(platform, store):
    client = connect(platform, store, FakeTextChannel(ADMIN_CHANNEL_ID))
    message = card_message(COMPLETE)

    click(client, Action.SUBMIT, message)
    second = click(client, Action.SUBMIT, message)

    assert len(store.question_rows) == 1
    assert second.edits == [] and second.replies() == []


def test_a_refused_question_stays_on_the_card_to_fix(platform, store):
    client = connect(platform, store, FakeTextChannel(ADMIN_CHANNEL_ID))
    same_twice = Draft(text="Q?", hint="h", choices=("Paris", "paris", "Rome", "Oslo"), answer=Choice.A)
    message = card_message(same_twice)

    refused = click(client, Action.SUBMIT, message)

    assert store.question_rows == {}
    assert refused.edits == []
    assert refused.replies() == ["Write four different choices, each 1 to 100 characters long."]
    click(client, Action.SUBMIT, message)  # Released: it can be submitted again once fixed.
    assert refused.replies() == ["Write four different choices, each 1 to 100 characters long."]


def test_an_incomplete_card_cannot_be_submitted(platform, store):
    client = connect(platform, store)

    interaction = click(client, Action.SUBMIT, card_message(Draft(text="Q?")))

    assert store.question_rows == {}
    assert interaction.replies() == ["Write the question, its hint, its four choices and the correct one first."]


def test_discard_throws_the_draft_away(platform, store):
    client = connect(platform, store)

    interaction = click(client, Action.DISCARD, card_message(COMPLETE))

    assert interaction.response.edited == {
        "content": "You discarded this draft. Use `/trivia contribute` to write another.",
        "embed": None,
        "view": None,
    }
