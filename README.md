# Trivia bot for Discord

This Discord bot plays multiple-choice trivia in your server's channels. Each trivia channel has a topic, such as #literature or #science, and asks only that topic's questions. A trivia channel can be a text channel, or a voice channel, whose text chat then holds the game. Members type `/trivia start`, and the bot asks one question after another, each with four choices. The first member to click the right one wins the point. Members contribute new questions with `/trivia contribute`, and the server's admins approve them before any game asks them.

## How it works

1. In a trivia channel, a member types **`/trivia start`**. The bot posts a card announcing the game, and the first question comes a few seconds later.
2. Each question shows four choices and four buttons, **A**, **B**, **C** and **D**, with a countdown. It stays open for 30 seconds, or for the time set in `QUESTION_SECONDS`.
3. Every member who can see the channel can play, with **one try per question**. Each is told privately whether they were right. The **first correct answer wins the point**, and closes the question at once.
4. Halfway through, if nobody has got it yet, the bot adds a **hint** to the question.
5. When the question closes, the card shows the answer and who won the point. After every **10 questions**, the bot posts the **top 5** players.
6. The game goes on until a member types **`/trivia stop`** (the member who started it, or an admin), or until **nobody answers 20 questions in a row**. The bot then posts the final scores.

Questions come **in series**, in the order they were added, never at random. After the last one, the series starts again from the beginning. Each channel keeps its place in the series from one game to the next.

A topic can have several channels, in one server or in several. They share the topic's questions, and each runs its own games.

## Contributing and approving questions

1. In a trivia channel, a member types **`/trivia contribute`**. A card appears in the chat, only for them, with **Question**, **Choices**, **Submit** and **Discard**. **Question** opens a pop-up form for the question and its hint; **Choices** opens one for the four choices and the correct one. **Submit** sends it for review.
2. A **review card** appears in the server's **admin channel**, a private channel that only the admins see. It shows the question, its choices with the correct one marked, its hint and who contributed it, with **Approve** and **Reject** buttons.
3. An admin clicks **Approve**, and the question joins its topic's series: every channel of the topic will ask it. **Reject** means it is never asked. The card then says who reviewed it.

The admins are the members who can see the admin channel, and the members with the **Manage Server** permission. The server's owners choose them with the channel's permissions.

## Limitations

- A game lives in the bot's memory. If the bot restarts during a game, that game ends, and the bot posts its final scores when it is back.
- Scores count per game: there is no all-time leaderboard.
- A review is final: an approved question can't be withdrawn or edited, and a rejected one can't be approved later.
- A contributor isn't told when their question is approved or rejected.
- A server without an admin channel takes no contributions.
- The `/trivia contribute` draft lives only in its card: it is lost if the member dismisses the card before submitting. A pop-up form must be sent within an hour of opening it, and before the bot restarts.

## What the bot stores

The bot keeps a small SQLite database with four tables: the questions and their review, the games, the questions each game asked and who won each, and each member's answers. It stores Discord user, server and channel IDs, never names, messages or tokens.

## Getting started

1. [Configure](docs/Configure.md): create the bot in Discord, invite it to your server, choose the trivia channels and their topics, create the admin channel and fill in the `.env` file.
2. [Install](docs/Install.md): install the bot on your own computer, add the starter questions and run it there.
3. [Deploy](docs/Deploy.md): run the bot as a service on an Ubuntu 20.04.6 LTS server.

## Development

The project uses [uv](https://docs.astral.sh/uv/) and Python 3.14.

```sh
uv sync                                          # install Python 3.14 if needed, and the dependencies
uv run pytest                                    # run the tests (they don't connect to Discord)
uv run python -m scripts.seed_questions          # add the starter questions (needs a .env file)
uv run main.py                                   # run the bot (needs a .env file)
uv run main.py --profile dev                     # run with .env.dev and its own database, bot-dev.db
```

[Develop](docs/Develop.md) sets up the dev profile: the bot with its own settings and its own database, so you can try changes and test data without touching the real database.

These documents describe the design:

- [Features](docs/Features.md): what the bot does, the choices made, and the questions still open.
- [Architecture](docs/Architecture.md): the hexagonal design with CQRS that the code follows.
- [Technology](docs/Technology.md): the libraries and tools used.
