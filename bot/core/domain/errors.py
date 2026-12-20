"""Errors for requests the bot refuses because they break a business rule.

The Discord adapter turns each of these into a message for the member
(adapters/driving/discord/ui/messages.explain).
"""

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from bot.core.domain.question import QuestionStatus


class DomainError(Exception):
    """Base class for requests the bot refuses."""


class InvalidQuestion(DomainError):
    """The question's text is blank or too long."""


class InvalidChoices(DomainError):
    """The question does not have four different choices, each one short enough and not blank."""


class InvalidHint(DomainError):
    """The question's hint is blank or too long."""


class NotATriviaChannel(DomainError):
    """The channel is not one of the trivia channels, or the bot cannot see it."""


class CannotViewChannel(DomainError):
    """The member is not in the channel's server, or cannot see the channel."""


class NotAnAdmin(DomainError):
    """Only an admin may review a question: a member who can see its server's admin channel, or has Manage Server."""


class NoAdminChannel(DomainError):
    """The server has no admin channel, so nobody could review a contributed question."""


class QuestionNotFound(DomainError):
    """There is no question with this ID that the member may see."""


class QuestionNotPending(DomainError):
    """The question has already been approved or rejected, and a review is final."""

    def __init__(self, status: "QuestionStatus") -> None:
        super().__init__(status)
        self.status = status


class NoQuestions(DomainError):
    """The channel's topic has no approved question yet, so there is nothing to ask."""

    def __init__(self, topic: str) -> None:
        super().__init__(topic)
        self.topic = topic


class GameAlreadyRunning(DomainError):
    """The channel already has a game running: one game per channel at a time."""


class NoGameRunning(DomainError):
    """The channel has no game running, so there is nothing to stop."""


class CannotStopGame(DomainError):
    """Only the member who started the game, or an admin, may stop it."""


class QuestionClosed(DomainError):
    """The question is no longer open for answers: it was won, its time ran out, or the game ended."""


class AlreadyAnswered(DomainError):
    """The member has already answered this question: one try each."""


class NotAnswered(DomainError):
    """The member has not answered this question."""
