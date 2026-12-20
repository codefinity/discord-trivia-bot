"""The trivia question, and the rules for its text, its choices, its hint, its topic and its review."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass, replace
from enum import StrEnum

from bot.core.domain.errors import InvalidChoices, InvalidHint, InvalidQuestion, QuestionNotPending

# A question is shown as a Discord embed: its text and its four choices in the
# description (4096 characters), its hint in a field (1024). These limits keep
# the whole card well inside Discord's 6000-character limit for an embed, and
# keep a question quick to read while the clock runs.
QUESTION_MAX_LENGTH = 1000
CHOICE_MAX_LENGTH = 100
HINT_MAX_LENGTH = 200
TOPIC_MAX_LENGTH = 50
CHOICE_COUNT = 4


class Choice(StrEnum):
    """One of a question's four choices, as the buttons name them."""

    A = "A"
    B = "B"
    C = "C"
    D = "D"

    @property
    def index(self) -> int:
        """Its position among the choices, from 0."""
        return list(Choice).index(self)


class QuestionStatus(StrEnum):
    """Where a question is in its review. Only approved questions are asked."""

    PENDING = "pending"
    APPROVED = "approved"
    REJECTED = "rejected"


class Verdict(StrEnum):
    """An admin's decision about a pending question."""

    APPROVE = "approve"
    REJECT = "reject"


type Choices = tuple[str, str, str, str]


@dataclass(frozen=True)
class NewQuestion:
    """A question as contributed, before the repository gives it an ID. It starts pending."""

    guild_id: int | None
    """The server it was contributed in, whose admins review it. None for the questions the seed script adds."""
    topic: str
    """The topic it belongs to. Every channel of that topic asks it."""
    text: str
    choices: Choices
    answer: Choice
    hint: str
    submitted_by: int


@dataclass(frozen=True)
class Question:
    """A multiple-choice trivia question of one topic, with one correct choice out of four, and a hint."""

    question_id: int
    guild_id: int | None
    topic: str
    text: str
    choices: Choices
    answer: Choice
    hint: str
    submitted_by: int
    status: QuestionStatus
    reviewed_by: int | None

    def is_correct(self, choice: Choice) -> bool:
        return choice is self.answer

    def review(self, verdict: Verdict, reviewer_id: int) -> Question:
        """Return the question approved or rejected by the reviewer, or raise QuestionNotPending.

        A review is final: an approved question may already have been asked,
        and a rejected one is not offered again.
        """
        if self.status is not QuestionStatus.PENDING:
            raise QuestionNotPending(self.status)
        status = QuestionStatus.APPROVED if verdict is Verdict.APPROVE else QuestionStatus.REJECTED
        return replace(self, status=status, reviewed_by=reviewer_id)


def clean_text(raw: str) -> str:
    """Return the question's text without surrounding blank space, or raise InvalidQuestion.

    Line breaks inside the text are kept: Discord shows them, and Markdown too.
    """
    text = raw.strip()
    if not 1 <= len(text) <= QUESTION_MAX_LENGTH:
        raise InvalidQuestion
    return text


def clean_choices(raw: Sequence[str]) -> Choices:
    """Return the four choices, each on one line without extra spaces, or raise InvalidChoices.

    There must be exactly four, none blank or too long, and no two the same
    (ignoring case): two identical choices would make the question unfair.
    """
    choices = [" ".join(choice.split()) for choice in raw]
    if len(choices) != CHOICE_COUNT:
        raise InvalidChoices
    if not all(1 <= len(choice) <= CHOICE_MAX_LENGTH for choice in choices):
        raise InvalidChoices
    if len({choice.casefold() for choice in choices}) != CHOICE_COUNT:
        raise InvalidChoices
    a, b, c, d = choices
    return (a, b, c, d)


def clean_hint(raw: str) -> str:
    """Return the hint on one line, without extra spaces, or raise InvalidHint."""
    hint = " ".join(raw.split())
    if not 1 <= len(hint) <= HINT_MAX_LENGTH:
        raise InvalidHint
    return hint


def clean_topic(raw: str) -> str:
    """Return the topic's name on one line, without extra spaces, or raise ValueError.

    Topics come from the settings (TOPIC_CHANNELS) and the seed file, not from
    members, so a bad one is the operator's to fix, not a DomainError.
    """
    topic = " ".join(raw.split())
    if not 1 <= len(topic) <= TOPIC_MAX_LENGTH:
        raise ValueError(f"a topic must be 1 to {TOPIC_MAX_LENGTH} characters long: {raw!r}")
    return topic
