# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Project status

This is a Discord bot that plays multiple-choice trivia, one topic per channel (`/trivia start`, `/trivia stop`). Members contribute questions with `/trivia contribute`, and admins approve them from a review card in a private admin channel. It is written in Python and follows the architecture of the sibling project `discord-knowledge-bot`. Every feature in `docs/Features.md` is built and tested, but the bot has not yet been run against a live Discord server. The specification lives in `docs/`, and you should read it before you design anything:

- `docs/Features.md`: the user's request, how each feature is built, the choices made without asking the user (to confirm), and the open questions.
- `docs/Architecture.md`: the hexagonal design with CQRS that you must follow, including the game runner.
- `docs/Technology.md`: the stack (Python, discord.py, SQLAlchemy, aiosqlite, SQLite, python-dotenv, pytest).
- `docs/Documents.md`: the user docs required. They are written: `README.md` (at the root), `docs/Configure.md` (Discord setup, permissions, topics and channels, the admin channel, `.env`), `docs/Install.md` (run locally, seed), `docs/Deploy.md` (systemd on Ubuntu 20.04.6) and `docs/Develop.md` (the dev profile: `.env.dev`, `bot-dev.db`, seeding, debugging, an optional test bot). Keep them in step when behaviour, settings, log messages or permissions change. The invite link in Configure.md encodes the permissions as the integer 1068032 (View Channels 1024 + Send Messages 2048 + Embed Links 16384 + Connect 1048576, for voice channels' text chat) with the scopes `bot applications.commands`; 19456 without Connect.

There is no REST API, unlike the reference project: the request doesn't ask for one.

## Commands

The project is managed with **uv**. Python 3.14 is pinned in `.python-version`, and `pyproject.toml` requires `>=3.14`.

```sh
uv sync                                          # create .venv and install dependencies
uv run main.py                                   # run the bot (needs a .env file; see .env.example)
uv run main.py --profile dev                     # run with .env.dev and bot-dev.db (docs/Develop.md)
uv run python -m scripts.seed_questions          # add scripts/questions.json, approved (--profile, --author-id, a file)
uv run pytest                                    # run all tests
uv run pytest tests/test_game.py                 # run one test file
uv run pytest -k "hint"                          # run tests whose names match
uv add <pkg>                                     # add a runtime dependency
uv add --dev <pkg>                               # add a dev-only dependency
```

No linter or formatter is configured yet. Tests call use cases with `asyncio.run`; there is no pytest-asyncio.

## Code layout

```
bot/core/domain/                  question.py (Question, NewQuestion, Choice A-D, QuestionStatus, Verdict, clean_text,
                                  clean_choices, clean_hint, clean_topic, Question.review, length limits),
                                  game.py (Game, NewGame, Round, GameStatus, EndReason, LEADERBOARD_EVERY/SIZE,
                                  MAX_UNANSWERED_IN_A_ROW, shows_leaderboard_after, is_abandoned), errors.py (DomainError types)
bot/core/ports/driving/commands/  game.py (StartGame, StopGame, AskNextQuestion, AnswerQuestion, CloseRound,
                                  EndInterruptedGame), curation.py (SubmitQuestion, ReviewQuestion)
bot/core/ports/driving/queries/   game.py (GetRound, GetAnswer, GetGame, GetLeaderboard, ListRunningGames; read models
                                  RoundCard, AnswerResult, GameSummary, PlayerScore), curation.py (GetReviewCard;
                                  QuestionSummary, ReviewCard)
bot/core/ports/driven/            write side: QuestionRepository, GameRepository, RoundRepository; read side: TriviaReader;
                                  ChatPlatform (get_chat_channel: text and voice channels, with
                                  everyone_can_view; MemberAccess)
bot/core/use_cases/commands/      one folder per command, implementing its port
bot/core/use_cases/queries/       one folder per query, implementing its port
bot/core/use_cases/access.py      require_trivia_channel (-> channel, topic), require_viewer, admin_channel, is_admin,
                                  require_admin (the last three take admin_channel_ids)
bot/adapters/driving/discord/     client.py (TriviaClient: setup_hook, on_ready, close), use_cases.py (DiscordUseCases)
bot/adapters/driving/discord/ui/  commands.py (the /trivia group: start, stop, contribute),
                                  game.py (start_game, stop_game, AnswerButton, the cards, GameRunner, GameRunners,
                                  end_interrupted_games, announce_interrupted, BREAK_SECONDS),
                                  contribute.py (Draft, CardButton, QuestionModal, ChoicesModal, SentDrafts, submit),
                                  review.py (the review card, ReviewButton, PostReviewCards, check_admin_channels),
                                  messages.py (replies; explain() maps every DomainError to text),
                                  permissions.py (POST_PERMISSIONS, missing_permissions, lacks_access)
bot/adapters/driven/discord/      chat_platform.py (ChatPlatform)
bot/adapters/driven/sqlalchemy/   WRITE side: database.py (engine, create_all), models.py (THE schema), one module per port
bot/adapters/driven/sqlite/       READ side: trivia_reader.py (plain SQL over aiosqlite, PRAGMA query_only)
main.py                           composition root: reads .env or .env.<profile> (read_env, load_settings, check_separate,
                                  parse_topic_channels, parse_question_seconds), build_use_cases(), runs the client
scripts/seed_questions.py         operator tool (its own composition root): adds scripts/questions.json (Philosophy,
                                  Literature, Psychology x 12: the topics in the user's TOPIC_CHANNELS)
                                  as approved questions through the write-side repository; skips texts a topic already has;
                                  matches topics to TOPIC_CHANNELS ignoring case; records the bot's user ID (asked of
                                  Discord with DISCORD_TOKEN, HTTP login only) or --author-id as author and approver
tests/                            fakes.py + conftest.py (FakeChatPlatform, FakeStore behind all four storage ports, with
                                  race hooks); discord_fakes.py (FakeTextChannel, FakeVoiceChannel, FakeSentMessage, FakeClient,
                                  FakeInteraction, connect() wiring the real use cases for UI flow tests: test_game_runner.py,
                                  test_contribute.py, test_review_card.py, test_discord_ui.py); use case tests (test_game.py,
                                  test_curation.py); real-database tests for each side; test_round_trip.py; test_settings.py;
                                  test_dev_environment.py; test_seed_questions.py; test_architecture.py
```

All ports are async ABCs. A new use case is either a command or a query, and needs a driving port in `ports/driving/commands/` or `ports/driving/queries/`, an implementation in `use_cases/commands/<name>/` or `use_cases/queries/<name>/`, a field in `DiscordUseCases`, wiring in `main.build_use_cases` (and in `tests/discord_fakes.connect`, which calls it), and its `DomainError` types in `domain/errors.py` with a message in `ui/messages.explain` (`tests/test_discord_ui.py` fails if one is missing). The Discord adapter imports only driving ports, request types, read models and domain types, never use case classes, driven ports or driven adapters; only `main.py` does.

## Architecture

`docs/Architecture.md` has the full design. These are the rules that are easiest to break; `tests/test_architecture.py` checks the first four:

- **The core stays pure.** `bot/core/` must not import `discord`, `sqlalchemy`, `aiosqlite` or `sqlite3`. Test use cases with the fakes in `tests/fakes.py`.
- **CQRS, by the user's choice: SQLAlchemy for the write side, plain SQL for the read side.** Commands use only the write ports (`QuestionRepository`, `GameRepository`, `RoundRepository`), implemented with the SQLAlchemy ORM and Core in `adapters/driven/sqlalchemy/`. Queries use only `TriviaReader`, implemented with hand-written SQL over aiosqlite in `adapters/driven/sqlite/`, and `ChatPlatform`. Don't use SQLAlchemy in the read side or raw SQL strings in the write side.
- **Commands return at most an ID; queries return read models.** `AskNextQuestion` returns the round's ID (None when the game has ended) and the runner then asks `GetRound` for the card; `AnswerQuestion` returns nothing and the button asks `GetAnswer`. Queries never return domain entities and never change anything; the read connection is `PRAGMA query_only`.
- **The driving adapter calls the core only through driving ports**, via `DiscordUseCases`, built once in `main.build_use_cases`.
- **The write side owns the schema.** The tables are the models in `adapters/driven/sqlalchemy/models.py`; `Database.open` runs `create_all`, which adds missing tables but never alters existing ones. When you change a table, change the read side's SQL too (`tests/test_sqlite_trivia_reader.py` runs it against the models' tables), and remember that existing databases are not migrated: there is no Alembic yet.
- **One database, two connections.** The SQLAlchemy engine and the reader's aiosqlite connection open the same SQLite file. `database.py` turns on `foreign_keys` and WAL for every write connection. `main.run` opens the write side first, because it creates the tables.
- **Races are settled by the database, not by the runner.** One running game per channel (partial unique index), one answer per member and round (primary key), one winner per round (`UPDATE ... WHERE winner_id IS NULL`), one review (`UPDATE ... WHERE status = 'pending'`), no round added to an ended game (`INSERT ... SELECT ... WHERE EXISTS` a running game). Each returns False/None on losing, and the use case turns that into the right `DomainError`.
- **The game runner keeps time; the core decides.** `GameRunner` (Discord adapter) only sleeps, posts and edits cards. Who won, whether the game goes on, and the next question come from the core, from the database. Its wake event is an optimisation: a missed wake-up only delays the reveal until the question's time is up.
- **Discord owns servers, channels, members and permissions.** Ask `ChatPlatform` each time; don't copy them into the database.
- **`main.py` is the composition root.** It is the only place that reads `.env` and chooses the adapters. The `ChatPlatform` needs the client, so `main.py` creates the client first and then sets `client.use_cases`.

## Domain rules (from `docs/Features.md`)

- **Topics** come from `TOPIC_CHANNELS` (`Topic: id, id; Topic: id`, parsed by `main.parse_topic_channels` into channel ID -> topic). A channel has one topic; a topic many channels, across servers; case-only spelling differences are refused. Questions are stored with their topic as text and shared by all its channels in every server. A question stores the server it was contributed in (`guild_id`, NULL for seeded ones), which decides who reviews it.
- **Questions:** text 1-1000 (line breaks kept), four choices 1-100 each, one line, distinct ignoring case, an answer A-D, a hint 1-200 on one line (all required). The database has matching CHECK constraints.
- **Series:** `next_in_series(topic, channel_id)`: the first approved question of the topic with an ID greater than the last question asked in that channel (any game), else the first one (wrap). Derived from `rounds`, nothing else stored.
- **A game:** `/trivia start` by anyone who can see the trivia channel; one running game per channel. Each round is open `QUESTION_SECONDS` (10-600, default 30); the hint is added at half time if the round has no winner. One answer per member per round; the first correct answer wins the point and closes the round early. `BREAK_SECONDS` (5) after the start card and after each answer card.
- **Scores** are per game: points = rounds won. Top 5 (`LEADERBOARD_SIZE`) after every 10th round (`LEADERBOARD_EVERY`) and in the final card. Ties: the player whose last point came earlier (`MAX(number)`) ranks first.
- **The end:** `/trivia stop` (the starter, or an admin; `StopGame` ends the game, then closes its open round), `UNANSWERED` when the last 20 rounds (`MAX_UNANSWERED_IN_A_ROW`) had no answer at all (a wrong answer resets the count; computed in `RoundRepository.unanswered_in_a_row`), `NO_QUESTIONS` (a safety net: questions are never deleted), and `INTERRUPTED` (restart, or the runner can't post).
- **After a restart:** games still `running` in the database have no runner. `setup_hook` ends them (`EndInterruptedGame`) before `tree.sync()` and before the bot connects; `on_ready` posts their final scores (`announce_interrupted`).
- **Admins:** members who can see the server's admin channel, plus members with Manage Server (or Administrator) (`access.is_admin`). The admin channel is the first, by ID, of `ADMIN_CHANNEL_IDS` in that server that the bot can see and `@everyone` can't (`access.admin_channel`). One that `@everyone` can see is ignored.
- **Contributions:** anyone who can see a trivia channel, but `SubmitQuestion` raises `NoAdminChannel` when the channel's server has no usable admin channel (no API to review through). Pending -> approved or rejected, final (`Question.review` raises `QuestionNotPending`).
- **/trivia contribute card:** ephemeral, buttons Question, Choices, Submit (disabled until complete), Discard. The draft lives in the card's embed (description = question; fields "Choice A".."Choice D", "Correct answer", "Hint"; placeholders only in a "Still to write" field), read back with `Draft.of(interaction.message)`. Two modals because Discord allows 5 components per modal: `QuestionModal` (question paragraph + hint) and `ChoicesModal` (four inputs + a required `Select` for the answer). `client.sent_drafts` claims the card's message ID before submitting; a refusal releases it and leaves the card. `PostReviewCards` posts the review card in the admin channel (logs failures, never raises).

## discord.py details that matter here

- Every button is a `DynamicItem` (`AnswerButton`: `trivia:answer:<round_id>:<A|B|C|D>`; `CardButton`: `trivia:contribute:<channel_id>:<question|choices|submit|discard>`; `ReviewButton`: `trivia:review:<question_id>:<approve|reject>`), registered with `add_dynamic_items` in `setup_hook`. They work after restarts; old answer buttons then get "This question is over".
- **Send a view only from the module that handles its buttons.** `ViewStore.add_view` registers the DynamicItem class of every view sent, and keeps any view with plain custom-ID buttons in memory forever. That is why `ui/review.py`, not a driven adapter, posts the review card, and `ui/game.py` the question cards.
- **Modals are keyed by custom ID alone** in discord.py's view store, so both modals keep the default random custom ID. They time out after an hour; a form can't be sent after that or after a restart (the card keeps the draft). Their fields use `discord.ui.Label` (discord.py 2.6+), with the inputs in `text_input`/`hint_input`/`choice_inputs`/`answer_select` (`Modal.title` is taken).
- **Do not call `view.stop()` on these views** after sending them. `ViewStore.remove_view` can pop the DynamicItems' patterns from the store and break every button.
- discord.py only logs exceptions from a DynamicItem's callback, so each callback catches `Exception` and calls `report_failure`. `/trivia` errors go through `tree.error`.
- Interactions that reach the core defer first, because a member lookup can take longer than Discord's 3 seconds: `/trivia start`, `/trivia stop` and the answer buttons with `defer(ephemeral=True, thinking=True)` and a followup; Submit, Approve and Reject with a plain `defer()`, then edit the card they were clicked on.
- The countdown is `discord.utils.format_dt(closes_at, "R")`, which each Discord app updates itself; the card is edited only for the hint and the result.
- `GameRunner.run` re-raises `CancelledError` (from `GameRunners.close` at shutdown, leaving the game for the next start-up to end) and turns any other exception into `INTERRUPTED`. Tests monkeypatch `ui.game.BREAK_SECONDS`, which the runner reads when it is built.
- `tree.sync()` runs in `setup_hook` on every start; it replaces the bot's global commands, so it is idempotent.
- Intents: `guilds` and `members`. **Members is privileged** and must be turned on in the Developer Portal; without it discord.py raises `PrivilegedIntentsRequired`, which `main.main` turns into a message. It keeps the member cache current for the per-click access check; `DiscordChatPlatform` falls back to `fetch_member`.
- Guild permissions: `member.guild_permissions.manage_guild` (True for the owner and Administrators); channel visibility: `channel.permissions_for(member).view_channel`. Trivia and admin channels are `discord.TextChannel` (announcement channels included) or `discord.VoiceChannel`, whose text chat holds the game: `CHAT_CHANNELS` in `adapters/driven/discord/chat_platform.py` and in `ui/permissions.py` (which also has the `ChatChannel` type). Threads, forums, stage channels and categories don't count.
- Permissions in trivia and admin channels: View Channels, Send Messages, Embed Links (`ui/permissions.POST_PERMISSIONS`), plus Connect in a voice channel (`VOICE_CHAT_PERMISSIONS`): Discord denies everything in a voice channel, its text chat included, to whoever can't connect, but discord.py's `VoiceChannel.permissions_for` doesn't clear Send Messages for that, so `needed_permissions` checks Connect itself. `/trivia start` checks them first and refuses with what is missing; the bot edits only its own messages and never reads the channel, so it needs neither Manage Messages nor Read Message History.

## Database schema

Defined in `bot/adapters/driven/sqlalchemy/models.py`, created by `Database.open`:

- `questions`: `id` INTEGER PK, `guild_id` (NULL for seeded), `topic`, `text`, `choice_a`..`choice_d`, `answer` ('A'-'D'), `hint`, `status` ('pending'/'approved'/'rejected'), `submitted_by`, `submitted_at`, `reviewed_by`, `reviewed_at`. CHECKs on status, answer, lengths, and that reviewer and review time are set exactly when not pending. Index on (`topic`, `status`).
- `games`: `id` PK, `guild_id`, `channel_id`, `topic`, `status` ('running'/'ended'), `end_reason`, `started_by`, `started_at`, `ended_by` (only for 'stopped'), `ended_at`. CHECKs tie status, end_reason, ended_at and ended_by together. Partial unique index `ux_games_running_channel_id` on `channel_id` WHERE status = 'running'; index on `channel_id`.
- `rounds`: `id` PK, `game_id` FK, `question_id` FK, `number` (1-based, unique per game), `asked_at`, `closed_at` (NULL while open), `winner_id`. CHECK winner implies closed. Index on `question_id`.
- `answers`: PK (`round_id`, `user_id`), FK to `rounds`, `choice`, `correct`, `answered_at`.

Discord IDs are BIGINT. Every time is UTC from the database's `CURRENT_TIMESTAMP` (set explicitly on update), stored by SQLite as text like `2026-12-21 09:30:00`; the read side parses it with `datetime.fromisoformat` and attaches UTC. Rows are never deleted.

## Configuration and deployment

- Settings come from `.env` (ignored by git): `DISCORD_TOKEN`, `TOPIC_CHANNELS`, and optionally `ADMIN_CHANNEL_IDS` (one per server; can't overlap the trivia channels), `QUESTION_SECONDS` (10-600, default 30) and `DATABASE_PATH` (default `bot.db`). `.env.example` documents them. Environment variables win over the file. `.env` is read from the project folder (beside `main.py`); `DATABASE_PATH` is relative to the working directory.
- **Profiles** (the dev environment): `--profile NAME` (main.py and the seed script) reads only `.env.NAME`, never `.env`, and defaults the database to `bot-NAME.db`. `.env.dev` is copied from `.env.example`. A profile may use the same token and channels as `.env`; `check_separate` refuses only a profile whose resolved database path equals `.env`'s. With a shared token, only one copy may be online at a time. `load_settings` takes `environ` and `directory` so tests don't touch `os.environ`; nothing calls `load_dotenv`.
- **Debugging uses `.env.dev`.** VS Code's Python debugger injects an env file into the process (`.env` by default), and environment variables win over the settings file, so every configuration in `.vscode/launch.json` sets `"envFile": "${workspaceFolder}/.env.dev"` (the bot also gets `--profile dev`), and `.vscode/settings.json` sets `python.envFile` to `.env.dev` and `python.terminal.useEnvFile` to false. `tests/test_dev_environment.py` checks this.
- The deployment target is **Ubuntu 20.04.6 LTS**. Its system Python is 3.8, so Deploy.md provisions Python 3.14 through uv (`uv python install`), not apt. No inbound port is needed.
