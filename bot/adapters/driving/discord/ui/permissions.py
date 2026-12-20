"""The permissions the bot needs to post in a channel: the questions in trivia channels, the review cards in admin channels.

Replies to members' commands and clicks need none of them, nor does editing the
bot's own messages. Read Message History is not needed: the bot never reads
the channel's messages.
"""

import discord

type ChatChannel = discord.TextChannel | discord.VoiceChannel
"""A channel with a text chat: a text channel (announcement channels included) or a voice channel.

The core's ChatPlatform accepts the same channels (adapters/driven/discord/chat_platform.py).
"""
CHAT_CHANNELS = (discord.TextChannel, discord.VoiceChannel)
"""The same, for isinstance()."""

POST_PERMISSIONS = {
    "view_channel": "View Channels",
    "send_messages": "Send Messages",
    "embed_links": "Embed Links",
}
VOICE_CHAT_PERMISSIONS = {
    # Discord denies everything else in a voice channel, its text chat
    # included, to whoever can't connect to it. discord.py doesn't apply that
    # to Send Messages, so it is checked here.
    "connect": "Connect",
}


def needed_permissions(channel: ChatChannel) -> dict[str, str]:
    """The permissions the bot needs to post its cards in the channel, by discord.Permissions flag."""
    if isinstance(channel, discord.VoiceChannel):
        return POST_PERMISSIONS | VOICE_CHAT_PERMISSIONS
    return POST_PERMISSIONS


def missing_permissions(channel: ChatChannel) -> list[str]:
    """The permissions the bot lacks in the channel to post its cards there."""
    granted = channel.permissions_for(channel.guild.me)
    return [name for flag, name in needed_permissions(channel).items() if not getattr(granted, flag)]


def lacks_access(channel: ChatChannel, missing: list[str]) -> str:
    """What to do when the bot lacks permissions in a channel.

    A private channel the bot isn't allowed into reaches it with the name
    ___hidden___, so the message gives the channel's ID too.
    """
    return (
        f"the bot lacks {', '.join(missing)} in channel {channel.id} ({channel.name!r}) in "
        f"{channel.guild.name!r}. Add the bot's role to that channel, with these permissions "
        "(Edit Channel > Permissions)"
    )
