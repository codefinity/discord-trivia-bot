# Develop

The dev profile runs the bot with its own settings, in `.env.dev`, and its own database, `bot-dev.db`. It can use the same bot and the same channels as `.env`. You can try changes, debug, and add or delete test data without touching the real database, `bot.db`. The dev profile never reads `.env`, and never opens the database that `.env` uses.

**Run one copy at a time.** With the token in `.env`, the dev profile goes online as the real bot, with another database. Two copies online with the same token would both answer every command. So stop the real bot, on your computer or on the server, before you start the dev profile, and start the real bot again when you're done. While the dev profile runs, members who play get the questions in `bot-dev.db`, and their games and answers are recorded there. To run both at once, give the dev profile a bot of its own, as in [Use a test bot](#use-a-test-bot).

First follow [Install](Install.md) steps 1 to 3, so that uv, the code and the libraries are in place.

## 1. Create the .env.dev file

Copy `.env.example` to `.env.dev`:

```sh
cp .env.example .env.dev               # macOS or Linux
Copy-Item .env.example .env.dev        # Windows PowerShell
```

Then fill in:

| Setting | What to put |
|---|---|
| `DISCORD_TOKEN` | The bot's token: the same as in `.env`, or a test bot's. |
| `TOPIC_CHANNELS` | The trivia channels to try, by topic: the same as in `.env`, or some of them, or a test server's. |
| `ADMIN_CHANNEL_IDS` | The admin channel, where review cards appear: the same as in `.env`, or a private channel of your own to keep test cards out of the admins' way (see [Configure](Configure.md#4-create-the-admin-channel)). |
| `QUESTION_SECONDS` | A short time makes trying a game quicker: `10` is the least. |
| `DATABASE_PATH` | Leave it commented out. The dev profile then uses `bot-dev.db`. Any file will do except the database that `.env` uses. |

For example:

```sh
DISCORD_TOKEN=your-bot-token
TOPIC_CHANNELS=Literature: 123456789012345678; Science: 234567890123456789
ADMIN_CHANNEL_IDS=345678901234567890
QUESTION_SECONDS=10
```

Git ignores `.env.dev`, as it does `.env`, so the token stays on your computer.

The bot and the seed script refuse to use the dev profile if `.env.dev` names the same database as `.env`.

## 2. Add questions to the dev database

```sh
uv run python -m scripts.seed_questions --profile dev
```

- This adds the starter questions in `scripts/questions.json`, 12 each for Philosophy, Literature and Psychology, to `bot-dev.db`. They are added approved, with the bot recorded as their contributor and approver.
- Running it again adds only the questions a topic doesn't have yet.
- The bot can be running or stopped.
- To try your own questions, put them in a file with the same layout and pass it: `uv run python -m scripts.seed_questions --profile dev my-questions.json`.

You can also contribute questions with `/trivia contribute` and approve them in the admin channel, as in step 4.

## 3. Run the bot with the dev profile

Stop the real bot first, if it uses the same token. Then:

```sh
uv run main.py --profile dev
```

Its first log line shows which settings and database it uses:

```
[2026-12-21 09:30:00] [INFO    ] __main__: Settings from .env.dev; database C:\...\discord-trivia-bot\bot-dev.db; questions open for 10 seconds
```

When it is ready, it logs `Playing <topic> trivia in '<name>' in '<server>'` for each trivia channel in `.env.dev`.

In VS Code, open **Run and Debug** (Ctrl+Shift+D), choose **Run bot (dev)** and press **F5**. You can set breakpoints in the code. Debugging always uses `.env.dev`: the project's VS Code settings load it in place of `.env`, which VS Code would otherwise load. [Install](Install.md#run-it-from-vs-code) explains the setup.

A breakpoint pauses the whole bot, game clocks included. Discord gives the bot 3 seconds to answer a command or click, so a click handled while paused at a breakpoint shows "The application did not respond" in Discord. The game itself picks up where it was.

To stop it, press **Ctrl+C** in the terminal, or **Shift+F5** in VS Code. Restart it after you change the code or `.env.dev`. A game running then ends, and its final scores are posted when the bot is back.

## 4. Try it in Discord

- In a trivia channel, type `/trivia start`. The game's card appears, then the first question, with buttons A to D and a countdown. Click a wrong choice: you're told privately, and can't answer again. Have a second account click the right one: the question closes at once and the card shows who won.
- Let a question run without answering: the hint appears halfway through. After 10 questions the top 5 appears.
- To see a game stop by itself, let 20 questions in a row go unanswered: with `QUESTION_SECONDS=10`, it takes about 5 minutes.
- Type `/trivia stop`. Only the member who started the game, or an admin, may stop it; try it with a second account that is neither.
- Type `/trivia contribute`. Fill in **Question** and **Choices**, then click **Submit**. The card turns green, and the review card appears in the admin channel. Click **Approve**: the card turns green, and the question joins the topic's series in the dev database. The real bot never asks it.
- Stop the bot during a game and start it again: the bot posts that game's final scores, with "The game was interrupted".

A second Discord account, in the same server, lets you play against yourself: right-click the server, choose **Invite People**, and join with it.

## Start afresh

To empty the dev database, stop the bot and delete `bot-dev.db` and the files beside it:

```sh
rm -f bot-dev.db bot-dev.db-wal bot-dev.db-shm                # macOS or Linux
Remove-Item bot-dev.db* -ErrorAction SilentlyContinue         # Windows PowerShell
```

This forgets every question, game and answer in the dev database. The real `bot.db` is not touched. The bot creates a new, empty database when it starts; run step 2 again to add the starter questions.

## Use a test bot

To run the dev profile while the real bot runs, for example once it is deployed, give the dev profile a bot of its own in a test server:

1. **Create a test server.** In Discord, click **+** (**Add a Server**) at the bottom of the server list, then **Create My Own**, and give it a name. Create a text or voice channel for each topic you want to try, and a private channel for the admins. You own the server, so you are an admin there.
2. **Create the test bot.** In the [Discord Developer Portal](https://discord.com/developers/applications), create a second application, as in [Configure](Configure.md#1-create-the-bot-in-discord) step 1: copy its Application ID, reset and copy its token, and turn on **Server Members Intent**. Invite it to the test server with the link in [Configure](Configure.md#2-invite-the-bot-to-your-server) step 2, using the test application's ID, and add it to the private admin channel.
3. **Change `.env.dev`.** Put in the test bot's token and the test server's channel IDs.
4. **Add questions**, as in step 2.

A test server also lets you try things you wouldn't do to real members, such as making a trivia channel private to check that members who can't see it can't play there.

## Run the tests

```sh
uv run pytest                              # all of them
uv run pytest tests/test_game.py           # one file
uv run pytest -k "hint"                    # those whose names match
```

The tests need neither `.env` nor `.env.dev`. They connect to nothing, and use temporary databases. The game runner's tests run real games with a question time of a fraction of a second.

## Other profiles

`--profile NAME` reads `.env.NAME`, and uses the database `bot-NAME.db` unless `DATABASE_PATH` says otherwise. So you can have more than one, such as `--profile staging`. Profile names use lowercase letters, digits, `-` and `_`. Every profile must have a database of its own, different from the one `.env` uses.

Without `--profile`, the bot reads `.env`, as on the server.

## Messages

| Message | What to do |
|---|---|
| `There is no .env.dev file for the dev profile. ...` | Do step 1. The file must be in the project folder, beside `main.py`. |
| `.env.dev uses the same database as .env ...` | Remove `DATABASE_PATH` from `.env.dev`. |
| `Trivia channel <ID> in TOPIC_CHANNELS is not a text or voice channel the bot can see` | Check the ID, and that the bot in `.env.dev` is in that channel's server. |
| `Admin channel ...` or `... has no admin channel` | See the admin channel's messages in [Configure](Configure.md#6-check-the-settings). |
| `DISCORD_TOKEN is not set in .env.dev. Set it, or pass --author-id.` (seeding) | The seed script needs the token to record the bot as the questions' author. Set it, or pass `--author-id <your Discord user ID>`. |
| A command shows "The application did not respond", or a copy of the bot logs that an interaction was already acknowledged | Two copies of the bot run with the same token, or the bot is paused at a breakpoint. Stop one, or continue. |
