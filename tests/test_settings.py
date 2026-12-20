"""Reading the settings from .env (or .env.<profile>) and the environment."""

from pathlib import Path

import pytest

from main import (
    DEFAULT_QUESTION_SECONDS,
    load_settings,
    parse_channel_ids,
    parse_question_seconds,
    parse_topic_channels,
)

TOKEN = "test-token"


def settings(tmp_path, profile=None, **values):
    environ = {"DISCORD_TOKEN": TOKEN, "TOPIC_CHANNELS": "Literature: 1"} | values
    return load_settings(profile, environ={k: v for k, v in environ.items() if v is not None}, directory=tmp_path)


def test_topic_channels_map_each_channel_to_its_topic():
    assert parse_topic_channels(" Literature : 1, 2 ;Science:3;\n General   Knowledge: 4,; Literature: 5") == {
        1: "Literature",
        2: "Literature",
        3: "Science",
        4: "General Knowledge",
        5: "Literature",
    }


@pytest.mark.parametrize(
    "raw",
    [
        "",
        " ; ",
        "Literature 1, 2",  # no colon
        ": 1",  # no topic
        "Literature:",  # no channel
        "Literature: one",  # not an ID
        "Literature: 1; Science: 1",  # one channel, two topics
        "Literature: 1; literature: 2",  # one topic, two spellings
    ],
)
def test_topic_channels_are_refused_unless_well_formed(raw):
    with pytest.raises(ValueError):
        parse_topic_channels(raw)


def test_channel_ids_ignore_spaces_and_empty_entries():
    assert parse_channel_ids(" 1, 2,,3 ,") == {1, 2, 3}
    with pytest.raises(ValueError):
        parse_channel_ids("1, x")


def test_question_seconds_default_to_thirty_and_stay_between_ten_and_six_hundred():
    assert parse_question_seconds("  ") == DEFAULT_QUESTION_SECONDS == 30
    assert parse_question_seconds("10") == 10
    assert parse_question_seconds(" 600 ") == 600
    for raw in ("9", "601", "abc", "12.5", "-20"):
        with pytest.raises(ValueError):
            parse_question_seconds(raw)


def test_the_settings_come_from_the_env_file_and_the_environment_wins(tmp_path):
    (tmp_path / ".env").write_text(
        "DISCORD_TOKEN=file-token\nTOPIC_CHANNELS=Science: 7\nADMIN_CHANNEL_IDS=8, 9\nQUESTION_SECONDS=45\n",
        encoding="utf-8",
    )

    loaded = load_settings(None, environ={"DISCORD_TOKEN": "env-token"}, directory=tmp_path)

    assert (loaded.token, dict(loaded.topic_channels), loaded.admin_channel_ids) == ("env-token", {7: "Science"}, {8, 9})
    assert (loaded.question_seconds, loaded.database_path) == (45, Path("bot.db"))


def test_the_optional_settings_have_defaults(tmp_path):
    loaded = settings(tmp_path)
    assert (loaded.admin_channel_ids, loaded.question_seconds, loaded.database_path) == (frozenset(), 30, Path("bot.db"))


@pytest.mark.parametrize(
    ("values", "message"),
    [
        ({"DISCORD_TOKEN": " "}, "DISCORD_TOKEN is not set"),
        ({"TOPIC_CHANNELS": None}, "TOPIC_CHANNELS is not right"),
        ({"TOPIC_CHANNELS": "Literature 1"}, "has no colon"),
        ({"ADMIN_CHANNEL_IDS": "admins"}, "ADMIN_CHANNEL_IDS must list"),
        ({"ADMIN_CHANNEL_IDS": "1"}, "in both TOPIC_CHANNELS and ADMIN_CHANNEL_IDS"),
        ({"QUESTION_SECONDS": "5"}, "QUESTION_SECONDS must be"),
    ],
)
def test_a_wrong_setting_stops_the_bot_with_a_message(tmp_path, values, message):
    with pytest.raises(SystemExit) as stopped:
        settings(tmp_path, **values)
    assert message in str(stopped.value)


def test_a_profile_reads_only_its_own_file_and_has_its_own_database(tmp_path):
    (tmp_path / ".env").write_text("DISCORD_TOKEN=real\nTOPIC_CHANNELS=Literature: 1\n", encoding="utf-8")
    (tmp_path / ".env.dev").write_text("DISCORD_TOKEN=dev\nTOPIC_CHANNELS=Science: 2\n", encoding="utf-8")

    loaded = load_settings("dev", environ={}, directory=tmp_path)

    assert (loaded.token, dict(loaded.topic_channels), loaded.database_path) == ("dev", {2: "Science"}, Path("bot-dev.db"))


def test_a_profile_needs_its_file_and_a_proper_name(tmp_path):
    with pytest.raises(SystemExit, match="no .env.dev file"):
        load_settings("dev", environ={}, directory=tmp_path)
    with pytest.raises(SystemExit, match="not a profile name"):
        load_settings("../prod", environ={}, directory=tmp_path)


def test_a_profile_may_not_share_the_real_database(tmp_path):
    (tmp_path / ".env").write_text("DISCORD_TOKEN=real\nTOPIC_CHANNELS=Literature: 1\n", encoding="utf-8")
    (tmp_path / ".env.dev").write_text(
        "DISCORD_TOKEN=real\nTOPIC_CHANNELS=Literature: 1\nDATABASE_PATH=bot.db\n", encoding="utf-8"
    )

    with pytest.raises(SystemExit, match="same database as .env"):
        load_settings("dev", environ={}, directory=tmp_path)
