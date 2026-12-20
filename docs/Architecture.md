# Architecture to be followed

The design follows `discord-knowledge-bot`: a hexagonal architecture with CQRS, SQLAlchemy for the write side and plain SQL for the read side.

## Hexagonal Architecture

The core holds the business logic and defines ports (interfaces) for everything it needs from outside. Adapters connect the core to the outside world:

```
                                              ┌── Discord (channels, members, permissions)
Discord ──> Driving adapter -> Core -> Driven adapters ─┤
                                              ├── Write side: SQLAlchemy ─┐
                                              └── Read side: plain SQL ───┴─ one SQLite database
```

The core never imports `discord`, `sqlalchemy`, `aiosqlite` or `sqlite3`. `tests/test_architecture.py` checks this.

## Driving Adapter

### Discord (`adapters/driving/discord/`)

It calls the core only through driving ports. It never imports use case classes or driven adapters; only `main.py` does.

- Event handlers (`client.py`):
  - Before connecting (`setup_hook`): register the buttons, end the games a restart interrupted, and register `/trivia` with Discord.
  - Once connected (`on_ready`): log which trivia channels the bot can play in, log what keeps an admin channel from working, and post the final scores of the interrupted games in their channels.
- UI (`ui/`):
  - `commands.py`: the `/trivia` command group, with `start`, `stop` and `contribute`.
  - `game.py`: `/trivia start` and `/trivia stop`, the question card with its A to D buttons (`AnswerButton`), the answer and score cards, and the **game runner** (below).
  - `contribute.py`: `/trivia contribute`, its card, and its two pop-up forms (`QuestionModal`, `ChoicesModal`).
  - `review.py`: the review card in each admin channel, with its Approve and Reject buttons, and the start-up check of the admin channels.
  - `messages.py`: the replies, and the refusal message for every `DomainError` (`explain`).
  - `permissions.py`: the permissions the bot needs to post in a channel, and what to log when it lacks them.

Every button is a `DynamicItem` whose custom ID carries what it acts on (`trivia:answer:<round_id>:<A|B|C|D>`, `trivia:contribute:<channel_id>:<question|choices|submit|discard>`, `trivia:review:<question_id>:<approve|reject>`), registered in `setup_hook`. A click is checked by the core whatever the bot remembers, also after a restart.

### The game runner

A game needs a clock: post a question, show its hint halfway, close it when its time is up, pause, ask the next one. Time is Discord's business here, not a business rule, so the clock lives in the Discord adapter: `GameRunner` (`ui/game.py`), one asyncio task per running game, kept in `GameRunners` on the client. For each question it:

1. runs `AskNextQuestion`, which picks the channel's next question in the series and records it as the game's next round, or returns None if the game has ended;
2. runs `GetRound` and posts the question card;
3. waits half the question's time, then, if the question is still open, adds the hint;
4. waits the rest of the time, then runs `CloseRound`, which closes the question and ends the game if nobody answered 20 questions in a row;
5. runs `GetRound` again and edits the card to show the answer and the winner;
6. runs `GetGame`, and after every tenth question `GetLeaderboard` to post the top 5;
7. pauses 5 seconds (`BREAK_SECONDS`) and starts again, until the game has ended. It then posts the final scores.

The runner waits on an `asyncio.Event`, so it moves on as soon as something happens: when a click wins the question (the `AnswerButton` handler calls `GameRunners.round_won`), or when `/trivia stop` ends the game (`GameRunners.game_stopped`). The runner decides nothing itself: who won, whether the game goes on, and which question comes next are all answered by the core, from the database. So a runner that misses a wake-up still does the right thing when its time is up.

The runner lives in memory. When the bot stops, its runners stop with it; the games they ran are still "running" in the database. `setup_hook` ends them (`EndInterruptedGame`) before the bot connects, so before anyone can start a new game, and `on_ready` posts their final scores. If the runner can't post in its channel (for example, the bot lost its permissions), it ends the game the same way.

### The /trivia contribute card

The card is an ephemeral message that holds the draft itself: the question in its embed's description, the choices, the correct one and the hint in its fields. Nothing is stored until Submit runs `SubmitQuestion`. **Question** and **Choices** each open a pop-up form (modal), filled from the card; sending the form edits the card (`Draft.of` reads it back). Discord allows five components in a modal, and the question needs seven (text, hint, four choices, the correct one), hence two forms. discord.py keeps a modal in memory under a random custom ID, for an hour; it is not a DynamicItem, so a form open across a restart can't be sent. `SentDrafts` (on the client) remembers which cards were submitted, so a second click doesn't submit twice.

### The review card

Every submitted question gets a review card in the admin channel of its server. The card is Discord's business, so the core's `SubmitQuestion` doesn't post it: `main.py` wraps it in `PostReviewCards` (`ui/review.py`), a `SubmitQuestionUseCase` that submits, then asks `GetReviewCard` for the card and where it goes, and posts it. A failure to post is logged, never raised: the question is saved either way. After a click on Approve or Reject, the UI runs `ReviewQuestion`, then `GetReviewCard` to redraw the card with the review. The card is posted by the module that handles its buttons, because discord.py registers the DynamicItem class of every view it sends.

## Core

- `domain/`:
  - `question.py`: the question (`Question`, `NewQuestion`), its choices (`Choice`, A to D), its status and the review verdicts, the rules for its text, choices, hint and topic (`clean_text`, `clean_choices`, `clean_hint`, `clean_topic`), and its review (`Question.review`, which refuses a second review).
  - `game.py`: the game (`Game`, `NewGame`), its status and why it ended (`EndReason`), its rounds (`Round`: one question asked in a game), and the game's rules: the top 5 every 10 questions (`shows_leaderboard_after`) and the end after 20 unanswered questions in a row (`is_abandoned`).
  - `errors.py`: the `DomainError` types.
- `ports/`: the interfaces the core defines. Every method is async (`async def`), because discord.py runs on asyncio and a blocking call would stall everything else.
  - `driving/`: what the core offers to driving adapters. One port per use case with its request type, split into commands and queries.
    - `commands/`: `game.py` (StartGame, StopGame, AskNextQuestion, AnswerQuestion, CloseRound, EndInterruptedGame) and `curation.py` (SubmitQuestion, ReviewQuestion).
    - `queries/`: `game.py` (GetRound, GetAnswer, GetGame, GetLeaderboard, ListRunningGames) and `curation.py` (GetReviewCard), with their read models (`RoundCard`, `AnswerResult`, `GameSummary`, `PlayerScore`, `QuestionSummary`, `ReviewCard`).
  - `driven/`: what the core needs from outside.
    - Write side: `QuestionRepository` (questions, their review, and the next one in a channel's series), `GameRepository` (games: start, end), `RoundRepository` (the questions each game asked, the answers, the winners).
    - Read side: `TriviaReader`, which returns read models.
    - `ChatPlatform`: Discord's channels with a text chat, text and voice channels (and whether `@everyone` can see each), and what a member may do there (see the channel, manage the server).
- `use_cases/`: one folder per use case, split like the driving ports. `access.py` holds the checks they share: is this a trivia channel and what is its topic, can the member see it, which is the server's admin channel, is the member an admin.

## Commands and Queries (CQRS)

Use cases that change something (commands) are kept apart from use cases that only read (queries), and so are their two sides of the database:

| | Commands | Queries |
|---|---|---|
| Driving ports | `ports/driving/commands/` | `ports/driving/queries/` |
| Driven ports | `QuestionRepository`, `GameRepository`, `RoundRepository` | `TriviaReader` |
| Adapter | `adapters/driven/sqlalchemy/`: SQLAlchemy ORM, async | `adapters/driven/sqlite/`: plain SQL with aiosqlite |
| Works with | domain entities (`Question`, `Game`, `Round`) | read models (frozen dataclasses defined with the query ports) |

- **Commands** change the database through the write side and return at most what the caller needs to go on: `StartGame` the new game's ID, `AskNextQuestion` the new round's ID (or None when the game has ended), `SubmitQuestion` the new question's ID. The caller then asks a query for anything it displays: after `AskNextQuestion`, the runner runs `GetRound` to draw the card; after `AnswerQuestion`, the button runs `GetAnswer` to tell the member how it went; after `SubmitQuestion` and `ReviewQuestion`, the UI runs `GetReviewCard`.
- **Queries** never change anything. They read through `TriviaReader` or ask Discord, and return read models, never domain entities. The read side's connection is opened with `PRAGMA query_only`, so SQLite itself refuses a write from it.
- Commands never use `TriviaReader`, and queries never use the write side's ports. `tests/test_architecture.py` checks both.
- Both sides use **one database**. There is no separate read database, no events and no command bus: the read side's SQL reads the tables the write side keeps, and the `DiscordUseCases` container given to the driving adapter plays the part of a bus.
- **The write side owns the schema.** The tables are the SQLAlchemy models in `adapters/driven/sqlalchemy/models.py`; `Database.open` creates any that are missing at start-up. The read side's SQL in `adapters/driven/sqlite/trivia_reader.py` must follow them. `tests/test_sqlite_trivia_reader.py` runs that SQL against tables the write side created.

## Rules that live in the core

- **Topics and channels.** A trivia channel is one listed in `TOPIC_CHANNELS`, with its topic. Every use case that takes a channel checks it is a trivia channel the bot can see, and that the member can see it (`access.require_trivia_channel`, `access.require_viewer`), including each click on an answer button.
- **One game per channel.** `StartGame` refuses a channel whose game is running. Two starts at once can't both succeed: a partial unique index on `games(channel_id) WHERE status = 'running'` allows one, and the other is told a game is running.
- **The series.** `QuestionRepository.next_in_series` picks the topic's first approved question, by ID, after the last question the channel asked (in any game), and the first one again after the last. The place in the series is derived from the rounds, so nothing else is stored.
- **One try each, the first correct answer wins.** `AnswerQuestion` records the answer only while the question is open, and only once per member (the primary key of `answers`); then, if it is correct, it awards the point only if nobody has it yet, in one conditional `UPDATE`. Of two correct clicks at once, one wins and the other is told someone was faster.
- **Closing.** `CloseRound` closes the question (late clicks are then refused) and ends the game when the last 20 questions got no answer at all (`is_abandoned`). The count is derived from the rounds and answers, so it is right whatever the runner remembers.
- **Stopping.** Only the member who started the game, or an admin, may stop it (`StopGame`). Stopping ends the game and closes its open question.
- **Contributing.** Anyone who can see a trivia channel may contribute a question to its topic, if the server has an admin channel (`SubmitQuestion` raises `NoAdminChannel` otherwise, so no question waits for a review nobody can make). The question stores its server's ID, which decides who may review it.
- **Admins.** Only an admin of the question's server may review it: a member who can see the server's admin channel, or who has Manage Server (`access.is_admin`). The same check lets an admin stop any game in the server.
- **The admin channel** of a server is the first, by ID, of `ADMIN_CHANNEL_IDS` in that server that the bot can see and `@everyone` can't (`access.admin_channel`). One that `@everyone` can see is ignored, so a mistake in its permissions can't make every member an admin.
- **The review card** is shown to the question's contributor, to post it, and to admins; anyone else is told there is no such question (`GetReviewCard`).
- **A review is final.** If two admins review at once, the first wins: `save_review` only changes a question that is still pending, in one `UPDATE`.

A button alone proves nothing: every check runs in the use case.

## Driven Adapters

- Discord adapter (`adapters/driven/discord/`): implements `ChatPlatform` with discord.py. It is kept apart from the event handlers in `adapters/driving/discord/`, even though both use discord.py.
- SQLAlchemy adapter (`adapters/driven/sqlalchemy/`): the write side. `database.py` opens the async engine (SQLite through aiosqlite, with foreign keys and write-ahead logging on), `models.py` is the schema, and one module per write port.
- SQLite adapter (`adapters/driven/sqlite/`): the read side, plain SQL with aiosqlite.

To move to Postgres: point the SQLAlchemy engine at Postgres (the models already compile for it, partial index included), and add a read-side adapter for Postgres with the same SQL. The core does not change.

## Composition Root

`main.py` reads `.env`, opens the database (write side first, because it creates the tables), builds the adapters, passes them to the use cases (`build_use_cases`, which also wraps `SubmitQuestion` in the Discord UI's `PostReviewCards`), and runs the Discord client. It is the only file that knows which adapters are in use. `scripts/seed_questions.py` is a second, smaller composition root, for the operator's seed tool.

## Data Ownership

Discord owns servers, channels, members, roles and permissions. The bot asks Discord each time instead of keeping a copy, which would go out of date. The database stores only what Discord does not know:

- each question, its topic, the server it was contributed in, who contributed it and when, and its review (status, reviewer, when);
- each game: its channel and topic, who started it, when and why it ended, and who stopped it;
- each round: the question a game asked, its number in the game, when it was asked and closed, and who won it;
- each answer: who chose what, whether it was right, and when.

Rows are never deleted.

## Folder Layout

```
bot/
  core/
    domain/            # question.py, game.py (entities, rules), errors.py
    ports/
      driving/
        commands/      # game.py, curation.py
        queries/       # game.py, curation.py (with the read models)
      driven/          # write side, read side, ChatPlatform
    use_cases/         # access.py, shared checks
      commands/        # one folder per command
      queries/         # one folder per query
  adapters/
    driving/
      discord/         # client.py, use_cases.py (DiscordUseCases)
        ui/            # commands.py, game.py, contribute.py, review.py, messages.py, permissions.py
    driven/
      discord/         # ChatPlatform implementation
      sqlalchemy/      # write side: database.py, models.py (schema), repositories
      sqlite/          # read side: trivia_reader.py (plain SQL)
main.py                # composition root
scripts/               # seed_questions.py and questions.json: the starter questions
```

## Database

SQLite. Postgres later, as above.
