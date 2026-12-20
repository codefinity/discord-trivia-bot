# Configure

This guide covers everything the bot needs before it can run. You create the bot in Discord, invite it to your server, choose the trivia channels and their topics, create a channel for the admins, and fill in the `.env` file. Then follow [Install](Install.md) to run the bot on your computer, or [Deploy](Deploy.md) to run it on a server.

## 1. Create the bot in Discord

1. Open the [Discord Developer Portal](https://discord.com/developers/applications) and sign in.
2. Click **New Application** and give it a name. Members will see this name on the bot. Click **Create**.
3. On the **General Information** page, copy the **Application ID**. You need it for the invite link in step 2.
4. On the **Bot** page, click **Reset Token** and copy the token. This is your `DISCORD_TOKEN`.
   - Discord shows the token only once. If you lose it, reset it again. The old token then stops working.
   - Anyone who has the token can control the bot, so keep it private. Never commit it to git; the project's `.gitignore` already excludes `.env`.
5. On the same page, under **Privileged Gateway Intents**, turn on **Server Members Intent** and click **Save Changes**. The bot checks, at every click on an answer, that the member can still see the channel; this intent keeps Discord's list of members up to date in the bot, so it doesn't have to ask Discord each time. Leave the other two intents off.

## 2. Invite the bot to your server

You need the **Manage Server** permission on the server.

Open this link, with your Application ID in place of `APPLICATION_ID`:

```
https://discord.com/oauth2/authorize?client_id=APPLICATION_ID&scope=bot+applications.commands&permissions=1068032
```

Choose your server and click **Authorize**. If you will have trivia channels in several servers, open the link once for each server.

The link asks for four permissions (the number 1068032 at its end) and the `applications.commands` scope, which lets the bot add `/trivia`:

- **View Channels**, to work in the trivia channels.
- **Send Messages** and **Embed Links**, to post the game's cards in the trivia channels (the questions, the answers and the scores), and the review cards in the admin channel (step 4).
- **Connect**, for trivia in a voice channel's text chat: Discord lets no one post there who can't connect to the voice channel. The bot never joins the voice call. If all your trivia channels are text channels, you can leave Connect out (the link with `permissions=19456`).

The bot needs nothing more: everything else it shows is an answer to a member's own command or click, and it edits only its own messages. Don't give it **Administrator**. It doesn't need the **Message Content Intent** either: it never reads members' messages.

If a trivia channel limits who can post or connect, allow those permissions for the bot there (**Edit Channel > Permissions**). To keep a text channel for the game only, turn off **Send Messages** for `@everyone` in it, and leave it on for the bot. Members can still use `/trivia` and click the buttons.

If you invited the bot with an older link, without Connect, it usually has Connect anyway: `@everyone` has it by default. The bot logs it at start-up if it lacks Connect in a voice channel (step 6); open the link above again and click **Authorize** to add it.

## 3. Choose the trivia channels and their topics

A trivia channel plays one topic. It can be a **text channel**, such as #literature, or a **voice channel**, such as "Literature: 1": the game is then played in the voice channel's text chat, which members open with the chat icon beside the channel's name. A topic can have several channels, of either kind. Threads, forums, stage channels and categories can't be trivia channels.

1. In Discord, open **User Settings > Advanced** and turn on **Developer Mode**.
2. Right-click each trivia channel and choose **Copy Channel ID**.
3. Write them down by topic, as in `Literature: <ID>, <ID>; Science: <ID>`. This is your `TOPIC_CHANNELS` (step 5).

A topic's name is what players see on the cards, such as "Question 3 · Literature". The channels of a topic share its questions, even in different servers. The starter questions (see [Install](Install.md#5-add-the-starter-questions)) are for three topics: **Philosophy**, **Literature** and **Psychology**. Use these names, in any case, to play them. Check their spelling: questions are stored under the topic's name, so a channel listed under a misspelt topic finds none of them.

Who can play in a channel, start a game there and contribute questions to its topic follows Discord's own permissions: anyone who can see the channel.

## 4. Create the admin channel

When a member contributes a question with `/trivia contribute`, its review card appears in the admin channel of the server, with **Approve** and **Reject** buttons. **Whoever can see this channel is an admin**: they may approve or reject the server's contributions, and stop any game in the server. Members with **Manage Server** are admins too.

1. Create a text channel for the review, such as #trivia-review, and turn on **Private Channel**. When Discord asks whom to add, add your admins' role and the bot (its role has the bot's name).
2. Check that the bot has **View Channels**, **Send Messages** and **Embed Links** there (**Edit Channel > Permissions**). The invite in step 2 gives them for the whole server, but a private channel stays hidden from the bot until you add it.
3. Right-click the channel and choose **Copy Channel ID**. This is your `ADMIN_CHANNEL_IDS`. If you have trivia channels in several servers, create one admin channel in each, and list them all.

To make someone an admin, give them a role that can see the channel. Keep the channel hidden from `@everyone`: the bot ignores an admin channel that `@everyone` can see, and logs why, because every member would be an admin. It checks only `@everyone`: if a role that every member has, such as a "Member" role, can see the channel, all those members are admins.

**Without an admin channel, a server takes no contributions**: `/trivia contribute` shows its card, but Submit says the server has no admin channel. Games still work.

## 5. Fill in the .env file

The bot reads its settings from a file named `.env` in the bot's folder, beside `main.py`. Copy `.env.example` to `.env` and fill in the values:

| Setting | Required | What it is |
|---|---|---|
| `DISCORD_TOKEN` | Yes | The token from step 1. |
| `TOPIC_CHANNELS` | Yes | The trivia channels from step 3, grouped by topic: each topic, a colon, and the IDs of its channels separated by commas. Separate the topics with semicolons. |
| `ADMIN_CHANNEL_IDS` | No | The admin channels' IDs from step 4, one per server, separated by commas. Without one, a server takes no contributions. |
| `QUESTION_SECONDS` | No | How many seconds each question stays open, from 10 to 600. The hint appears halfway through. The default is `30`. |
| `DATABASE_PATH` | No | Where the bot keeps its SQLite database file. The default is `bot.db` in the folder the bot is started from. The bot creates the file, but the folder must already exist. SQLite also keeps two files beside it while the bot runs, ending in `-wal` and `-shm`. |

For example:

```sh
DISCORD_TOKEN=your-bot-token
TOPIC_CHANNELS=Literature: 123456789012345678, 234567890123456789; Science: 345678901234567890
ADMIN_CHANNEL_IDS=456789012345678901
QUESTION_SECONDS=20
DATABASE_PATH=/opt/triviabot/bot.db
```

- A channel can be in one topic only, and can't also be an admin channel.
- A topic may be listed twice; its channels add up. But two spellings of a topic that differ only in case, such as `Literature` and `literature`, are refused: the questions are stored under the topic's name as written. Don't rename a topic once it has questions, or its channels won't find them.
- Keep `.env` private, because it holds the token. On Linux, run `chmod 600 .env`.
- If a setting is also set as an environment variable, the environment variable wins over `.env`.
- Restart the bot after you change `.env`.
- To try changes with settings and a database of their own, in `.env.dev`, see [Develop](Develop.md).

## 6. Check the settings

When the bot starts, it checks the settings and stops if one is wrong:

| Message | What to do |
|---|---|
| `DISCORD_TOKEN is not set. Add the bot's token to the .env file.` | Add the token. Check that the file is named `.env` and is in the bot's folder, beside `main.py`. |
| `TOPIC_CHANNELS is not right: <what is wrong>. Write each topic, a colon, ...` | Fix `TOPIC_CHANNELS` as the message says: each topic, a colon, its channel IDs separated by commas, and semicolons between the topics. |
| `ADMIN_CHANNEL_IDS must list the numeric IDs of the admin text channels, ...` | Paste the channel IDs only, separated by commas, or leave it empty. |
| `Channel <ID> is in both TOPIC_CHANNELS and ADMIN_CHANNEL_IDS. ...` | The admin channel must be another channel, one only admins can see. |
| `QUESTION_SECONDS must be a whole number of seconds from 10 to 600, ...` | Fix `QUESTION_SECONDS`, or remove it for 30 seconds. |
| `Discord refused the token in DISCORD_TOKEN. ...` | The token is wrong, or it was reset. Copy a new one from the **Bot** page. |
| `Turn on the Server Members Intent ...` | Do step 1.5, then start the bot again. |

Once the bot is connected, it logs one of these for each trivia channel:

- `Playing <topic> trivia in '<name>' in '<server>'`: that channel is set up.
- `Trivia channel <ID> in TOPIC_CHANNELS is not a text or voice channel the bot can see`: the ID is for a thread, forum, stage channel or category, or for a channel in a server the bot isn't in. The other channels still work.
- `Can't play <topic> trivia: the bot lacks <permissions> in channel <ID> ...`: allow those permissions for the bot in that channel, as in step 2. In a voice channel, they include **Connect**. Until then, `/trivia start` there says which permissions are missing.

Then it logs one of these for the admin channels:

- `Admins review contributions in '<name>' in '<server>'`: that admin channel is set up.
- `Admin channel <ID> in ADMIN_CHANNEL_IDS is not a text or voice channel the bot can see`: the ID is wrong, or the bot wasn't added to the private channel (step 4.1).
- `Admin channel '<name>' in '<server>' is visible to @everyone, so the bot ignores it`: hide it from `@everyone` (**Edit Channel > Permissions**). The bot checks again at each contribution and review, so this takes effect without a restart.
- `The bot can't post review cards: the bot lacks <permissions> in channel <ID> ('<name>') in '<server>'`: add the bot's role to that channel with those permissions (**Edit Channel > Permissions**, step 4.2). If the name is `___hidden___`, the bot wasn't added to the private channel at all: Discord tells it the channel exists, but not its name. Until then, each contribution is saved but logs `Question <ID> has no review card`.
- `'<server>' has more than one admin channel`: the bot uses the one with the lowest ID. Remove the others from `ADMIN_CHANNEL_IDS`.
- `'<server>' has no admin channel`: a server with trivia channels has none in `ADMIN_CHANNEL_IDS`, so it takes no contributions.

`/trivia` can take a minute to appear in Discord the first time. If it doesn't, restart your Discord app (Ctrl+R on a computer).

## Fixed settings

These are set in code, not in `.env`:

- In `bot/core/domain/game.py`: the top 5 (`LEADERBOARD_SIZE`) after every 10 questions (`LEADERBOARD_EVERY`), and the end of a game after 20 unanswered questions in a row (`MAX_UNANSWERED_IN_A_ROW`).
- In `bot/core/domain/question.py`: the longest question (1000 characters), choice (100), hint (200) and topic name (50).
- In `bot/adapters/driving/discord/ui/game.py`: the 5-second pause after the start and after each question (`BREAK_SECONDS`).
