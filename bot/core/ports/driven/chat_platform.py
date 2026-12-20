"""Port for what the core needs to know from Discord: its channels, and what members may do there.

Discord owns channels, servers, members and permissions, so the core asks for
them each time instead of keeping a copy (see docs/Architecture.md).
"""

from abc import ABC, abstractmethod
from dataclasses import dataclass


@dataclass(frozen=True)
class ChannelInfo:
    """A channel with a text chat that the bot can see: a text channel, or a voice channel's text chat."""

    channel_id: int
    guild_id: int
    name: str
    everyone_can_view: bool
    """Every member of the server can see it (the @everyone role has View Channel)."""


@dataclass(frozen=True)
class MemberAccess:
    """What a user may do in a server, and in one of its channels."""

    can_view_channel: bool
    """The user is in the server and can see the channel."""
    can_manage_server: bool
    """The user has the Manage Server permission (or Administrator) in the server."""


NO_ACCESS = MemberAccess(can_view_channel=False, can_manage_server=False)


class ChatPlatform(ABC):
    @abstractmethod
    async def get_chat_channel(self, channel_id: int) -> ChannelInfo | None:
        """Return the channel, or None unless it is a text or voice channel the bot can see.

        A voice channel counts by its text chat. Threads, forums and categories don't count.
        """

    @abstractmethod
    async def member_access(self, *, guild_id: int, channel_id: int | None, user_id: int) -> MemberAccess:
        """Return what the user may do in the server, and in the channel if one is given.

        A user who is not in the server, or a server the bot is not in, gets
        NO_ACCESS. Without a channel, or if the channel is gone,
        can_view_channel is False; the server's permissions still apply.
        """
