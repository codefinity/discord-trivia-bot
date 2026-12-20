"""The ChatPlatform adapter: which Discord channels count as trivia or admin channels, and who can see them (no Discord)."""

import asyncio
from types import SimpleNamespace

import discord
import pytest

from bot.adapters.driven.discord.chat_platform import DiscordChatPlatform
from bot.core.ports.driven.chat_platform import ChannelInfo
from tests.discord_fakes import FakeTextChannel, FakeVoiceChannel, fake_guild

GUILD = fake_guild()


def platform_with(*channels) -> DiscordChatPlatform:
    by_id = {channel.id: channel for channel in channels}
    member = SimpleNamespace(guild_permissions=discord.Permissions(manage_guild=False))
    guild = SimpleNamespace(id=GUILD.id, get_member=lambda user_id: member, get_channel=by_id.get)
    client = SimpleNamespace(get_channel=by_id.get, get_guild=lambda guild_id: guild if guild_id == GUILD.id else None)
    return DiscordChatPlatform(client)


class FakeForum(discord.ForumChannel):
    def __init__(self, channel_id: int) -> None:  # without super().__init__, which needs Discord's data
        self.id = channel_id


@pytest.mark.parametrize("channel_class", [FakeTextChannel, FakeVoiceChannel])
def test_text_channels_and_voice_channels_have_a_chat(channel_class):
    channel = channel_class(10, name="Psychology: 1", guild=GUILD, everyone_can_view=True)

    found = asyncio.run(platform_with(channel).get_chat_channel(10))

    assert found == ChannelInfo(channel_id=10, guild_id=GUILD.id, name="Psychology: 1", everyone_can_view=True)


def test_other_channels_and_unknown_ids_do_not():
    platform = platform_with(FakeForum(10))

    assert asyncio.run(platform.get_chat_channel(10)) is None
    assert asyncio.run(platform.get_chat_channel(99)) is None


@pytest.mark.parametrize(("granted", "can_view"), [(("view_channel",), True), ((), False)])
def test_a_member_can_view_a_voice_channels_chat_if_they_can_see_the_channel(granted, can_view):
    room = FakeVoiceChannel(10, guild=GUILD, granted=granted)

    access = asyncio.run(platform_with(room).member_access(guild_id=GUILD.id, channel_id=10, user_id=100))

    assert (access.can_view_channel, access.can_manage_server) == (can_view, False)
