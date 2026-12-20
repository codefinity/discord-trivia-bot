"""Query ports for the review card: a contributed question as admins see it."""

from abc import ABC, abstractmethod
from dataclasses import dataclass
from datetime import datetime

from bot.core.domain.question import Choice, Choices, QuestionStatus


@dataclass(frozen=True)
class GetReviewCardRequest:
    actor_id: int
    question_id: int


@dataclass(frozen=True)
class QuestionSummary:
    """A question with its review."""

    question_id: int
    guild_id: int | None
    topic: str
    text: str
    choices: Choices
    answer: Choice
    hint: str
    status: QuestionStatus
    submitted_by: int
    submitted_at: datetime  # UTC
    reviewed_by: int | None
    reviewed_at: datetime | None  # UTC


@dataclass(frozen=True)
class ReviewCard:
    """A question as admins see it on its review card, in their server's admin channel."""

    question: QuestionSummary
    admin_channel_id: int | None
    """Where the card goes: the admin channel of the question's server, or None if it has none."""


class GetReviewCardUseCase(ABC):
    @abstractmethod
    async def execute(self, request: GetReviewCardRequest) -> ReviewCard:
        """Return the question's review card, for the member who contributed it or an admin of its server.

        Raises QuestionNotFound if there is no such question, it came with the
        bot (the seed script), or the member is neither.
        """
