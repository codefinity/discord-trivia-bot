# Technologies

## Language
Python 3.14 (pinned in .python-version)

## Package and environment manager
uv

## Libraries
- discord.py: receives commands and button clicks from Discord, posts and edits the game's cards, and reads channels, members and their permissions
- SQLAlchemy (async ORM): the write side of the database
- aiosqlite: async access to SQLite, for SQLAlchemy and for the read side's plain SQL
- python-dotenv: loads the settings from the .env file

## Testing
pytest. Tests run use cases with `asyncio.run`, against in-memory fakes or temporary SQLite files; none connects to Discord.

## UI
Discord slash commands (/trivia start, /trivia stop, /trivia contribute), embeds, buttons, pop-up forms (modals) with a select menu, ephemeral replies and cards, and Discord's live timestamps for the countdown

## Database
SQLite, in write-ahead-logging mode. The write side (SQLAlchemy) owns the schema; the read side reads it with plain SQL. It can be replaced with Postgres later without changing the core (see Architecture.md).

## Configuration
A .env file holding the bot token, the trivia channels and their topics, and optionally the admin channels, how long each question stays open, and the database path. `.env.example` lists the settings.

## Deployment
Ubuntu 20.04.6 LTS server, with the bot as a systemd service. Its system Python is 3.8, so Python 3.14 is installed through uv (`uv python install`), not apt.
