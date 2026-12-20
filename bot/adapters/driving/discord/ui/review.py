"""Discord UI for reviewing contributions: the review card in each server's admin channel.

Every contributed question gets a review card in the admin channel of its
server (ADMIN_CHANNEL_IDS), a channel that only the server's admins can see:
that is how the admins are told. Its Approve and Reject buttons review the
question; the card then shows who reviewed it, and loses its buttons. The core
decides which channel that is and who may review (use_cases/access.py): the
members who can see the admin channel, and those with Manage Server.

main.py wraps SubmitQuestion in PostReviewCards. The card is Discord's
business, so the core's SubmitQuestion doesn't post it.
"""

import logging
import re
from typing import TYPE_CHECKING, Any, Self

import discord

from bot.adapters.driving.discord.ui.messages import client_of, refuse, report_failure
from bot.adapters.driving.discord.ui.permissions import CHAT_CHANNELS, ChatChannel, lacks_access, missing_permissions
from bot.core.domain.errors import DomainError, QuestionNotPending
from bot.core.domain.question import Choice, QuestionStatus, Verdict
from bot.core.ports.driving.commands.curation import (
    ReviewQuestionRequest,
    SubmitQuestionRequest,
    SubmitQuestionUseCase,
)
from bot.core.ports.driving.queries.curation import GetReviewCardRequest, ReviewCard

if TYPE_CHECKING:
    from bot.adapters.driving.discord.client import TriviaClient

log = logging.getLogger(__name__)

APPROVE_EMOJI = "\N{WHITE HEAVY CHECK MARK}"
REJECT_EMOJI = "\N{CROSS MARK}"
CHOICE_EMOJI = {
    Choice.A: "\N{REGIONAL INDICATOR SYMBOL LETTER A}",
    Choice.B: "\N{REGIONAL INDICATOR SYMBOL LETTER B}",
    Choice.C: "\N{REGIONAL INDICATOR SYMBOL LETTER C}",
    Choice.D: "\N{REGIONAL INDICATOR SYMBOL LETTER D}",
}


# --- The card ---------------------------------------------------------------------


def review_message(card: ReviewCard) -> str:
    """The line above the card, which also shows in notifications."""
    topic = card.question.topic
    match card.question.status:
        case QuestionStatus.APPROVED:
            return f"A {topic} question was approved."
        case QuestionStatus.REJECTED:
            return f"A {topic} question was rejected."
        case _:
            return f"A new {topic} question is waiting for review."


def review_embed(card: ReviewCard) -> discord.Embed:
    """The question with its correct choice marked, its hint, who contributed it and, once reviewed, who reviewed it."""
    question = card.question
    match question.status:
        case QuestionStatus.APPROVED:
            colour, reviewed, footer = (
                discord.Colour.green(),
                "Approved by",
                "Approved: the topic's channels now ask it.",
            )
        case QuestionStatus.REJECTED:
            colour, reviewed, footer = (discord.Colour.red(), "Rejected by", "Rejected: it will never be asked.")
        case _:
            colour, reviewed, footer = (
                discord.Colour.gold(),
                None,
                "Approve to add it to the topic's questions, or reject it. A review is final.",
            )
    choices = "\n".join(
        f"{APPROVE_EMOJI} **{text}**" if choice is question.answer else f"{CHOICE_EMOJI[choice]} {text}"
        for choice, text in zip(Choice, question.choices, strict=True)
    )
    embed = discord.Embed(
        title=f"{question.topic} question",
        description=f"{question.text}\n\n{choices}",
        colour=colour,
        timestamp=question.submitted_at,
    )
    embed.add_field(name="Hint", value=question.hint, inline=False)
    embed.add_field(name="Contributed by", value=f"<@{question.submitted_by}>")
    if reviewed is not None and question.reviewed_by is not None:
        embed.add_field(name=reviewed, value=f"<@{question.reviewed_by}>")
    embed.set_footer(text=f"Question {question.question_id} · {footer}")
    return embed


def review_view(card: ReviewCard) -> discord.ui.View | None:
    """Approve and Reject while the question waits for review; no buttons once it has been reviewed."""
    if card.question.status is not QuestionStatus.PENDING:
        return None
    view = discord.ui.View(timeout=None)
    view.add_item(ReviewButton(card.question.question_id, Verdict.APPROVE))
    view.add_item(ReviewButton(card.question.question_id, Verdict.REJECT))
    return view


class ReviewButton(
    discord.ui.DynamicItem[discord.ui.Button],
    template=r"trivia:review:(?P<question_id>[0-9]+):(?P<verdict>approve|reject)",
):
    """Approves or rejects a question, then redraws its review card."""

    def __init__(self, question_id: int, verdict: Verdict) -> None:
        approve = verdict is Verdict.APPROVE
        super().__init__(
            discord.ui.Button(
                label="Approve" if approve else "Reject",
                emoji=APPROVE_EMOJI if approve else REJECT_EMOJI,
                style=discord.ButtonStyle.success if approve else discord.ButtonStyle.danger,
                custom_id=f"trivia:review:{question_id}:{verdict.value}",
            )
        )
        self.question_id = question_id
        self.verdict = verdict

    @classmethod
    async def from_custom_id(
        cls, interaction: discord.Interaction, item: discord.ui.Item[Any], match: re.Match[str], /
    ) -> Self:
        return cls(int(match["question_id"]), Verdict(match["verdict"]))

    async def callback(self, interaction: discord.Interaction) -> None:
        # discord.py only logs a DynamicItem's errors, so tell the admin here.
        try:
            await review(interaction, self.question_id, self.verdict)
        except Exception as error:
            await report_failure(interaction, error)


async def review(interaction: discord.Interaction, question_id: int, verdict: Verdict) -> None:
    """Record the admin's review, then redraw the card they clicked to show it."""
    await interaction.response.defer()  # Acknowledges the click; the card is edited below.
    use_cases = client_of(interaction).use_cases
    already_reviewed: QuestionNotPending | None = None
    try:
        await use_cases.review_question.execute(
            ReviewQuestionRequest(actor_id=interaction.user.id, question_id=question_id, verdict=verdict)
        )
    except QuestionNotPending as error:
        # Another admin reviewed it first: the card shows their review.
        already_reviewed = error
    except DomainError as error:
        await refuse(interaction, error)
        return
    try:
        card = await use_cases.get_review_card.execute(
            GetReviewCardRequest(actor_id=interaction.user.id, question_id=question_id)
        )
    except DomainError as error:
        await refuse(interaction, error)
        return
    await interaction.edit_original_response(
        content=review_message(card), embed=review_embed(card), view=review_view(card)
    )
    if already_reviewed is not None:
        await refuse(interaction, already_reviewed)


# --- Posting the card -------------------------------------------------------------


async def post_review_card(client: "TriviaClient", *, question_id: int, submitter_id: int) -> None:
    """Post the question's review card in the admin channel of its server.

    A failure is logged, not raised: the question is saved either way, and
    still waits for review.
    """
    try:
        card = await client.use_cases.get_review_card.execute(
            GetReviewCardRequest(actor_id=submitter_id, question_id=question_id)
        )
    except Exception:
        log.exception("Could not read question %s to post its review card", question_id)
        return
    if card.admin_channel_id is None:
        log.warning(
            "Question %s has no review card: its server has no admin channel (see ADMIN_CHANNEL_IDS).",
            question_id,
        )
        return
    channel = client.get_channel(card.admin_channel_id)
    if not isinstance(channel, CHAT_CHANNELS):
        log.error("Admin channel %s is not a text or voice channel the bot can see", card.admin_channel_id)
        return
    # Discord tells the bot about a private channel it isn't allowed into,
    # but refuses to let it post there (403 Missing Access).
    missing = missing_permissions(channel)
    if missing:
        log.warning("Question %s has no review card: %s.", question_id, lacks_access(channel, missing))
        return
    try:
        await channel.send(
            review_message(card),
            embed=review_embed(card),
            view=review_view(card),
            allowed_mentions=discord.AllowedMentions.none(),
        )
    except discord.HTTPException:
        log.warning(
            "Could not post the review card of question %s in admin channel %s",
            question_id,
            channel.id,
            exc_info=True,
        )


class PostReviewCards(SubmitQuestionUseCase):
    """Submits the question, then posts its review card in the admin channel of its server."""

    def __init__(self, submit: SubmitQuestionUseCase, client: "TriviaClient") -> None:
        self._submit = submit
        self._client = client

    async def execute(self, request: SubmitQuestionRequest) -> int:
        question_id = await self._submit.execute(request)
        await post_review_card(self._client, question_id=question_id, submitter_id=request.actor_id)
        return question_id


# --- Checking the setup -----------------------------------------------------------


def check_admin_channels(client: "TriviaClient") -> None:
    """Log what keeps the admin channels from working. on_ready runs it.

    It follows the core's rule (use_cases/access.admin_channel): each server
    uses the first of its channels, by ID, that the bot can see and @everyone can't.
    """
    used: dict[int, ChatChannel] = {}  # server ID -> its admin channel
    for channel_id in sorted(client.admin_channel_ids):
        channel = client.get_channel(channel_id)
        if not isinstance(channel, CHAT_CHANNELS):
            log.error(
                "Admin channel %s in ADMIN_CHANNEL_IDS is not a text or voice channel the bot can see. "
                "Let the bot's role see the channel.",
                channel_id,
            )
            continue
        guild = channel.guild
        if channel.permissions_for(guild.default_role).view_channel:
            log.error(
                "Admin channel %r in %r is visible to @everyone, so the bot ignores it: every member "
                "who can see it could approve questions. Hide it from @everyone.",
                channel.name,
                guild.name,
            )
            continue
        if guild.id in used:
            log.warning(
                "%r has more than one admin channel: the bot uses %r, and ignores %r",
                guild.name,
                used[guild.id].name,
                channel.name,
            )
            continue
        used[guild.id] = channel
        missing = missing_permissions(channel)
        if missing:
            log.warning("The bot can't post review cards: %s.", lacks_access(channel, missing))
        else:
            log.info("Admins review contributions in %r in %r", channel.name, guild.name)

    trivia_guilds = {  # server ID -> server
        channel.guild.id: channel.guild
        for channel in map(client.get_channel, client.topic_channels)
        if isinstance(channel, CHAT_CHANNELS)
    }
    for guild_id, guild in sorted(trivia_guilds.items()):
        if guild_id not in used:
            log.warning(
                "%r has no admin channel, so contributions in its trivia channels get no review card "
                "(see ADMIN_CHANNEL_IDS)",
                guild.name,
            )
