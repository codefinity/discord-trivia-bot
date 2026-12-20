"""The seed script: the bundled questions follow the rules, and seeding adds each question once, approved."""

import asyncio
import json
from collections import Counter

import pytest

from bot.adapters.driven.sqlalchemy.database import Database
from bot.adapters.driven.sqlite.trivia_reader import SqliteTriviaReader
from bot.core.domain.question import Choice, QuestionStatus
from scripts.seed_questions import DEFAULT_FILE, SeedError, load_seed_file, resolve_topics, seed
from tests.fakes import BOT_ID


def test_the_bundled_questions_cover_several_topics_and_follow_the_rules():
    topics = load_seed_file(DEFAULT_FILE)

    assert [topic.topic for topic in topics] == ["Philosophy", "Literature", "Psychology"]
    assert all(len(topic.questions) >= 10 for topic in topics)
    for topic in topics:
        texts = [question.text for question in topic.questions]
        assert len(set(texts)) == len(texts), topic.topic


def test_the_bundled_answers_are_spread_over_the_four_choices():
    answers = Counter(question.answer for topic in load_seed_file(DEFAULT_FILE) for question in topic.questions)
    assert set(answers) == set(Choice)
    assert min(answers.values()) >= 8


@pytest.mark.parametrize(
    ("content", "message"),
    [
        ("not json", "not valid JSON"),
        ('{"topic": "Literature"}', "list of topics"),
        ('[{"topic": "Literature"}]', "list of \"questions\""),
        ('[{"topic": " ", "questions": []}]', "Topic 1"),
        ('[{"topic": "Lit", "questions": [{"question": "Q?", "choices": ["a", "b", "c"], "answer": "A", "hint": "h"}]}]', "Lit, question 1"),
        ('[{"topic": "Lit", "questions": [{"question": "Q?", "choices": ["a", "b", "c", "d"], "answer": "E", "hint": "h"}]}]', "A to D"),
        ('[{"topic": "Lit", "questions": [{"question": "Q?", "choices": "abcd", "answer": "A", "hint": "h"}]}]', "list of four"),
    ],
)
def test_a_wrong_file_says_what_is_wrong_and_where(tmp_path, content, message):
    path = tmp_path / "questions.json"
    path.write_text(content, encoding="utf-8")

    with pytest.raises(SeedError, match=message):
        load_seed_file(path)


def test_topics_take_the_spelling_of_the_settings(tmp_path):
    path = tmp_path / "questions.json"
    path.write_text(
        json.dumps(
            [
                {"topic": "literature", "questions": []},
                {"topic": "Art", "questions": []},
            ]
        ),
        encoding="utf-8",
    )

    topics, unplayed = resolve_topics(load_seed_file(path), {"Literature", "Science"})

    assert [topic.topic for topic in topics] == ["Literature", "Art"]
    assert unplayed == ["Art"]


def test_seeding_adds_each_question_once_approved_by_the_author_and_in_order(tmp_path):
    path = tmp_path / "bot.db"
    topics = load_seed_file(DEFAULT_FILE)

    first = asyncio.run(seed(path, topics, BOT_ID))
    again = asyncio.run(seed(path, topics, BOT_ID))

    async def read():
        await (await Database.open(path)).close()
        reader = await SqliteTriviaReader.open(path)
        try:
            return await reader.list_questions("Literature")
        finally:
            await reader.close()

    literature = asyncio.run(read())
    [in_file] = [topic.questions for topic in topics if topic.topic == "Literature"]
    assert first["Literature"] == (len(in_file), 0)
    assert again["Literature"] == (0, len(in_file))
    assert [question.text for question in literature] == [question.text for question in in_file]
    assert all(
        (question.status, question.submitted_by, question.reviewed_by, question.guild_id)
        == (QuestionStatus.APPROVED, BOT_ID, BOT_ID, None)
        for question in literature
    )
