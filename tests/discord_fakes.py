"""Fake discord.py objects, for testing the Discord UI's flows without a connection to Discord."""

import asyncio
import itertools
from types import SimpleNamespace

import discord

from bot.adapters.driving.discord.ui.contribute import SentDrafts
from bot.adapters.driving.discord.ui.game import GameRunners
from main import build_use_cases
from tests.fakes import ADMIN_CHANNEL_IDS, GUILD_ID, TOPIC_CHANNELS

CAN_POST = ("view_channel", "send_messages", "embed_links")
_message_ids = itertools.count(7000)


def fake_guild(guild_id: int = GUILD_ID, name: str = "Bookworms") -> SimpleNamespace:
    return SimpleNamespace(id=guild_id, name=name, default_role=object(), me=object())


class FakeSentMessage:
    """A message the bot posted, which records its edits."""

    def __init__(self, content, kwargs) -> None:
        self.id = next(_message_ids)
        self.content = content
        self.kwargs = kwargs
        self.edits: list[dict] = []

    @property
    def embed(self) -> discord.Embed:
        """The embed it shows now, after its edits."""
        for edit in reversed(self.edits):
            if "embed" in edit:
                return edit["embed"]
        return self.kwargs["embed"]

    @property
    def view(self):
        for edit in reversed(self.edits):
            if "view" in edit:
                return edit["view"]
        return self.kwargs.get("view")

    async def edit(self, **kwargs):
        self.edits.append(kwargs)


class _FakeChatChannel:
    """A channel with a text chat, which records what the bot sends there. Mixed into the discord.py channel classes."""

    def __init__(  # without super().__init__, which needs Discord's data
        self,
        channel_id: int,
        *,
        name: str = "books",
        guild: SimpleNamespace | None = None,
        everyone_can_view: bool = False,
        granted: tuple[str, ...] = CAN_POST,
    ) -> None:
        self.id = channel_id
        self.name = name
        self.guild = guild if guild is not None else fake_guild()
        self.everyone_can_view = everyone_can_view
        self.granted = granted
        self.sent: list[FakeSentMessage] = []
        self.fail_with: Exception | None = None

    def permissions_for(self, obj):
        if obj is self.guild.default_role:
            return discord.Permissions(view_channel=self.everyone_can_view)
        return discord.Permissions(**dict.fromkeys(self.granted, True))

    async def send(self, content=None, **kwargs):
        if self.fail_with is not None:
            raise self.fail_with
        message = FakeSentMessage(content, kwargs)
        self.sent.append(message)
        return message

    def embeds(self) -> list[discord.Embed]:
        return [message.embed for message in self.sent]


class FakeTextChannel(_FakeChatChannel, discord.TextChannel):
    """Passes isinstance(channel, discord.TextChannel)."""


class FakeVoiceChannel(_FakeChatChannel, discord.VoiceChannel):
    """Passes isinstance(channel, discord.VoiceChannel): the bot plays in its text chat."""


class FakeClient:
    """The parts of TriviaClient that the UI uses."""

    def __init__(self, channels=(), *, topic_channels=TOPIC_CHANNELS, admin_channel_ids=ADMIN_CHANNEL_IDS, question_seconds=30.0):
        self.channels = {channel.id: channel for channel in channels}
        self.topic_channels = topic_channels
        self.admin_channel_ids = admin_channel_ids
        self.question_seconds = question_seconds
        self.games = GameRunners()
        self.sent_drafts = SentDrafts()
        self.use_cases = None

    def get_channel(self, channel_id):
        return self.channels.get(channel_id)


def connect(platform, store, *channels, question_seconds=30.0) -> FakeClient:
    """A client with the real use cases, as main.py wires them (review cards included), over the fake driven ports."""
    client = FakeClient(channels, question_seconds=question_seconds)
    client.use_cases = build_use_cases(
        platform=platform,
        questions=store.questions,
        games=store.games,
        rounds=store.rounds,
        reader=store.reader,
        topic_channels=TOPIC_CHANNELS,
        admin_channel_ids=ADMIN_CHANNEL_IDS,
        client=client,
    )
    return client


class FakeResponse:
    def __init__(self) -> None:
        self.deferred: dict | None = None
        self.sent: list[tuple[str | None, dict]] = []
        self.modal: discord.ui.Modal | None = None
        self.edited: dict | None = None

    def is_done(self) -> bool:
        return any([self.deferred is not None, self.sent, self.modal is not None, self.edited is not None])

    async def edit_message(self, **kwargs):
        self.edited = kwargs

    async def defer(self, **kwargs):
        self.deferred = kwargs

    async def send_message(self, content=None, **kwargs):
        self.sent.append((content, kwargs))

    async def send_modal(self, modal):
        self.modal = modal


class FakeFollowup:
    def __init__(self) -> None:
        self.sent: list[tuple[str | None, dict]] = []

    async def send(self, content=None, **kwargs):
        self.sent.append((content, kwargs))


class FakeMessage:
    """A message of the bot's, as an interaction with one of its buttons carries it."""

    def __init__(self, message_id: int = 5000, *, embeds=()) -> None:
        self.id = message_id
        self.embeds = list(embeds)


class FakeInteraction:
    """A member's command, click or form, in a channel (not a thread) of a server."""

    def __init__(self, client: FakeClient, user_id: int, *, channel_id: int | None = None, message=None) -> None:
        self.client = client
        self.user = SimpleNamespace(id=user_id)
        self.message = message
        self.channel_id = channel_id
        self.channel = None
        self.guild = SimpleNamespace(id=GUILD_ID)
        self.response = FakeResponse()
        self.followup = FakeFollowup()
        self.edits: list[dict] = []

    async def edit_original_response(self, **kwargs):
        self.edits.append(kwargs)

    def replies(self) -> list[str | None]:
        """What the member was told: the replies and follow-ups, in order."""
        return [content for content, _ in self.response.sent + self.followup.sent]


async def eventually(condition, timeout: float = 5.0) -> None:
    """Wait until condition() is true, letting the game runner work meanwhile."""
    async with asyncio.timeout(timeout):
        while not condition():
            await asyncio.sleep(0.005)
