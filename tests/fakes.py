"""Fake driven ports, for testing use cases without Discord or a database."""

from collections.abc import Callable
from dataclasses import replace
from datetime import UTC, datetime

from bot.core.domain.game import Game, GameStatus, NewGame, Round
from bot.core.domain.question import Choice, NewQuestion, Question, QuestionStatus
from bot.core.ports.driven.chat_platform import NO_ACCESS, ChannelInfo, ChatPlatform, MemberAccess
from bot.core.ports.driven.game_repository import GameRepository
from bot.core.ports.driven.question_repository import QuestionRepository
from bot.core.ports.driven.round_repository import RoundRepository
from bot.core.ports.driven.trivia_reader import TriviaReader
from bot.core.ports.driving.queries.curation import QuestionSummary
from bot.core.ports.driving.queries.game import AnswerResult, GameSummary, PlayerScore, RoundCard

GUILD_ID = 1
OTHER_GUILD_ID = 2
LITERATURE = "Literature"
SCIENCE = "Science"
LIT_CHANNEL_ID = 10  # a Literature channel everyone can see
OTHER_LIT_CHANNEL_ID = 11  # another Literature channel in the same server
SCIENCE_CHANNEL_ID = 12  # a Science channel
HIDDEN_CHANNEL_ID = 13  # a Literature channel MEMBER and OTHER_MEMBER cannot see
GONE_CHANNEL_ID = 14  # a Literature channel in the settings that the bot cannot see (deleted)
PLAIN_CHANNEL_ID = 20  # a text channel that is not a trivia channel
ELSEWHERE_CHANNEL_ID = 30  # a Literature channel in OTHER_GUILD
TOPIC_CHANNELS = {
    LIT_CHANNEL_ID: LITERATURE,
    OTHER_LIT_CHANNEL_ID: LITERATURE,
    SCIENCE_CHANNEL_ID: SCIENCE,
    HIDDEN_CHANNEL_ID: LITERATURE,
    GONE_CHANNEL_ID: LITERATURE,
    ELSEWHERE_CHANNEL_ID: LITERATURE,
}
ADMIN_CHANNEL_ID = 40  # GUILD's admin channel: only ADMIN (and the bot) can see it
ELSEWHERE_ADMIN_CHANNEL_ID = 41  # OTHER_GUILD's admin channel: only OTHER_ADMIN can see it
ADMIN_CHANNEL_IDS = frozenset({ADMIN_CHANNEL_ID, ELSEWHERE_ADMIN_CHANNEL_ID})

MEMBER_ID = 100
OTHER_MEMBER_ID = 101
THIRD_MEMBER_ID = 102
MANAGER_ID = 900  # has Manage Server in GUILD
ADMIN_ID = 500  # can see GUILD's admin channel, without Manage Server
OTHER_ADMIN_ID = 501  # can see OTHER_GUILD's admin channel only
STRANGER_ID = 999  # in no server the bot is in
BOT_ID = 4242  # the bot, which the seed script records as author

SUBMITTED_AT = datetime(2026, 12, 20, 9, 0, tzinfo=UTC)
REVIEWED_AT = datetime(2026, 12, 20, 10, 0, tzinfo=UTC)


class FakeChatPlatform(ChatPlatform):
    """Discord as a few collections: the channels the bot sees, who is in each server, and who sees what."""

    def __init__(self) -> None:
        self.channels: dict[int, ChannelInfo] = {
            LIT_CHANNEL_ID: ChannelInfo(LIT_CHANNEL_ID, GUILD_ID, "books", everyone_can_view=True),
            OTHER_LIT_CHANNEL_ID: ChannelInfo(OTHER_LIT_CHANNEL_ID, GUILD_ID, "poetry", everyone_can_view=True),
            SCIENCE_CHANNEL_ID: ChannelInfo(SCIENCE_CHANNEL_ID, GUILD_ID, "science", everyone_can_view=True),
            HIDDEN_CHANNEL_ID: ChannelInfo(HIDDEN_CHANNEL_ID, GUILD_ID, "staff-books", everyone_can_view=False),
            PLAIN_CHANNEL_ID: ChannelInfo(PLAIN_CHANNEL_ID, GUILD_ID, "general", everyone_can_view=True),
            ELSEWHERE_CHANNEL_ID: ChannelInfo(ELSEWHERE_CHANNEL_ID, OTHER_GUILD_ID, "novels", everyone_can_view=True),
            ADMIN_CHANNEL_ID: ChannelInfo(ADMIN_CHANNEL_ID, GUILD_ID, "admins", everyone_can_view=False),
            ELSEWHERE_ADMIN_CHANNEL_ID: ChannelInfo(
                ELSEWHERE_ADMIN_CHANNEL_ID, OTHER_GUILD_ID, "mods", everyone_can_view=False
            ),
        }
        self.members: dict[int, set[int]] = {  # server ID -> its members
            GUILD_ID: {MEMBER_ID, OTHER_MEMBER_ID, THIRD_MEMBER_ID, MANAGER_ID, ADMIN_ID},
            OTHER_GUILD_ID: {MEMBER_ID, OTHER_ADMIN_ID},
        }
        self.hidden_from: dict[int, set[int]] = {  # channel ID -> members who cannot see it
            HIDDEN_CHANNEL_ID: {MEMBER_ID, OTHER_MEMBER_ID},
        }
        self.only_for: dict[int, set[int]] = {  # channel ID -> the only members who can see it
            ADMIN_CHANNEL_ID: {ADMIN_ID},
            ELSEWHERE_ADMIN_CHANNEL_ID: {OTHER_ADMIN_ID},
        }
        self.server_managers: set[tuple[int, int]] = {(GUILD_ID, MANAGER_ID)}

    async def get_chat_channel(self, channel_id):
        return self.channels.get(channel_id)

    async def member_access(self, *, guild_id, channel_id, user_id):
        if user_id not in self.members.get(guild_id, set()):
            return NO_ACCESS
        channel = self.channels.get(channel_id) if channel_id is not None else None
        return MemberAccess(
            can_view_channel=(
                channel is not None
                and channel.guild_id == guild_id
                and user_id not in self.hidden_from.get(channel.channel_id, set())
                and user_id in self.only_for.get(channel.channel_id, {user_id})
            ),
            can_manage_server=(guild_id, user_id) in self.server_managers,
        )


class FakeStore:
    """The database as dictionaries. Its four ports: .questions, .games and .rounds (write side), .reader (read side)."""

    def __init__(self) -> None:
        self.question_rows: dict[int, Question] = {}
        self.game_rows: dict[int, Game] = {}
        self.round_rows: dict[int, Round] = {}
        self.answer_rows: dict[tuple[int, int], tuple[Choice, bool]] = {}  # (round ID, user ID) -> answer
        self._last_id = 0
        # Let a test act just before a step, as another request would.
        self.before_save_review: Callable[[Question], None] = lambda question: None
        self.before_award: Callable[[int, int], None] = lambda round_id, user_id: None
        self.questions = FakeQuestionRepository(self)
        self.games = FakeGameRepository(self)
        self.rounds = FakeRoundRepository(self)
        self.reader = FakeTriviaReader(self)

    def next_id(self) -> int:
        self._last_id += 1
        return self._last_id

    def channel_rounds(self, channel_id: int) -> list[Round]:
        return [
            round_ for round_id, round_ in sorted(self.round_rows.items())
            if self.game_rows[round_.game_id].channel_id == channel_id
        ]


class FakeQuestionRepository(QuestionRepository):
    def __init__(self, store: FakeStore) -> None:
        self.store = store

    async def add(self, question: NewQuestion) -> int:
        question_id = self.store.next_id()
        self.store.question_rows[question_id] = Question(
            question_id=question_id,
            guild_id=question.guild_id,
            topic=question.topic,
            text=question.text,
            choices=question.choices,
            answer=question.answer,
            hint=question.hint,
            submitted_by=question.submitted_by,
            status=QuestionStatus.PENDING,
            reviewed_by=None,
        )
        return question_id

    async def get(self, question_id):
        return self.store.question_rows.get(question_id)

    async def save_review(self, question):
        self.store.before_save_review(question)
        if self.store.question_rows[question.question_id].status is not QuestionStatus.PENDING:
            return False
        self.store.question_rows[question.question_id] = question
        return True

    async def next_in_series(self, *, topic, channel_id):
        approved = [
            question for question_id, question in sorted(self.store.question_rows.items())
            if question.topic == topic and question.status is QuestionStatus.APPROVED
        ]
        asked = self.store.channel_rounds(channel_id)
        last = asked[-1].question_id if asked else 0
        after = [question for question in approved if question.question_id > last]
        return (after or approved or [None])[0]


class FakeGameRepository(GameRepository):
    def __init__(self, store: FakeStore) -> None:
        self.store = store

    async def start(self, game: NewGame) -> int | None:
        if await self.running_in(game.channel_id) is not None:
            return None
        game_id = self.store.next_id()
        self.store.game_rows[game_id] = Game(
            game_id=game_id,
            guild_id=game.guild_id,
            channel_id=game.channel_id,
            topic=game.topic,
            started_by=game.started_by,
            status=GameStatus.RUNNING,
            end_reason=None,
            ended_by=None,
        )
        return game_id

    async def get(self, game_id):
        return self.store.game_rows.get(game_id)

    async def running_in(self, channel_id):
        for game in self.store.game_rows.values():
            if game.channel_id == channel_id and game.running:
                return game
        return None

    async def save_end(self, game):
        if not self.store.game_rows[game.game_id].running:
            return False
        self.store.game_rows[game.game_id] = game
        return True


class FakeRoundRepository(RoundRepository):
    def __init__(self, store: FakeStore) -> None:
        self.store = store

    async def add(self, *, game_id, question_id):
        if not self.store.game_rows[game_id].running:
            return None
        number = 1 + sum(1 for round_ in self.store.round_rows.values() if round_.game_id == game_id)
        round_id = self.store.next_id()
        self.store.round_rows[round_id] = Round(
            round_id=round_id, game_id=game_id, question_id=question_id, number=number, closed=False, winner_id=None
        )
        return round_id

    async def get(self, round_id):
        return self.store.round_rows.get(round_id)

    async def record_answer(self, *, round_id, user_id, choice, correct):
        if self.store.round_rows[round_id].closed or (round_id, user_id) in self.store.answer_rows:
            return False
        self.store.answer_rows[(round_id, user_id)] = (choice, correct)
        return True

    async def award(self, *, round_id, user_id):
        self.store.before_award(round_id, user_id)
        round_ = self.store.round_rows[round_id]
        if round_.closed:
            return False
        self.store.round_rows[round_id] = replace(round_, closed=True, winner_id=user_id)
        return True

    async def close(self, round_id):
        self.store.round_rows[round_id] = replace(self.store.round_rows[round_id], closed=True)

    async def close_open(self, game_id):
        for round_id, round_ in list(self.store.round_rows.items()):
            if round_.game_id == game_id and not round_.closed:
                self.store.round_rows[round_id] = replace(round_, closed=True)

    async def unanswered_in_a_row(self, game_id):
        count = 0
        rounds = [round_ for round_ in self.store.round_rows.values() if round_.game_id == game_id]
        for round_ in sorted(rounds, key=lambda round_: round_.number, reverse=True):
            if any(key[0] == round_.round_id for key in self.store.answer_rows):
                break
            count += 1
        return count


class FakeTriviaReader(TriviaReader):
    def __init__(self, store: FakeStore) -> None:
        self.store = store

    async def get_round(self, round_id):
        round_ = self.store.round_rows.get(round_id)
        if round_ is None:
            return None
        game = self.store.game_rows[round_.game_id]
        question = self.store.question_rows[round_.question_id]
        return RoundCard(
            round_id=round_id,
            game_id=game.game_id,
            channel_id=game.channel_id,
            topic=game.topic,
            number=round_.number,
            text=question.text,
            choices=question.choices,
            answer=question.answer,
            hint=question.hint,
            submitted_by=question.submitted_by,
            closed=round_.closed,
            winner_id=round_.winner_id,
            answers=sum(1 for key in self.store.answer_rows if key[0] == round_id),
        )

    async def get_answer(self, *, round_id, user_id):
        answer = self.store.answer_rows.get((round_id, user_id))
        if answer is None:
            return None
        choice, correct = answer
        return AnswerResult(
            round_id=round_id,
            user_id=user_id,
            choice=choice,
            correct=correct,
            winner_id=self.store.round_rows[round_id].winner_id,
        )

    async def get_game(self, game_id):
        game = self.store.game_rows.get(game_id)
        return self._summary(game) if game is not None else None

    async def list_running_games(self):
        return [self._summary(game) for _, game in sorted(self.store.game_rows.items()) if game.running]

    async def leaderboard(self, game_id, limit):
        points: dict[int, list[int]] = {}  # user ID -> the numbers of the rounds they won
        for round_ in self.store.round_rows.values():
            if round_.game_id == game_id and round_.winner_id is not None:
                points.setdefault(round_.winner_id, []).append(round_.number)
        ranked = sorted(points.items(), key=lambda item: (-len(item[1]), max(item[1]), item[0]))
        return [PlayerScore(user_id=user_id, points=len(numbers)) for user_id, numbers in ranked[:limit]]

    async def get_question(self, question_id):
        question = self.store.question_rows.get(question_id)
        return self._question(question) if question is not None else None

    async def list_questions(self, topic):
        return [
            self._question(question) for _, question in sorted(self.store.question_rows.items())
            if question.topic == topic
        ]

    def _summary(self, game: Game) -> GameSummary:
        return GameSummary(
            game_id=game.game_id,
            guild_id=game.guild_id,
            channel_id=game.channel_id,
            topic=game.topic,
            status=game.status,
            end_reason=game.end_reason,
            started_by=game.started_by,
            ended_by=game.ended_by,
            questions_asked=sum(1 for round_ in self.store.round_rows.values() if round_.game_id == game.game_id),
        )

    def _question(self, question: Question) -> QuestionSummary:
        return QuestionSummary(
            question_id=question.question_id,
            guild_id=question.guild_id,
            topic=question.topic,
            text=question.text,
            choices=question.choices,
            answer=question.answer,
            hint=question.hint,
            status=question.status,
            submitted_by=question.submitted_by,
            submitted_at=SUBMITTED_AT,
            reviewed_by=question.reviewed_by,
            reviewed_at=REVIEWED_AT if question.reviewed_by is not None else None,
        )


def add_question(
    store: FakeStore,
    *,
    topic: str = LITERATURE,
    status: QuestionStatus = QuestionStatus.APPROVED,
    text: str | None = None,
    choices: tuple[str, str, str, str] = ("Austen", "Brontë", "Eliot", "Shelley"),
    answer: Choice = Choice.A,
    hint: str = "She also wrote Emma.",
    submitted_by: int = OTHER_MEMBER_ID,
    guild_id: int | None = GUILD_ID,
) -> int:
    """Put a question in the store, approved by MANAGER unless a status says otherwise, and return its ID."""
    question_id = store.next_id()
    store.question_rows[question_id] = Question(
        question_id=question_id,
        guild_id=guild_id,
        topic=topic,
        text=text if text is not None else f"Question {question_id}?",
        choices=choices,
        answer=answer,
        hint=hint,
        submitted_by=submitted_by,
        status=status,
        reviewed_by=None if status is QuestionStatus.PENDING else MANAGER_ID,
    )
    return question_id
