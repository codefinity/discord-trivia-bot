import pytest

from main import build_use_cases
from tests.fakes import ADMIN_CHANNEL_IDS, TOPIC_CHANNELS, FakeChatPlatform, FakeStore


@pytest.fixture
def platform() -> FakeChatPlatform:
    return FakeChatPlatform()


@pytest.fixture
def store() -> FakeStore:
    return FakeStore()


@pytest.fixture
def bot(platform, store):
    """The use cases, wired as main.py wires them, over the fake driven ports (without the review cards)."""
    return build_use_cases(
        platform=platform,
        questions=store.questions,
        games=store.games,
        rounds=store.rounds,
        reader=store.reader,
        topic_channels=TOPIC_CHANNELS,
        admin_channel_ids=ADMIN_CHANNEL_IDS,
    )
