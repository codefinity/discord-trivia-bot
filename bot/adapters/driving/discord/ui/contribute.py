"""Discord UI for /trivia contribute: a card in the chat where a member writes a question, and submits it for review.

/trivia contribute, in a trivia channel, answers with a card that only the
member sees (an ephemeral message), for a question of the channel's topic,
with four buttons:

- Question opens a pop-up form (a modal) with the question and its hint.
- Choices opens another with the four choices, and a menu to pick the correct one.
- Submit, once everything is written, saves the question as pending. Its review
  card appears in the admin channel of the server (review.py), and the card
  says it was sent.
- Discard throws the draft away.

A Discord form holds at most five boxes, and a question needs seven (the
question, four choices, the correct one and the hint), hence two forms. Each
form opens filled with what the card shows, and sending it updates the card.

The draft is kept in the card itself, in its embed, so nothing is stored
before Submit, and the card's buttons, which are DynamicItems, keep working
after a restart. The forms are not DynamicItems: discord.py keeps them in
memory, under a random custom ID, for MODAL_TIMEOUT. A form left open longer
than that, or across a restart, can't be sent; the card keeps the draft, and
its button opens a new form.
"""

import re
from collections.abc import Sequence
from dataclasses import dataclass, replace
from enum import StrEnum
from typing import Any, Self

import discord

from bot.adapters.driving.discord.ui.messages import client_of, refuse, reply, report_failure
from bot.core.domain.errors import DomainError, NotATriviaChannel
from bot.core.domain.question import CHOICE_MAX_LENGTH, HINT_MAX_LENGTH, QUESTION_MAX_LENGTH, Choice
from bot.core.ports.driving.commands.curation import SubmitQuestionRequest

MODAL_TIMEOUT = 60 * 60  # seconds: how long a member has to fill in a form
FORGET_AFTER = 10_000  # how many submitted cards SentDrafts remembers

QUESTION_EMOJI = "\N{MEMO}"
CHOICES_EMOJI = "\N{INPUT SYMBOL FOR LATIN CAPITAL LETTERS}"
SUBMIT_EMOJI = "\N{INCOMING ENVELOPE}"
DISCARDED = "You discarded this draft. Use `/trivia contribute` to write another."

# The names of the card's fields, which Draft.of reads back.
HINT_FIELD = "Hint"
ANSWER_FIELD = "Correct answer"
TO_WRITE_FIELD = "Still to write"


def choice_field(choice: Choice) -> str:
    return f"Choice {choice.value}"


class Action(StrEnum):
    """What a button on the card does."""

    QUESTION = "question"
    CHOICES = "choices"
    SUBMIT = "submit"
    DISCARD = "discard"


@dataclass(frozen=True)
class Draft:
    """What the member has written so far. Empty strings, or None, for the parts still to write."""

    text: str = ""
    hint: str = ""
    choices: tuple[str, str, str, str] = ("", "", "", "")
    answer: Choice | None = None

    @classmethod
    def of(cls, message: discord.Message | None) -> Self:
        """The draft a card shows: the question in its embed's description, the rest in its fields."""
        if message is None or not message.embeds:
            return cls()
        embed = message.embeds[0]
        fields = {field.name: field.value or "" for field in embed.fields}
        try:
            answer: Choice | None = Choice(fields.get(ANSWER_FIELD, ""))
        except ValueError:
            answer = None
        a, b, c, d = (fields.get(choice_field(choice), "") for choice in Choice)
        return cls(text=embed.description or "", hint=fields.get(HINT_FIELD, ""), choices=(a, b, c, d), answer=answer)

    def with_question(self, text: str, hint: str) -> Self:
        """The draft with the question and hint the member wrote, cleaned as SubmitQuestion will clean them."""
        return replace(self, text=text.strip(), hint=" ".join(hint.split()))

    def with_choices(self, choices: Sequence[str], answer: Choice | None) -> Self:
        """The draft with the choices the member wrote, each on one line, and the correct one."""
        a, b, c, d = (" ".join(choice.split()) for choice in choices)
        return replace(self, choices=(a, b, c, d), answer=answer)

    @property
    def question_written(self) -> bool:
        return bool(self.text and self.hint)

    @property
    def choices_written(self) -> bool:
        return all(self.choices) and self.answer is not None

    @property
    def complete(self) -> bool:
        return self.question_written and self.choices_written


# --- /trivia contribute ---------------------------------------------------------


async def contribute(interaction: discord.Interaction) -> None:
    """Answer with an empty card for a question of the channel's topic."""
    channel_id = interaction.channel_id or 0
    topic = client_of(interaction).topic_channels.get(channel_id)
    # Check the channel before the member writes their question, not after.
    # SubmitQuestion checks again, with the member's access.
    if topic is None:
        await refuse(interaction, NotATriviaChannel())
        return
    draft = Draft()
    await interaction.response.send_message(
        card_message(topic), embed=card_embed(topic, draft), view=card_view(channel_id, draft), ephemeral=True
    )


# --- The card ----------------------------------------------------------------------


def card_message(topic: str) -> str:
    return (
        f"Contribute a question to the **{topic}** trivia. Click **Question** to write it with a hint, "
        "and **Choices** for its four choices and the correct one. Then **Submit** it, for an admin "
        "to review. Only you can see this card."
    )


def card_embed(topic: str, draft: Draft) -> discord.Embed:
    """The question as written so far, and what is still to write."""
    embed = discord.Embed(
        title=f"A new {topic} question", description=draft.text or None, colour=discord.Colour.blurple()
    )
    for choice, text in zip(Choice, draft.choices, strict=True):
        if text:
            embed.add_field(name=choice_field(choice), value=text, inline=False)
    if draft.answer is not None:
        embed.add_field(name=ANSWER_FIELD, value=draft.answer.value, inline=False)
    if draft.hint:
        embed.add_field(name=HINT_FIELD, value=draft.hint, inline=False)
    missing = []
    if not draft.question_written:
        missing.append("The question and its hint: click **Question**.")
    if not draft.choices_written:
        missing.append("The four choices and the correct one: click **Choices**.")
    if missing:
        embed.add_field(name=TO_WRITE_FIELD, value="\n".join(missing), inline=False)
    embed.set_footer(text="An admin reviews it before any game asks it.")
    return embed


def card_view(channel_id: int, draft: Draft) -> discord.ui.View:
    """Question, Choices, Submit (once everything is written) and Discard."""
    view = discord.ui.View(timeout=None)
    view.add_item(CardButton(channel_id, Action.QUESTION))
    view.add_item(CardButton(channel_id, Action.CHOICES))
    view.add_item(CardButton(channel_id, Action.SUBMIT, disabled=not draft.complete))
    view.add_item(CardButton(channel_id, Action.DISCARD))
    return view


def sent_message(topic: str) -> str:
    return (
        f"Thanks! Your question was sent for review. Once an admin approves it, it joins the {topic} "
        "trivia, and the topic's channels will ask it."
    )


def sent_embed(topic: str, draft: Draft) -> discord.Embed:
    embed = card_embed(topic, draft)
    embed.colour = discord.Colour.green()
    embed.set_footer(text="Sent for review.")
    return embed


BUTTONS: dict[Action, tuple[str, str | None, discord.ButtonStyle]] = {  # label, emoji, style
    Action.QUESTION: ("Question", QUESTION_EMOJI, discord.ButtonStyle.primary),
    Action.CHOICES: ("Choices", CHOICES_EMOJI, discord.ButtonStyle.primary),
    Action.SUBMIT: ("Submit", SUBMIT_EMOJI, discord.ButtonStyle.success),
    Action.DISCARD: ("Discard", None, discord.ButtonStyle.secondary),
}


class CardButton(
    discord.ui.DynamicItem[discord.ui.Button],
    template=r"trivia:contribute:(?P<channel_id>[0-9]+):(?P<action>question|choices|submit|discard)",
):
    """A button on the /trivia contribute card. Its custom ID carries the channel the question is for."""

    def __init__(self, channel_id: int, action: Action, *, disabled: bool = False) -> None:
        label, emoji, style = BUTTONS[action]
        super().__init__(
            discord.ui.Button(
                label=label,
                emoji=emoji,
                style=style,
                disabled=disabled,
                custom_id=f"trivia:contribute:{channel_id}:{action.value}",
            )
        )
        self.channel_id = channel_id
        self.action = action

    @classmethod
    async def from_custom_id(
        cls, interaction: discord.Interaction, item: discord.ui.Item[Any], match: re.Match[str], /
    ) -> Self:
        return cls(int(match["channel_id"]), Action(match["action"]))

    async def callback(self, interaction: discord.Interaction) -> None:
        # discord.py only logs a DynamicItem's errors, so tell the member here.
        try:
            match self.action:
                case Action.QUESTION:
                    draft = Draft.of(interaction.message)
                    await interaction.response.send_modal(QuestionModal(self.channel_id, draft))
                case Action.CHOICES:
                    draft = Draft.of(interaction.message)
                    await interaction.response.send_modal(ChoicesModal(self.channel_id, draft))
                case Action.SUBMIT:
                    await submit(interaction, self.channel_id)
                case Action.DISCARD:
                    await interaction.response.edit_message(content=DISCARDED, embed=None, view=None)
        except Exception as error:
            await report_failure(interaction, error)


def topic_of(interaction: discord.Interaction, channel_id: int) -> str:
    """The channel's topic, for the card. SubmitQuestion refuses a channel that is no longer a trivia channel."""
    return client_of(interaction).topic_channels.get(channel_id, "trivia")


async def redraw(interaction: discord.Interaction, channel_id: int, draft: Draft) -> None:
    """Show the updated draft on the card the form was opened from."""
    topic = topic_of(interaction, channel_id)
    await interaction.response.edit_message(
        content=card_message(topic), embed=card_embed(topic, draft), view=card_view(channel_id, draft)
    )


# --- The forms ----------------------------------------------------------------------


class QuestionModal(discord.ui.Modal, title="Write the question"):
    """The question and its hint, filled with the card's draft."""

    def __init__(self, channel_id: int, draft: Draft) -> None:
        super().__init__(timeout=MODAL_TIMEOUT)
        self.channel_id = channel_id
        self.draft = draft
        self.text_input = discord.ui.TextInput(
            style=discord.TextStyle.paragraph,
            default=draft.text or None,
            placeholder="Such as: Who wrote Pride and Prejudice?",
            min_length=1,
            max_length=QUESTION_MAX_LENGTH,
        )
        self.hint_input = discord.ui.TextInput(
            default=draft.hint or None,
            placeholder="Such as: She also wrote Emma.",
            min_length=1,
            max_length=HINT_MAX_LENGTH,
        )
        self.add_item(
            discord.ui.Label(text="Question", description="What players must answer.", component=self.text_input)
        )
        self.add_item(
            discord.ui.Label(
                text="Hint",
                description="Shown halfway through if nobody has got it yet. Don't give the answer away!",
                component=self.hint_input,
            )
        )

    async def on_submit(self, interaction: discord.Interaction) -> None:
        try:
            # The card as it is now, in case the other form changed it meanwhile.
            current = Draft.of(interaction.message) if interaction.message is not None else self.draft
            await redraw(interaction, self.channel_id, current.with_question(self.text_input.value, self.hint_input.value))
        except Exception as error:
            await report_failure(interaction, error)


class ChoicesModal(discord.ui.Modal, title="Write the choices"):
    """The four choices, and a menu to pick the correct one, filled with the card's draft."""

    def __init__(self, channel_id: int, draft: Draft) -> None:
        super().__init__(timeout=MODAL_TIMEOUT)
        self.channel_id = channel_id
        self.draft = draft
        self.choice_inputs = {
            choice: discord.ui.TextInput(
                default=draft.choices[choice.index] or None, min_length=1, max_length=CHOICE_MAX_LENGTH
            )
            for choice in Choice
        }
        for choice, text_input in self.choice_inputs.items():
            self.add_item(discord.ui.Label(text=choice_field(choice), component=text_input))
        self.answer_select = discord.ui.Select(
            placeholder="Which choice is correct?",
            options=[
                discord.SelectOption(label=choice_field(choice), value=choice.value, default=choice is draft.answer)
                for choice in Choice
            ],
            min_values=1,
            max_values=1,
            required=True,
        )
        self.add_item(
            discord.ui.Label(
                text=ANSWER_FIELD, description="Players who pick it win the point.", component=self.answer_select
            )
        )

    async def on_submit(self, interaction: discord.Interaction) -> None:
        try:
            current = Draft.of(interaction.message) if interaction.message is not None else self.draft
            values = self.answer_select.values
            answer = Choice(values[0]) if values else None
            choices = [self.choice_inputs[choice].value for choice in Choice]
            await redraw(interaction, self.channel_id, current.with_choices(choices, answer))
        except Exception as error:
            await report_failure(interaction, error)


# --- Submit ---------------------------------------------------------------------------


class SentDrafts:
    """The cards whose Submit was clicked, so that a second click doesn't submit the question twice.

    Discord lets a member click again while the first click is handled. A card
    is claimed before its question is saved, and released only if saving fails.
    It remembers the last FORGET_AFTER cards; by then they have no buttons.
    """

    def __init__(self, forget_after: int = FORGET_AFTER) -> None:
        self._forget_after = forget_after
        self._message_ids: dict[int, None] = {}  # oldest first

    def claim(self, message_id: int) -> bool:
        """Claim the card for submitting. False if it was claimed already."""
        if message_id in self._message_ids:
            return False
        self._message_ids[message_id] = None
        if len(self._message_ids) > self._forget_after:
            del self._message_ids[next(iter(self._message_ids))]
        return True

    def release(self, message_id: int) -> None:
        self._message_ids.pop(message_id, None)


async def submit(interaction: discord.Interaction, channel_id: int) -> None:
    """Submit the card's question for review, then show on the card that it was sent."""
    await interaction.response.defer()  # Acknowledges the click; the card is edited below.
    message = interaction.message
    client = client_of(interaction)
    if message is None or not client.sent_drafts.claim(message.id):
        return  # Another click is submitting it, or has submitted it.
    draft = Draft.of(message)
    if not draft.complete or draft.answer is None:
        # Submit is disabled until then; an old card could still send the click.
        client.sent_drafts.release(message.id)
        await reply(interaction, "Write the question, its hint, its four choices and the correct one first.")
        return
    try:
        # main.py's PostReviewCards posts the review card too.
        await client.use_cases.submit_question.execute(
            SubmitQuestionRequest(
                actor_id=interaction.user.id,
                channel_id=channel_id,
                text=draft.text,
                choices=draft.choices,
                answer=draft.answer,
                hint=draft.hint,
            )
        )
    except DomainError as error:
        client.sent_drafts.release(message.id)
        await refuse(interaction, error)  # The card keeps the draft, to fix and submit again.
        return
    except BaseException:
        client.sent_drafts.release(message.id)
        raise
    topic = topic_of(interaction, channel_id)
    await interaction.edit_original_response(content=sent_message(topic), embed=sent_embed(topic, draft), view=None)
