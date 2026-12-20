"""Command ports for /trivia contribute and the review card: contributing questions, and approving or rejecting them."""

from abc import ABC, abstractmethod
from dataclasses import dataclass

from bot.core.domain.question import Choice, Verdict


@dataclass(frozen=True)
class SubmitQuestionRequest:
    actor_id: int
    """The member contributing the question, who used /trivia contribute."""
    channel_id: int
    """The trivia channel they contributed it in. The question belongs to its topic."""
    text: str
    choices: tuple[str, ...]
    answer: Choice
    hint: str


@dataclass(frozen=True)
class ReviewQuestionRequest:
    actor_id: int
    """The admin reviewing the question, who clicked the review card."""
    question_id: int
    verdict: Verdict


class SubmitQuestionUseCase(ABC):
    @abstractmethod
    async def execute(self, request: SubmitQuestionRequest) -> int:
        """Save the question for the channel's topic as pending, and return its ID.

        Raises NotATriviaChannel, CannotViewChannel unless the member can see
        the channel, NoAdminChannel if its server has no admin channel to
        review it, and InvalidQuestion, InvalidChoices or InvalidHint.
        """


class ReviewQuestionUseCase(ABC):
    @abstractmethod
    async def execute(self, request: ReviewQuestionRequest) -> None:
        """Approve the question, so its topic's channels start to ask it, or reject it.

        Raises QuestionNotFound, NotAnAdmin unless the member is an admin of the
        question's server (can see its admin channel, or has Manage Server),
        and QuestionNotPending if it has already been reviewed.
        """
