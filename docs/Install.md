# Install

This guide installs the bot on your own computer and runs it there, to try it out or to work on it. To keep the bot running day and night on a server, follow [Deploy](Deploy.md) instead.

## What you need

- A computer running Windows, macOS or Linux, with an internet connection.
- The bot set up in Discord, as described in [Configure](Configure.md), steps 1 to 4.
- [uv](https://docs.astral.sh/uv/), which installs Python 3.14 and the bot's libraries. You don't need to install Python yourself.

## 1. Install uv

On Windows, in PowerShell:

```powershell
powershell -ExecutionPolicy ByPass -c "irm https://astral.sh/uv/install.ps1 | iex"
```

On macOS or Linux:

```sh
curl -LsSf https://astral.sh/uv/install.sh | sh
```

Open a new terminal, then check that uv works:

```sh
uv --version
```

## 2. Get the code

Clone the repository, or copy the project folder to your computer, and open a terminal in that folder:

```sh
git clone <repository-url> discord-trivia-bot
cd discord-trivia-bot
```

## 3. Install Python and the libraries

```sh
uv sync
```

This command:

- downloads Python 3.14 if your computer doesn't have it;
- creates a `.venv` folder in the project;
- installs discord.py, SQLAlchemy, aiosqlite, python-dotenv, and pytest into that folder.

To install only what the bot needs to run, without pytest, use `uv sync --no-dev`.

## 4. Create the .env file

Copy `.env.example` to `.env`:

```sh
cp .env.example .env               # macOS or Linux
Copy-Item .env.example .env        # Windows PowerShell
```

Then fill in the values, as described in [Configure](Configure.md#5-fill-in-the-env-file).

## 5. Add the starter questions

A game needs at least one approved question for its channel's topic. `scripts/questions.json` holds 12 questions each for **Philosophy**, **Literature** and **Psychology**. To add them to the database, already approved:

```sh
uv run python -m scripts.seed_questions
```

It prints what it did:

```
Database: C:\...\discord-trivia-bot\bot.db
Philosophy: added 12, skipped 0 already there
Literature: added 12, skipped 0 already there
Psychology: added 12, skipped 0 already there
```

If a topic of the file isn't in `TOPIC_CHANNELS`, it also prints `Note: no channel in TOPIC_CHANNELS plays '<topic>' yet; its questions wait until one does.`

- A topic in the file matches the topic in `TOPIC_CHANNELS` whatever its case, and takes the spelling written there. A topic no channel plays is added anyway, with a note; its questions are asked once you add a channel for it.
- The script asks Discord who the bot is, with `DISCORD_TOKEN`, and records the bot as the questions' contributor and approver. It doesn't go online. Without a token, pass a Discord user ID instead: `--author-id <user ID>`.
- Running it again adds only the questions whose text their topic doesn't have yet, so you can add more to the file later. You can also use a file of your own, with the same layout: `uv run python -m scripts.seed_questions my-questions.json`.
- Games ask a topic's questions in the order they were added, so the order in the file is the order players see them in.

You can also skip this step and contribute questions with `/trivia contribute` once the bot runs. Each must then be approved in the admin channel before a game can ask it.

## 6. Run the bot

```sh
uv run main.py
```

The bot logs its progress in the terminal. Its first line shows which settings and database it uses, and how long questions stay open. When it is ready, it logs `Playing <topic> trivia in '<name>' in '<server>'` for each trivia channel, and `Admins review contributions in '<name>' in '<server>'` for each admin channel.

To check that it works:

1. In a trivia channel, type `/trivia start`. The bot answers, only to you, "Game on! The first question is coming up.", and posts the game's card in the channel. Five seconds later the first question appears, with buttons A to D and a countdown.
2. Click a button. The bot tells you, only you, whether you were right. A right answer closes the question at once, and the card shows that you won the point. Wait for a question without answering: the hint appears halfway through.
3. Type `/trivia stop`. The open question shows its answer, and the bot posts the final scores.
4. Type `/trivia contribute`. On the card, click **Question** and fill in the form, then **Choices** and fill in that one, then **Submit**. Its review card appears in the admin channel: click **Approve**. To approve, you must be an admin: able to see the admin channel, or with Manage Server in that server. The question joins the topic's series.

The bot creates its database, `bot.db`, in the project folder, unless `DATABASE_PATH` says otherwise.

To stop the bot, press **Ctrl+C**. A game running then ends; when the bot starts again, it posts that game's final scores in its channel.

Run only one copy of the bot with the same token. Two copies would both answer every command, and both run the games. So stop the copy on your computer before you start one on a server. To try changes without touching the real database, use the dev profile, as in [Develop](Develop.md).

### Run it from VS Code

You can also run the bot in VS Code's debugger, to stop at breakpoints. The debugger always uses the dev profile: the settings in `.env.dev` and the database `bot-dev.db`, never `.env` and `bot.db`. So first create `.env.dev`, as in [Develop](Develop.md#1-create-the-envdev-file).

1. Install the **Python** extension (it adds the Python Debugger).
2. Run `uv sync` once, so that the `.venv` folder exists.
3. Open **Run and Debug** (Ctrl+Shift+D), choose **Run bot (dev)**, and press **F5**.

The bot runs with the Python in `.venv`, in the project folder, as `uv run main.py --profile dev` would. To stop it, press **Shift+F5**. **Run tests** runs pytest in the debugger the same way. To run the real bot, with `.env`, use `uv run main.py` in a terminal.

VS Code's Python debugger puts the variables of an env file into the program's environment, and environment variables win over the bot's settings file. By default that file is `.env`, so the project's `.vscode/launch.json` and `.vscode/settings.json` name `.env.dev` instead (`envFile` and `python.envFile`). Keep them that way, or the debugger would give the dev profile the values in `.env`.

## Run the tests

```sh
uv run pytest
```

The tests don't connect to Discord and don't need a `.env` file. The database tests use temporary SQLite files.

## Update the bot

Get the new code, then install any new libraries and start the bot again:

```sh
git pull
uv sync
uv run main.py
```

The bot adds any new table to an existing database when it starts. It doesn't change tables that already exist.
