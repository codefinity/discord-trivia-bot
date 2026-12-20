"""Starts the trivia bot.

This is the composition root: the only place that reads the configuration and
decides which adapters the core uses.
"""

import argparse
import asyncio
import logging
import os
import re
from collections import ChainMap
from collections.abc import Mapping
from contextlib import AsyncExitStack
from dataclasses import dataclass
from pathlib import Path

import discord
from dotenv import dotenv_values

from bot.adapters.driven.discord.chat_platform import DiscordChatPlatform
from bot.adapters.driven.sqlalchemy.database import Database
from bot.adapters.driven.sqlalchemy.game_repository import SqlAlchemyGameRepository
from bot.adapters.driven.sqlalchemy.question_repository import SqlAlchemyQuestionRepository
from bot.adapters.driven.sqlalchemy.round_repository import SqlAlchemyRoundRepository
from bot.adapters.driven.sqlite.trivia_reader import SqliteTriviaReader
from bot.adapters.driving.discord.client import TriviaClient
from bot.adapters.driving.discord.ui.review import PostReviewCards
from bot.adapters.driving.discord.use_cases import DiscordUseCases
from bot.core.domain.question import clean_topic
from bot.core.ports.driven.chat_platform import ChatPlatform
from bot.core.ports.driven.game_repository import GameRepository
from bot.core.ports.driven.question_repository import QuestionRepository
from bot.core.ports.driven.round_repository import RoundRepository
from bot.core.ports.driven.trivia_reader import TriviaReader
from bot.core.ports.driving.commands.curation import SubmitQuestionUseCase
from bot.core.use_cases.commands.answer_question import AnswerQuestion
from bot.core.use_cases.commands.ask_next_question import AskNextQuestion
from bot.core.use_cases.commands.close_round import CloseRound
from bot.core.use_cases.commands.end_interrupted_game import EndInterruptedGame
from bot.core.use_cases.commands.review_question import ReviewQuestion
from bot.core.use_cases.commands.start_game import StartGame
from bot.core.use_cases.commands.stop_game import StopGame
from bot.core.use_cases.commands.submit_question import SubmitQuestion
from bot.core.use_cases.queries.get_answer import GetAnswer
from bot.core.use_cases.queries.get_game import GetGame
from bot.core.use_cases.queries.get_leaderboard import GetLeaderboard
from bot.core.use_cases.queries.get_review_card import GetReviewCard
from bot.core.use_cases.queries.get_round import GetRound
from bot.core.use_cases.queries.list_running_games import ListRunningGames

log = logging.getLogger(__name__)

DEFAULT_QUESTION_SECONDS = 30
MIN_QUESTION_SECONDS = 10
MAX_QUESTION_SECONDS = 600
PROJECT_DIR = Path(__file__).resolve().parent
PROFILE_NAME = re.compile(r"[a-z0-9][a-z0-9_-]*")
TOPIC_CHANNELS_FORMAT = (
    "Write each topic, a colon, and the IDs of its channels separated by commas; separate the topics "
    "with semicolons. For example: TOPIC_CHANNELS=Literature: 111111111111111111, 222222222222222222; "
    "Science: 333333333333333333"
)


@dataclass(frozen=True)
class Settings:
    token: str
    topic_channels: Mapping[int, str]  # channel ID -> its topic
    admin_channel_ids: frozenset[int]
    question_seconds: int
    database_path: Path


def parse_channel_ids(raw: str) -> frozenset[int]:
    """Parse channel IDs separated by commas, or raise ValueError.

    Spaces and empty entries (such as a trailing comma) are ignored.
    """
    entries = [entry.strip() for entry in raw.split(",") if entry.strip()]
    if not entries or not all(entry.isdecimal() for entry in entries):
        raise ValueError(f"not a list of channel IDs: {raw.strip()!r}")
    return frozenset(int(entry) for entry in entries)


def parse_topic_channels(raw: str) -> dict[int, str]:
    """Parse 'Topic: ID, ID; Topic: ID' into each channel's topic, or raise ValueError.

    A topic may be listed more than once; its channels add up. Two spellings
    of one topic that differ only in case are refused, because the questions
    are stored under the topic's name as written.
    """
    channels: dict[int, str] = {}
    spellings: dict[str, str] = {}  # casefolded topic -> its spelling
    entries = [entry.strip() for entry in raw.replace("\n", ";").split(";") if entry.strip()]
    if not entries:
        raise ValueError("it lists no topic")
    for entry in entries:
        name, colon, ids = entry.partition(":")
        if not colon:
            raise ValueError(f"{entry!r} has no colon between its topic and its channels")
        topic = clean_topic(name)
        spelling = spellings.setdefault(topic.casefold(), topic)
        if spelling != topic:
            raise ValueError(f"{spelling!r} and {topic!r} differ only in case; spell them the same")
        for channel_id in parse_channel_ids(ids):
            if channels.get(channel_id, topic) != topic:
                raise ValueError(f"channel {channel_id} is in two topics, {channels[channel_id]!r} and {topic!r}")
            channels[channel_id] = topic
    return channels


def parse_question_seconds(raw: str) -> int:
    """Parse how long each question stays open, or return the default if it is blank. Raise ValueError otherwise."""
    entry = raw.strip()
    if not entry:
        return DEFAULT_QUESTION_SECONDS
    if not entry.isdecimal() or not MIN_QUESTION_SECONDS <= int(entry) <= MAX_QUESTION_SECONDS:
        raise ValueError(f"not a number of seconds from {MIN_QUESTION_SECONDS} to {MAX_QUESTION_SECONDS}: {raw!r}")
    return int(entry)


def env_file(profile: str | None, directory: Path = PROJECT_DIR) -> Path:
    """The file a profile's settings are in: .env, or .env.<profile> for a named profile such as dev."""
    return directory / (".env" if profile is None else f".env.{profile}")


def default_database_path(profile: str | None) -> Path:
    """bot.db, or bot-<profile>.db for a named profile, so that each profile has its own database."""
    return Path("bot.db" if profile is None else f"bot-{profile}.db")


def read_env(
    profile: str | None, *, environ: Mapping[str, str] = os.environ, directory: Path = PROJECT_DIR
) -> Mapping[str, str]:
    """A profile's settings: the values in its file, where environment variables win.

    A named profile reads only its own file, never .env, so it can't pick up the
    real bot's settings. Its file must exist; .env may be missing, because the
    settings can all come from environment variables.
    """
    path = env_file(profile, directory)
    if profile is not None:
        if not PROFILE_NAME.fullmatch(profile):
            raise SystemExit(
                f"{profile!r} is not a profile name. Use lowercase letters, digits, - and _, such as dev."
            )
        if not path.is_file():
            raise SystemExit(
                f"There is no {path.name} file for the {profile} profile. Copy .env.example to "
                f"{path.name} and fill it in (see docs/Develop.md)."
            )
    values = dotenv_values(path) if path.is_file() else {}
    return ChainMap(dict(environ), {key: value for key, value in values.items() if value is not None})


def check_separate(profile: str, *, database_path: Path, directory: Path = PROJECT_DIR) -> None:
    """Refuse a named profile that uses the database that .env uses.

    A profile may use the same bot (token) and channels as .env, but a shared
    database would mix test questions, games and scores with the real ones.
    """
    default_file = env_file(None, directory)
    if not default_file.is_file():
        return
    defaults = dotenv_values(default_file)
    name = env_file(profile, directory).name
    default_database = Path((defaults.get("DATABASE_PATH") or "").strip() or default_database_path(None))
    if database_path.resolve() == default_database.resolve():
        raise SystemExit(
            f"{name} uses the same database as .env ({default_database}). Remove DATABASE_PATH "
            f"from {name}, so that the {profile} profile uses {default_database_path(profile)}."
        )


def load_settings(
    profile: str | None = None, *, environ: Mapping[str, str] = os.environ, directory: Path = PROJECT_DIR
) -> Settings:
    """Read the settings of a profile: .env by default, or .env.<profile>, such as .env.dev."""
    values = read_env(profile, environ=environ, directory=directory)
    name = env_file(profile, directory).name

    token = values.get("DISCORD_TOKEN", "").strip()
    if not token:
        raise SystemExit(f"DISCORD_TOKEN is not set. Add the bot's token to the {name} file.")

    try:
        topic_channels = parse_topic_channels(values.get("TOPIC_CHANNELS", ""))
    except ValueError as error:
        raise SystemExit(f"TOPIC_CHANNELS is not right: {error}. {TOPIC_CHANNELS_FORMAT}") from None

    admin_ids = values.get("ADMIN_CHANNEL_IDS", "")
    try:
        admin_channel_ids = parse_channel_ids(admin_ids) if admin_ids.strip() else frozenset()
    except ValueError:
        raise SystemExit(
            "ADMIN_CHANNEL_IDS must list the numeric IDs of the admin text channels, one per server, "
            "separated by commas, or be empty."
        ) from None
    if both := admin_channel_ids & topic_channels.keys():
        raise SystemExit(
            f"Channel {min(both)} is in both TOPIC_CHANNELS and ADMIN_CHANNEL_IDS. The admin channel "
            "must be another channel, one that only admins can see."
        )

    try:
        question_seconds = parse_question_seconds(values.get("QUESTION_SECONDS", ""))
    except ValueError:
        raise SystemExit(
            f"QUESTION_SECONDS must be a whole number of seconds from {MIN_QUESTION_SECONDS} to "
            f"{MAX_QUESTION_SECONDS}, or empty for {DEFAULT_QUESTION_SECONDS}."
        ) from None

    database_path = Path(values.get("DATABASE_PATH", "").strip() or default_database_path(profile))
    if profile is not None:
        check_separate(profile, database_path=database_path, directory=directory)

    return Settings(
        token=token,
        topic_channels=topic_channels,
        admin_channel_ids=admin_channel_ids,
        question_seconds=question_seconds,
        database_path=database_path,
    )


def build_use_cases(
    *,
    platform: ChatPlatform,
    questions: QuestionRepository,
    games: GameRepository,
    rounds: RoundRepository,
    reader: TriviaReader,
    topic_channels: Mapping[int, str],
    admin_channel_ids: frozenset[int],
    client: TriviaClient | None = None,
) -> DiscordUseCases:
    """Wire the use cases to the driven adapters: commands to the write side, queries to the read side.

    With the Discord client, every contributed question also gets a review
    card in its server's admin channel. Tests may leave it out.
    """
    submit_question: SubmitQuestionUseCase = SubmitQuestion(
        platform=platform, questions=questions, topic_channels=topic_channels, admin_channel_ids=admin_channel_ids
    )
    if client is not None:
        submit_question = PostReviewCards(submit_question, client)
    return DiscordUseCases(
        start_game=StartGame(platform=platform, games=games, questions=questions, topic_channels=topic_channels),
        stop_game=StopGame(
            platform=platform,
            games=games,
            rounds=rounds,
            topic_channels=topic_channels,
            admin_channel_ids=admin_channel_ids,
        ),
        ask_next_question=AskNextQuestion(games=games, questions=questions, rounds=rounds),
        answer_question=AnswerQuestion(platform=platform, games=games, questions=questions, rounds=rounds),
        close_round=CloseRound(games=games, rounds=rounds),
        end_interrupted_game=EndInterruptedGame(games=games, rounds=rounds),
        submit_question=submit_question,
        review_question=ReviewQuestion(platform=platform, questions=questions, admin_channel_ids=admin_channel_ids),
        get_round=GetRound(reader=reader),
        get_answer=GetAnswer(reader=reader),
        get_game=GetGame(reader=reader),
        get_leaderboard=GetLeaderboard(reader=reader),
        list_running_games=ListRunningGames(reader=reader),
        get_review_card=GetReviewCard(platform=platform, reader=reader, admin_channel_ids=admin_channel_ids),
    )


async def run(settings: Settings) -> None:
    async with AsyncExitStack() as cleanup:
        # The write side creates the tables, so it opens first.
        database = await Database.open(settings.database_path)
        cleanup.push_async_callback(database.close)
        reader = await SqliteTriviaReader.open(settings.database_path)
        cleanup.push_async_callback(reader.close)

        client = TriviaClient(
            topic_channels=settings.topic_channels,
            admin_channel_ids=settings.admin_channel_ids,
            question_seconds=settings.question_seconds,
        )
        client.use_cases = build_use_cases(
            platform=DiscordChatPlatform(client),
            questions=SqlAlchemyQuestionRepository(database.sessions),
            games=SqlAlchemyGameRepository(database.sessions),
            rounds=SqlAlchemyRoundRepository(database.sessions),
            reader=reader,
            topic_channels=settings.topic_channels,
            admin_channel_ids=settings.admin_channel_ids,
            client=client,
        )
        # Closing the client stops the game runners before the database closes.
        await cleanup.enter_async_context(client)
        await client.start(settings.token)


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(prog="main.py", description="Run the trivia bot.")
    parser.add_argument(
        "--profile",
        help="read the settings in .env.PROFILE instead of .env, such as dev (see docs/Develop.md)",
    )
    args = parser.parse_args(argv)

    settings = load_settings(args.profile)
    discord.utils.setup_logging()
    log.info(
        "Settings from %s; database %s; questions open for %s seconds",
        env_file(args.profile).name,
        settings.database_path.resolve(),
        settings.question_seconds,
    )
    try:
        asyncio.run(run(settings))
    except KeyboardInterrupt:
        pass
    except discord.LoginFailure:
        raise SystemExit(
            "Discord refused the token in DISCORD_TOKEN. Copy a new one from the Bot page "
            "of the Discord Developer Portal."
        ) from None
    except discord.PrivilegedIntentsRequired:
        raise SystemExit(
            "Turn on the Server Members Intent on the Bot page of the Discord Developer Portal, "
            "then start the bot again."
        ) from None


if __name__ == "__main__":
    main()
