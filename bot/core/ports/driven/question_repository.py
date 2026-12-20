"""Write side: port for storing questions and their review, and for finding the next one in a channel's series.

The commands use it. Queries read through TriviaReader instead (see
docs/Architecture.md, Commands and Queries).
"""

from abc import ABC, abstractmethod

from bot.core.domain.question import NewQuestion, Question


class QuestionRepository(ABC):
    @abstractmethod
    async def add(self, question: NewQuestion) -> int:
        """Save a newly contributed question as pending, record when it was submitted, and return its ID."""

    @abstractmethod
    async def get(self, question_id: int) -> Question | None:
        """Return the question, or None if there is none with this ID."""

    @abstractmethod
    async def save_review(self, question: Question) -> bool:
        """Save the question's status and reviewer, and record that it was reviewed now.

        Return False, and change nothing, if the stored question is no longer
        pending: another admin reviewed it first.
        """

    @abstractmethod
    async def next_in_series(self, *, topic: str, channel_id: int) -> Question | None:
        """Return the approved question of the topic that comes after the last one the channel asked.

        Questions come in the order they were added (by ID). After the last
        one, or if the channel has asked none, the series starts from the
        first. Return None if the topic has no approved question.
        """
