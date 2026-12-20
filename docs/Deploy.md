# Deploy on Ubuntu 20.04.6 LTS

This guide runs the bot on an Ubuntu 20.04.6 LTS server as a systemd service. The service starts the bot when the server boots, and restarts it if it crashes.

## Before you start

You need:

- The bot set up in Discord, with its token, the trivia channels and the admin channels. See [Configure](Configure.md), steps 1 to 4.
- An Ubuntu 20.04.6 LTS server that you can reach over SSH with a user that can run `sudo`.
- An internet connection from the server. The bot only connects out to Discord, so it needs no open port.

Ubuntu 20.04 comes with Python 3.8, but the bot needs Python 3.14. You will install Python 3.14 with uv, only for the bot's user. Don't install Python with `apt`, and don't change the system's Python.

Run only one copy of the bot with the same token. If the bot is running on your computer, stop it before you start it on the server.

## 1. Install the tools

Install curl and git:

```sh
sudo apt update
sudo apt install -y curl git
```

Install uv into `/usr/local/bin`, so that every user can run it:

```sh
curl -LsSf https://astral.sh/uv/install.sh | sudo env UV_INSTALL_DIR=/usr/local/bin UV_NO_MODIFY_PATH=1 sh
uv --version
```

## 2. Create a user for the bot

```sh
sudo adduser --system --group --home /opt/triviabot triviabot
```

The bot runs as the `triviabot` user, which can't log in. The user's home folder, `/opt/triviabot`, will hold the code, Python and the database.

## 3. Get the code

Open a shell as the bot's user. Run the rest of the commands in steps 3 to 6 in this shell:

```sh
sudo -u triviabot -H bash
cd ~
```

If the code is in a git repository that the server can reach, clone it:

```sh
git clone <repository-url> app
```

Otherwise, copy it from your computer:

1. On your computer, in the project folder, pack the code into an archive. Leave out your `.venv`, your `.env` and `.env.dev` files and your databases:

   ```sh
   tar --exclude=.git --exclude=.venv --exclude=.env --exclude=.env.dev --exclude="*.db*" --exclude=__pycache__ --exclude=.pytest_cache -czf ../triviabot.tar.gz .
   scp ../triviabot.tar.gz <you>@<server>:/tmp/
   ```

   These commands work in PowerShell on Windows 10 and later, as well as on macOS and Linux.

2. On the server, in the bot user's shell, unpack the archive:

   ```sh
   mkdir app
   tar -xzf /tmp/triviabot.tar.gz -C app
   ```

## 4. Install Python and the libraries

```sh
cd ~/app
uv python install
uv sync --frozen --no-dev
```

- `uv python install` reads `.python-version` and installs Python 3.14 under `/opt/triviabot`. It warns that `/opt/triviabot/.local/bin` is not on your PATH. You can ignore the warning, because the bot runs the Python in `.venv` directly.
- `uv sync` creates `.venv` and installs the exact library versions from `uv.lock`, without pytest.

## 5. Create the .env file

```sh
cp .env.example .env
chmod 600 .env
nano .env
```

Fill in `DISCORD_TOKEN`, `TOPIC_CHANNELS` and `ADMIN_CHANNEL_IDS`, and `QUESTION_SECONDS` if you want another time than 30 seconds, as described in [Configure](Configure.md#5-fill-in-the-env-file).

Also set `DATABASE_PATH=/opt/triviabot/bot.db`. This keeps the database outside the `app` folder, so it is safe when you replace the code.

## 6. Add the starter questions and try the bot

Add the starter questions, so that games can start at once:

```sh
.venv/bin/python -m scripts.seed_questions
```

It writes to the database in `DATABASE_PATH`, and prints how many questions it added for each topic. See [Add questions from a file](#add-questions-from-a-file) for more.

Then run the bot:

```sh
.venv/bin/python main.py
```

When the bot logs `Playing <topic> trivia in '<name>' in '<server>'` for each trivia channel, and `Admins review contributions in '<name>' in '<server>'` for each admin channel, type `/trivia start` in a trivia channel in Discord. The bot should post the game's card, then the first question. Type `/trivia stop` to end the game.

Press **Ctrl+C** to stop the bot, then type `exit` to leave the bot user's shell.

## 7. Run the bot as a service

Run this step as your own user, not in the bot user's shell: the bot's user can't use `sudo`. `whoami` should print your own username, not `triviabot`.

Create the service file:

```sh
sudo tee /etc/systemd/system/triviabot.service > /dev/null <<'EOF'
[Unit]
Description=Trivia Discord bot
Wants=network-online.target
After=network-online.target

[Service]
User=triviabot
Group=triviabot
WorkingDirectory=/opt/triviabot/app
ExecStart=/opt/triviabot/app/.venv/bin/python main.py
Restart=on-failure
RestartSec=10
NoNewPrivileges=yes
PrivateTmp=yes
ProtectSystem=full
ProtectHome=yes

[Install]
WantedBy=multi-user.target
EOF
```

Start the service, and set it to start at boot:

```sh
sudo systemctl daemon-reload
sudo systemctl enable --now triviabot
systemctl status triviabot
```

The status should say `active (running)`.

## Everyday tasks

### Read the logs

```sh
journalctl -u triviabot -f          # follow new lines; Ctrl+C to stop
journalctl -u triviabot -b          # everything since the server booted
```

### Restart or stop the bot

Restart the bot after you change `.env`:

```sh
sudo systemctl restart triviabot
sudo systemctl stop triviabot
```

A restart ends the games that are running. When the bot is back, it posts their final scores in their channels, and members can start new games. While the bot is stopped, `/trivia` and the buttons don't answer.

### Update the bot

Open a shell as the bot's user, and get the new code:

```sh
sudo -u triviabot -H bash
cd ~/app
git pull
```

If you copied the code instead, unpack the new archive over the old files with `tar -xzf /tmp/triviabot.tar.gz -C ~/app`.

Then, still in the bot user's shell, install any new libraries, leave the shell and restart the service:

```sh
uv sync --frozen --no-dev
exit
sudo systemctl restart triviabot
```

### Add questions from a file

The seed script adds the questions of a file to the database, already approved. Run it as the bot's user, in the `app` folder:

```sh
sudo -u triviabot -H bash
cd ~/app
.venv/bin/python -m scripts.seed_questions                  # the starter questions, scripts/questions.json
.venv/bin/python -m scripts.seed_questions my-questions.json
exit
```

- It reads `~/app/.env`, like the bot. So it writes to the database in `DATABASE_PATH` (`/opt/triviabot/bot.db`), and uses `DISCORD_TOKEN` to ask Discord who the bot is. The bot itself is recorded as the questions' contributor and approver.
- Run it as the bot's user. If it created `bot.db` as another user, the service couldn't write to it.
- The bot can keep running. Games ask the new questions when their turn in the series comes.
- Running it again adds only the questions whose text their topic doesn't have yet.
- Your own file has the layout of `scripts/questions.json`: a list of topics, each with its questions. Each question has its `question`, four `choices`, the letter of the correct one in `answer` (A to D), and a `hint`. The script checks every question before it adds any, and says what is wrong and where.
- A topic matches the topic in `TOPIC_CHANNELS` whatever its case. The script tells you if no channel plays a topic of the file yet.

### Back up the database

`sqlite3` can copy the database safely while the bot is running:

```sh
sudo apt install -y sqlite3
sudo -u triviabot sqlite3 /opt/triviabot/bot.db ".backup '/opt/triviabot/bot-backup.db'"
```

Copy `bot-backup.db` somewhere off the server. Don't copy `bot.db` by itself while the bot runs: recent changes may still be in `bot.db-wal`.

## Troubleshooting

| Problem | Cause and fix |
|---|---|
| `systemctl status` shows the service restarting again and again | The bot stops at start-up when a setting is wrong. Find the reason with `journalctl -u triviabot -n 50`, then see [Check the settings](Configure.md#6-check-the-settings). |
| `systemctl status` shows `status=200/CHDIR` | The service can't enter its `WorkingDirectory`. The code must be in `/opt/triviabot/app`, as in step 3: the service file's `ProtectHome=yes` hides `/home` from the service. |
| `systemctl status` shows `status=203/EXEC` | The service can't run `.venv/bin/python`. Usually `uv python install` and `uv sync` were run as another user. Delete `.venv` and repeat step 4 in the bot user's shell. |
| The log says `Turn on the Server Members Intent` | Turn it on in the Developer Portal (Configure, step 1.5), then restart the service. |
| The log says `is not a text or voice channel the bot can see` | One of the IDs in `TOPIC_CHANNELS` is wrong, or is for a thread, forum, stage channel or category, or the bot isn't in that server. |
| `/trivia` doesn't appear in Discord | The bot was invited without the `applications.commands` scope. Open the invite link from Configure, step 2, again. Then restart your Discord app. |
| `/trivia start` says there are no approved questions | The channel's topic has none yet. Add the starter questions ([Add questions from a file](#add-questions-from-a-file)); check that the topic's name in `TOPIC_CHANNELS` matches the one in the file. Or contribute and approve one. |
| `/trivia start` says the bot can't post questions in this channel | Allow the permissions it names for the bot in that channel (**Edit Channel > Permissions**): View Channels, Send Messages and Embed Links, and Connect in a voice channel. |
| No review card in the admin channel after a contribution | The log says why when the bot starts (see the admin channel's messages in [Configure](Configure.md#6-check-the-settings)): usually the bot wasn't added to the private channel, or `@everyone` can see it. |
| Submit says the server has no admin channel | Create one and add it to `ADMIN_CHANNEL_IDS` ([Configure](Configure.md#4-create-the-admin-channel)), then restart the service. |
| A game ended with "The game was interrupted" | The bot restarted during the game, or lost its permissions in the channel. The log says which. Start a new game with `/trivia start`. |
| `sudo` asks for the password for `triviabot` | You are still in the bot user's shell. Type `exit`, and run the command again as your own user. |
| `uv: command not found` | uv isn't in `/usr/local/bin`. Repeat step 1. |
