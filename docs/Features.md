# Features of the bot

## The request

1. The bot is invoked by typing the command `/trivia`.
2. Trivia on multiple topics.
3. Multiple-choice questions, each with 4 choices.
4. Each question is displayed for X seconds, and X is configurable.
5. If none of the players can answer the question, one hint is provided.
6. Topic-specific channels: a Literature channel shows only Literature trivia. A topic can have several channels.
7. Several players play at once. Whoever answers correctly wins the point.
8. The top 5 players' scores are shown after every 10 questions.
9. Questions are shown in series, not at random. After the last one, the series starts again from the beginning.
10. Members can contribute questions. The notification goes to the admin, in the admin's channel, and the admin reviews and accepts them.
11. Commands: `/start`, `/stop` and `/contribute` (written `/contrubute` in the request).
12. If nobody answers 20 questions in a row, the quiz stops.

Architecture: follow `discord-knowledge-bot`. CQRS: SQLAlchemy for the write side, plain SQL for the read side.

## How each feature is built

### 1 and 11. The /trivia command

`/trivia` is one command with three subcommands: **`/trivia start`**, **`/trivia stop`** and **`/trivia contribute`**. Discord lists all three as soon as a member types `/trivia`. Each works only in a trivia channel. In any other channel, the bot answers privately that this isn't a trivia channel.

Every reply to a command is private (ephemeral): only the member who used it sees it. The game itself (the questions, the answers, the scores) is public, in the channel.

### 2 and 6. Topics and their channels

The topics and their channels are listed in `.env`, in `TOPIC_CHANNELS`:

```
TOPIC_CHANNELS=Literature: 111111111111111111, 222222222222222222; Science: 333333333333333333
```

- A trivia channel is a text channel, or a voice channel, whose built-in text chat then holds the game. So members can play while they talk in the voice channel. Threads, forums, stage channels and categories can't be trivia channels.
- A channel has exactly one topic, and asks only that topic's questions.
- A topic can have any number of channels, in one server or in several.
- All the channels of a topic share its questions: a question contributed in one Literature channel is asked in every Literature channel, in every server, once approved.
- Each channel runs its own game, independently of the others. Two Literature channels can play at the same time.
- A topic name is 1 to 50 characters. Two spellings that differ only in case, such as `Literature` and `literature`, are refused, because questions are stored under the topic's name as written.

### 3. Multiple choice, with 4 choices

Every question has a text (1 to 1000 characters), four choices (each 1 to 100 characters, all different, ignoring case), exactly one correct choice, and a hint (1 to 200 characters, on one line). A question without a hint can't be saved, so feature 5 always has one to show.

The question card shows the text and the four choices, marked 🇦 🇧 🇨 🇩, with four buttons, **A**, **B**, **C** and **D**, under it.

### 4. How long each question stays open

`QUESTION_SECONDS` in `.env` sets how long each question stays open: from 10 to 600 seconds. The default is 30. The card shows a live countdown ("Time's up in 25 seconds"), which Discord keeps up to date on each player's screen.

A question closes when its time is up, or as soon as someone answers it correctly. The card then shows the answer, and after a short pause (5 seconds, to read it) the next question comes.

### 5. The hint

Halfway through a question's time (after 15 seconds, with the default 30), if nobody has got it right yet, the bot adds the question's hint to the card, for everyone. It doesn't matter whether players answered wrongly or not at all. A question gets one hint, never more.

The hint is written by whoever contributed the question, with it.

### 7. Players and points

- Anyone who can see a trivia channel can play there. There's nothing to join: a member plays by clicking a button.
- Each member gets **one try per question**. After a wrong answer, they can't answer that question again.
- The **first correct answer wins the point**, and closes the question at once. The card then says who won.
- Each member is told privately how their answer went: "✅ Correct! You win the point.", "❌ Sorry, that's not it. You can't answer this question again.", or, when someone else was a fraction of a second faster, "✅ Correct, but @name was faster." The other players don't see it, so the answer stays hidden until the question closes.
- When two members click at the same moment, the database decides: only one of them wins the point.

### 8. The top 5

After every 10th question of a game (10, 20, 30, ...), the bot posts the **top 5**: "🏆 Top 5 after 10 questions", with medals for the first three. When the game ends, it posts the final scores, the top 5 again, and why the game ended.

- Scores count per game. A new game starts everyone at zero.
- Players with the same score are ranked by who reached it first.

### 9. Questions in series

Each channel asks its topic's approved questions in the order they were added: the seeded questions in the order of their file, then the contributions in the order they were submitted. After the last one, it starts again from the first.

- The series continues across games: the next game in a channel picks up after the last question the channel asked, instead of starting from the first again. So players don't get the same questions every game.
- A newly approved question takes its place in that order, usually at the end. A question approved long after it was submitted, once the channel has passed its place, comes when the series starts again.
- Each channel keeps its own place in the series, even channels of the same topic.

### 10. Contributing a question, and its review

- **`/trivia contribute`** in a trivia channel shows a **card in the chat**, which only the member sees, with four buttons: **Question**, **Choices**, **Submit** and **Discard**. The question is for that channel's topic.
- **Question** opens a pop-up form, "Write the question", with two boxes: the **Question** (1 to 1000 characters, line breaks allowed) and the **Hint** (1 to 200 characters, on one line).
- **Choices** opens a pop-up form, "Write the choices", with four boxes, **Choice A** to **Choice D** (1 to 100 characters each), and a menu to pick the **Correct answer**.
- Discord allows at most five boxes in a pop-up form, so the question needs two forms. Each opens with what the card already shows, so the member can change it. When they send a form, the card shows the question as written so far, and what is still to write. Nothing is saved yet.
- **Submit**, once everything is written, saves the question as **pending**. The card turns green: "Thanks! Your question was sent for review. Once an admin approves it, it joins the Literature questions." A second click doesn't submit it twice. If the bot refuses the question (for example, two choices are the same), it says why, and the card keeps it, to fix and submit again.
- **Discard** throws the draft away.
- The draft lives only in the card. It is lost if the member dismisses the card, or their Discord app reloads, before they submit it. A form must be sent within an hour of opening it, and before the bot restarts; the card keeps the draft either way.
- **The review card** then appears in the **admin channel** of the server: a text channel only the admins can see, named in `.env` (`ADMIN_CHANNEL_IDS`, one per server). It says "A new Literature question is waiting for review", and shows the question, its four choices with the correct one marked ✅, its hint and who contributed it, with **Approve** and **Reject** buttons. It notifies nobody by name; Discord shows the channel as unread to the admins.
- **Admins** are the members who can see the admin channel, and the members with **Manage Server** (or Administrator). The server's owners choose them with the channel's permissions.
- **Approve** adds the question to its topic's series: every channel of that topic will ask it. **Reject** means it is never asked. The card then turns green or red, says who reviewed it, and loses its buttons. A review is final. If two admins click at once, the first one counts, and the other is told it was already reviewed.
- Only an admin of the server the question was contributed in can review it.
- **Safety**: an admin channel that `@everyone` can see is ignored, because its permissions would make every member an admin. The bot logs this when it starts.
- **A server without an admin channel** can't take contributions: `/trivia contribute` works, but Submit is refused with "This server has no admin channel to review questions, so contributions are closed for now." Otherwise its questions would wait for a review nobody can make.

### 12. Stopping after 20 unanswered questions

If **20 questions in a row** get no answer at all (not a single click), the bot stops the game: "Nobody answered 20 questions in a row, so the game stopped." It then posts the final scores.

- A question that someone answered, even wrongly, resets the count.
- The count is per game.

### Starting and stopping a game

- **`/trivia start`** starts a game in the channel. Anyone who can see the channel may start one. The bot posts a card saying who started it and how the game works, and the first question comes 5 seconds later.
- A channel runs one game at a time. `/trivia start` while a game is running is refused: "A game is already running in this channel."
- If the topic has no approved question yet, `/trivia start` is refused, and suggests `/trivia contribute`.
- If the bot can't post in the channel (it lacks View Channels, Send Messages or Embed Links there, or, in a voice channel, Connect), `/trivia start` is refused, with the permissions to give it.
- **`/trivia stop`** stops the game at once: the open question shows its answer, and the bot posts the final scores. Only the member who started the game, or an admin (see feature 10), may stop it.
- A game runs until it is stopped, or until nobody answers 20 questions in a row. It never runs out of questions, because the series starts again from the beginning.
- **If the bot restarts** during a game, that game ends. When the bot is back, it posts the final scores in the channel, with "The game was interrupted". Anyone can then start a new game. Clicks on the old question's buttons are answered with "This question is over."

### Starter questions

`scripts/questions.json` holds 12 questions each for the three topics in `TOPIC_CHANNELS`: Philosophy, Literature and Psychology. `scripts/seed_questions.py` adds them to the database, already approved, so games can start at once. The questions of a topic go to every channel of that topic. They are recorded as contributed and approved by the bot itself. See [Install](Install.md#5-add-the-starter-questions).

## Choices made without asking (please confirm)

These were not settled by the request. Each has a sensible default; tell us if you want another.

- **`/trivia` and `/start`, `/stop`, `/contribute`.** The request asks both for `/trivia` and for three commands. They are built as one command with subcommands: `/trivia start`, `/trivia stop`, `/trivia contribute`. Alternative: four separate commands, `/trivia` (which would start a game, like `/start`), `/start`, `/stop` and `/contribute`.
- **When the hint appears**: halfway through the question's time, if nobody has got it right yet, for everyone. Alternatives: after the first wrong answer; or a **Hint** button players can click (but then one player's click would show it to everyone).
- **"Whoever answers correctly wins the point"**: the first correct answer wins, and each member has one try per question. Alternatives: every correct answer within the time scores a point; or more points for faster answers.
- **"Nobody answers"** means no clicks at all. A question answered only wrongly resets the count of 20. Alternative: count the questions nobody got right, which would also stop a game where players keep guessing wrongly.
- **Scores count per game**, from zero at each `/trivia start`. Alternative: a running total per channel or per server, across games.
- **Ties** in the top 5 are ranked by who reached the score first.
- **The series continues across games** in each channel, and each channel has its own place in it. Alternatives: every game starts from the first question; or one place shared by all the channels of a topic.
- **Questions are shared by all the channels of a topic, in every server.** Alternative: each server keeps its own questions for each topic.
- **Who may stop a game**: the member who started it, or an admin. Alternative: anyone who can see the channel.
- **Who is an admin** (your "Admin on his channel"): the members who can see the server's admin channel, as listed in `ADMIN_CHANNEL_IDS`, plus the members with Manage Server, so the server's owners are never locked out. One admin channel per server; if there are more, the bot uses the one with the lowest ID and logs the others. Alternative: a direct message to named admins.
- **A server without an admin channel takes no contributions** (Submit is refused). Alternative: save them anyway, to review later once an admin channel exists.
- **No REST API.** The reference project has one, but this request doesn't ask for it. Contributions and reviews happen in Discord only.
- **A game ends when the bot restarts**, and the channel is told. Alternative: resume it, from the next question.
- **The pause between questions** is 5 seconds, set in code (`BREAK_SECONDS` in `bot/adapters/driving/discord/ui/game.py`). Alternative: a setting in `.env`.
- **Reject** asks for no reason, and the contributor isn't told the outcome (see the open questions).

## Open questions

- Should approved questions be editable or withdrawable, for example to fix a mistake in a choice?
- Should a contributor be told (for example by direct message) when their question is approved or rejected?
- Should there be scores that last beyond one game, such as an all-time leaderboard per server?
- Should a game have a fixed length (for example 30 questions), instead of running until it is stopped?
