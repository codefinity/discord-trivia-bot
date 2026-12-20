"""Checks shared by the use cases: which channels play which topic, and who may play, stop or review.

Every check asks Discord through ChatPlatform when it runs, because Discord
owns servers, channels and permissions. The checks live here, in the core,
and not in the driving adapter: a button alone proves nothing.
"""

from collections.abc import Mapping

from bot.core.domain.errors import CannotViewChannel, NotAnAdmin, NotATriviaChannel
from bot.core.ports.driven.chat_platform import ChannelInfo, ChatPlatform


async def require_trivia_channel(
    platform: ChatPlatform, topic_channels: Mapping[int, str], channel_id: int
) -> tuple[ChannelInfo, str]:
    """Return the channel and its topic if it is a trivia channel the bot can see, or raise NotATriviaChannel."""
    topic = topic_channels.get(channel_id)
    if topic is None:
        raise NotATriviaChannel
    channel = await platform.get_chat_channel(channel_id)
    if channel is None:
        raise NotATriviaChannel
    return channel, topic


async def require_viewer(platform: ChatPlatform, channel: ChannelInfo, user_id: int) -> None:
    """Raise CannotViewChannel unless the user is in the channel's server and can see it."""
    access = await platform.member_access(
        guild_id=channel.guild_id, channel_id=channel.channel_id, user_id=user_id
    )
    if not access.can_view_channel:
        raise CannotViewChannel


async def admin_channel(
    platform: ChatPlatform, admin_channel_ids: frozenset[int], guild_id: int
) -> ChannelInfo | None:
    """Return the server's admin channel, or None if it has none.

    That is the first, by ID, of the channels in ADMIN_CHANNEL_IDS that is in
    the server, that the bot can see, and that @everyone cannot see. An admin
    channel every member can see is ignored: otherwise a mistake in its
    permissions would let every member approve questions.
    """
    for channel_id in sorted(admin_channel_ids):
        channel = await platform.get_chat_channel(channel_id)
        if channel is not None and channel.guild_id == guild_id and not channel.everyone_can_view:
            return channel
    return None


async def is_admin(
    platform: ChatPlatform, admin_channel_ids: frozenset[int], *, guild_id: int, user_id: int
) -> bool:
    """Whether the user is an admin of the server: may review its questions, and stop any of its games.

    Admins are the members who can see the server's admin channel, where the
    review cards are, and the members with the Manage Server permission.
    """
    access = await platform.member_access(guild_id=guild_id, channel_id=None, user_id=user_id)
    if access.can_manage_server:
        return True
    admins = await admin_channel(platform, admin_channel_ids, guild_id)
    if admins is None:
        return False
    access = await platform.member_access(guild_id=guild_id, channel_id=admins.channel_id, user_id=user_id)
    return access.can_view_channel


async def require_admin(
    platform: ChatPlatform, admin_channel_ids: frozenset[int], *, guild_id: int, user_id: int
) -> None:
    """Raise NotAnAdmin unless the user is an admin of the server (see is_admin)."""
    if not await is_admin(platform, admin_channel_ids, guild_id=guild_id, user_id=user_id):
        raise NotAnAdmin
