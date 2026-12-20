"""Adds the questions in a JSON file to the database, already approved, so games can ask them at once.

    uv run python -m scripts.seed_questions                     # the questions in scripts/questions.json
    uv run python -m scripts.seed_questions other.json
    uv run python -m scripts.seed_questions --author-id 456     # without asking Discord
    uv run python -m scripts.seed_questions --profile dev       # into bot-dev.db

This is an operator's tool and, like main.py, a composition root of its own. It
writes through the write side's repository rather than the use cases, because
no member's permission is involved, and approves each question with the
domain's own rule (Question.review). The questions are recorded as contributed
and approved by the bot itself (its Discord user ID, which the script asks
Discord for with DISCORD_TOKEN) unless --author-id says otherwise. They belong
to no server: every channel of their topic asks them.

A question whose text its topic already has is skipped, so running the script
again adds only the new ones. Games ask a topic's questions in the order they
were added, so the order in the file is the order players see them in.

The settings come from .env, or from .env.<profile> with --profile, as for
main.py. A topic in the file is matched to TOPIC_CHANNELS ignoring case, and
takes the spelling written there.

The file is a list of topics: {"topic", "questions": [{"question", "choices", "answer", "hint"}]},
where "choices" lists four choices and "answer" is the letter of the correct one, A to D.
"""

import argparse
import asyncio
import json
from dataclasses import dataclass
from pathlib import Path

import discord

from bot.adapters.driven.sqlalchemy.database import Database
from bot.adapters.driven.sqlalchemy.question_repository import SqlAlchemyQuestionRepository
from bot.adapters.driven.sqlite.trivia_reader import SqliteTriviaReader
from bot.core.domain.errors import DomainError
from bot.core.domain.question import (
    CHOICE_MAX_LENGTH,
    HINT_MAX_LENGTH,
    QUESTION_MAX_LENGTH,
    Choice,
    NewQuestion,
    Verdict,
    clean_choices,
    clean_hint,
    clean_text,
    clean_topic,
)
from main import check_separate, default_database_path, env_file, parse_topic_channels, read_env

DEFAULT_FILE = Path(__file__).with_name("questions.json")


class SeedError(Exception):
    """A problem the person running the script has to fix. main() prints it and stops."""


@dataclass(frozen=True)
class SeedQuestion:
    text: str
    choices: tuple[str, str, str, str]
    answer: Choice
    hint: str


@dataclass(frozen=True)
class SeedTopic:
    topic: str
    questions: list[SeedQuestion]


def load_seed_file(path: Path) -> list[SeedTopic]:
    """Read and check the file, or raise SeedError saying what is wrong and where."""
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except OSError as error:
        raise SeedError(f"Can't read {path}: {error}") from None
    except json.JSONDecodeError as error:
        raise SeedError(f"{path} is not valid JSON: {error}") from None
    if not isinstance(data, list):
        raise SeedError(f"{path} must hold a list of topics")
    topics = []
    for index, entry in enumerate(data, start=1):
        if not isinstance(entry, dict) or not isinstance(entry.get("questions"), list):
            raise SeedError(f"Topic {index} must have a \"topic\" and a list of \"questions\"")
        try:
            topic = clean_topic(str(entry.get("topic", "")))
        except ValueError as error:
            raise SeedError(f"Topic {index}: {error}") from None
        questions = [load_question(item, f"{topic}, question {number}") for number, item in enumerate(entry["questions"], start=1)]
        topics.append(SeedTopic(topic=topic, questions=questions))
    return topics


def load_question(item: object, where: str) -> SeedQuestion:
    if not isinstance(item, dict):
        raise SeedError(f"{where} must be an object with \"question\", \"choices\", \"answer\" and \"hint\"")
    try:
        text = clean_text(str(item.get("question", "")))
        raw_choices = item.get("choices")
        if not isinstance(raw_choices, list):
            raise SeedError(f"{where}: \"choices\" must be a list of four choices")
        choices = clean_choices([str(choice) for choice in raw_choices])
        hint = clean_hint(str(item.get("hint", "")))
    except DomainError as error:
        limits = (
            f"the question 1 to {QUESTION_MAX_LENGTH} characters, four different choices of 1 to "
            f"{CHOICE_MAX_LENGTH}, and a hint of 1 to {HINT_MAX_LENGTH}"
        )
        raise SeedError(f"{where} breaks a rule ({type(error).__name__}): it needs {limits}") from None
    try:
        answer = Choice(str(item.get("answer", "")).strip().upper())
    except ValueError:
        raise SeedError(f"{where}: \"answer\" must be the letter of the correct choice, A to D") from None
    return SeedQuestion(text=text, choices=choices, answer=answer, hint=hint)


def resolve_topics(topics: list[SeedTopic], configured: set[str]) -> tuple[list[SeedTopic], list[str]]:
    """Give each topic the spelling TOPIC_CHANNELS uses, and return the topics no channel plays."""
    spellings = {topic.casefold(): topic for topic in configured}
    resolved = [
        SeedTopic(topic=spellings.get(entry.topic.casefold(), entry.topic), questions=entry.questions)
        for entry in topics
    ]
    unplayed = [entry.topic for entry in resolved if entry.topic not in configured]
    return resolved, unplayed


async def look_up_bot_id(token: str) -> int:
    """The bot's own Discord user ID, from its token. It logs in over HTTP only; it doesn't go online."""
    client = discord.Client(intents=discord.Intents.none())
    try:
        await client.login(token)
        if client.user is None:
            raise SeedError("Discord didn't say who the bot is. Try again, or pass --author-id.")
        return client.user.id
    except discord.LoginFailure:
        raise SeedError("Discord refused the token in DISCORD_TOKEN. Fix it, or pass --author-id.") from None
    except discord.HTTPException as error:
        raise SeedError(f"Couldn't reach Discord ({error}). Try again, or pass --author-id.") from None
    finally:
        await client.close()


async def seed(database_path: Path, topics: list[SeedTopic], author_id: int) -> dict[str, tuple[int, int]]:
    """Add the questions not already there, approved by author_id. Return (added, skipped) per topic."""
    counts: dict[str, tuple[int, int]] = {}
    database = await Database.open(database_path)  # The write side creates the tables first.
    try:
        reader = await SqliteTriviaReader.open(database_path)
        try:
            questions = SqlAlchemyQuestionRepository(database.sessions)
            for entry in topics:
                existing = {question.text for question in await reader.list_questions(entry.topic)}
                added = skipped = 0
                for item in entry.questions:
                    if item.text in existing:
                        skipped += 1
                        continue
                    question_id = await questions.add(
                        NewQuestion(
                            guild_id=None,
                            topic=entry.topic,
                            text=item.text,
                            choices=item.choices,
                            answer=item.answer,
                            hint=item.hint,
                            submitted_by=author_id,
                        )
                    )
                    question = await questions.get(question_id)
                    assert question is not None
                    await questions.save_review(question.review(Verdict.APPROVE, author_id))
                    existing.add(item.text)
                    added += 1
                previous_added, previous_skipped = counts.get(entry.topic, (0, 0))
                counts[entry.topic] = (previous_added + added, previous_skipped + skipped)
        finally:
            await reader.close()
    finally:
        await database.close()
    return counts


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(
        prog="python -m scripts.seed_questions", description="Add approved trivia questions from a JSON file."
    )
    parser.add_argument("file", nargs="?", type=Path, default=DEFAULT_FILE, help="the JSON file (default: %(default)s)")
    parser.add_argument("--profile", help="read .env.PROFILE instead of .env, such as dev (see docs/Develop.md)")
    parser.add_argument("--author-id", type=int, help="record this Discord user ID as author, instead of the bot's")
    args = parser.parse_args(argv)

    values = read_env(args.profile)
    database_path = Path(values.get("DATABASE_PATH", "").strip() or default_database_path(args.profile))
    if args.profile is not None:
        check_separate(args.profile, database_path=database_path)
    configured: set[str] = set()
    if values.get("TOPIC_CHANNELS", "").strip():
        try:
            configured = set(parse_topic_channels(values["TOPIC_CHANNELS"]).values())
        except ValueError as error:
            raise SystemExit(f"TOPIC_CHANNELS in {env_file(args.profile).name} is not right: {error}.") from None

    try:
        topics, unplayed = resolve_topics(load_seed_file(args.file), configured)
        author_id = args.author_id
        if author_id is None:
            token = values.get("DISCORD_TOKEN", "").strip()
            if not token:
                raise SeedError(f"DISCORD_TOKEN is not set in {env_file(args.profile).name}. Set it, or pass --author-id.")
            author_id = asyncio.run(look_up_bot_id(token))
        counts = asyncio.run(seed(database_path, topics, author_id))
    except SeedError as error:
        raise SystemExit(str(error)) from None

    print(f"Database: {database_path.resolve()}")
    for topic, (added, skipped) in counts.items():
        print(f"{topic}: added {added}, skipped {skipped} already there")
    for topic in unplayed:
        print(f"Note: no channel in TOPIC_CHANNELS plays {topic!r} yet; its questions wait until one does.")


if __name__ == "__main__":
    main()
