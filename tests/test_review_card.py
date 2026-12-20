"""The review card in the admin channel: posting it, Approve and Reject, and the setup check (no Discord)."""

import asyncio
import logging
from types import SimpleNamespace

import discord

from bot.adapters.driving.discord.ui.review import (
    check_admin_channels,
    review,
    review_embed,
    review_message,
    review_view,
)
from bot.core.domain.question import Choice, QuestionStatus, Verdict
from bot.core.ports.driving.commands.curation import SubmitQuestionRequest
from bot.core.ports.driving.queries.curation import QuestionSummary, ReviewCard
from tests.discord_fakes import FakeClient, FakeInteraction, FakeTextChannel, connect, fake_guild
from tests.fakes import (
    ADMIN_CHANNEL_ID,
    ADMIN_ID,
    LIT_CHANNEL_ID,
    MANAGER_ID,
    MEMBER_ID,
    OTHER_MEMBER_ID,
    REVIEWED_AT,
    SUBMITTED_AT,
)


def summary(status=QuestionStatus.PENDING, reviewed_by=None) -> QuestionSummary:
    return QuestionSummary(
        question_id=7,
        guild_id=1,
        topic="Literature",
        text="Who wrote Emma?",
        choices=("Austen", "Brontë", "Eliot", "Shelley"),
        answer=Choice.A,
        hint="Also Persuasion.",
        status=status,
        submitted_by=MEMBER_ID,
        submitted_at=SUBMITTED_AT,
        reviewed_by=reviewed_by,
        reviewed_at=REVIEWED_AT if reviewed_by is not None else None,
    )


def fields(embed):
    return {field.name: field.value for field in embed.fields}


def submit(client):
    request = SubmitQuestionRequest(
        actor_id=MEMBER_ID,
        channel_id=LIT_CHANNEL_ID,
        text="Who wrote Emma?",
        choices=("Austen", "Brontë", "Eliot", "Shelley"),
        answer=Choice.A,
        hint="Also Persuasion.",
    )
    return asyncio.run(client.use_cases.submit_question.execute(request))


def click(client, question_id, verdict, user_id=ADMIN_ID) -> FakeInteraction:
    interaction = FakeInteraction(client, user_id, channel_id=ADMIN_CHANNEL_ID)
    asyncio.run(review(interaction, question_id, verdict))
    return interaction


def test_a_pending_card_shows_the_question_its_answer_and_hint_with_approve_and_reject():
    card = ReviewCard(question=summary(), admin_channel_id=ADMIN_CHANNEL_ID)

    embed = review_embed(card)

    assert review_message(card) == "A new Literature question is waiting for review."
    assert embed.title == "Literature question" and embed.colour == discord.Colour.gold()
    assert "\N{WHITE HEAVY CHECK MARK} **Austen**" in embed.description
    assert fields(embed) == {"Hint": "Also Persuasion.", "Contributed by": f"<@{MEMBER_ID}>"}
    assert [button.custom_id for button in review_view(card).children] == ["trivia:review:7:approve", "trivia:review:7:reject"]


def test_a_reviewed_card_says_who_reviewed_it_and_loses_its_buttons():
    approved = ReviewCard(question=summary(QuestionStatus.APPROVED, ADMIN_ID), admin_channel_id=ADMIN_CHANNEL_ID)
    rejected = ReviewCard(question=summary(QuestionStatus.REJECTED, ADMIN_ID), admin_channel_id=ADMIN_CHANNEL_ID)

    assert fields(review_embed(approved))["Approved by"] == f"<@{ADMIN_ID}>"
    assert fields(review_embed(rejected))["Rejected by"] == f"<@{ADMIN_ID}>"
    assert review_view(approved) is None and review_view(rejected) is None
    assert review_message(rejected) == "A Literature question was rejected."


def test_a_contribution_posts_its_review_card_in_the_admin_channel_without_pinging(platform, store):
    admins = FakeTextChannel(ADMIN_CHANNEL_ID, name="admins")
    client = connect(platform, store, admins)

    submit(client)

    [card] = admins.sent
    assert card.kwargs["allowed_mentions"].users is False
    assert len(card.kwargs["view"].children) == 2


def test_a_card_that_cannot_be_posted_is_logged_and_the_question_kept(platform, store, caplog):
    admins = FakeTextChannel(ADMIN_CHANNEL_ID, granted=("view_channel",))
    client = connect(platform, store, admins)

    with caplog.at_level(logging.WARNING):
        submit(client)

    assert admins.sent == [] and len(store.question_rows) == 1
    assert "has no review card" in caplog.text and "lacks Send Messages, Embed Links" in caplog.text


def test_a_failed_post_is_logged_not_raised(platform, store, caplog):
    admins = FakeTextChannel(ADMIN_CHANNEL_ID)
    admins.fail_with = discord.Forbidden(SimpleNamespace(status=403, reason="Forbidden"), "Missing Access")
    client = connect(platform, store, admins)

    with caplog.at_level(logging.WARNING):
        submit(client)

    assert len(store.question_rows) == 1
    assert "Could not post the review card" in caplog.text


def test_approve_redraws_the_card_green(platform, store):
    client = connect(platform, store, FakeTextChannel(ADMIN_CHANNEL_ID))
    question_id = submit(client)

    interaction = click(client, question_id, Verdict.APPROVE, MANAGER_ID)

    [edit] = interaction.edits
    assert edit["content"] == "A Literature question was approved."
    assert edit["embed"].colour == discord.Colour.green() and edit["view"] is None
    assert store.question_rows[question_id].status is QuestionStatus.APPROVED


def test_a_member_who_is_not_an_admin_is_refused(platform, store):
    client = connect(platform, store, FakeTextChannel(ADMIN_CHANNEL_ID))
    question_id = submit(client)

    interaction = click(client, question_id, Verdict.APPROVE, OTHER_MEMBER_ID)

    assert interaction.edits == []
    assert interaction.replies()[0].startswith("Only admins can review questions")


def test_a_question_already_reviewed_redraws_the_card_and_says_so(platform, store):
    client = connect(platform, store, FakeTextChannel(ADMIN_CHANNEL_ID))
    question_id = submit(client)
    click(client, question_id, Verdict.REJECT)

    interaction = click(client, question_id, Verdict.APPROVE, MANAGER_ID)

    assert interaction.edits[0]["content"] == "A Literature question was rejected."
    assert interaction.replies() == ["That question has already been rejected."]


def test_the_setup_check_logs_what_keeps_admin_channels_from_working(caplog):
    guild = fake_guild()
    public = FakeTextChannel(40, name="public", guild=guild, everyone_can_view=True)
    good = FakeTextChannel(41, name="admins", guild=guild)
    extra = FakeTextChannel(42, name="extra", guild=guild)
    other_guild = fake_guild(2, "Labs")
    trivia_elsewhere = FakeTextChannel(30, name="novels", guild=other_guild)
    client = FakeClient(
        [public, good, extra, trivia_elsewhere],
        topic_channels={30: "Literature"},
        admin_channel_ids=frozenset({40, 41, 42, 43}),
    )

    with caplog.at_level(logging.INFO):
        check_admin_channels(client)

    assert "Admin channel 43 in ADMIN_CHANNEL_IDS is not a text or voice channel the bot can see" in caplog.text
    assert "'public' in 'Bookworms' is visible to @everyone" in caplog.text
    assert "the bot uses 'admins', and ignores 'extra'" in caplog.text
    assert "Admins review contributions in 'admins' in 'Bookworms'" in caplog.text
    assert "'Labs' has no admin channel" in caplog.text
