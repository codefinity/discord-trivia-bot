"""Discord UI for playing: /trivia start and /trivia stop, the question cards with their A to D buttons, and the scores.

/trivia start, in a trivia channel, starts a game, and a GameRunner then plays
it in the channel. For each question it:

1. asks the core for the channel's next question in the series (AskNextQuestion),
2. posts it with four buttons, A to D, and a countdown,
3. waits; halfway through, if nobody has got it yet, it adds the hint,
4. closes it when its time is up (CloseRound), or as soon as somebody gets it,
5. shows the answer and who won the point, and after every tenth question the top five.

It stops when the game has ended: /trivia stop, nobody answered twenty
questions in a row, or the topic ran out of questions. It then posts the final
scores. The rules (the series, one try each, who wins, when the game ends) are
the core's; the runner only keeps the time and draws the cards. The runner
lives in memory: a game running when the bot stops is ended at the next
start-up (end_interrupted_games), and the channel is told.

Every answer button is a DynamicItem whose custom ID carries the round and the
choice (trivia:answer:<round_id>:<A|B|C|D>), so a click is checked by the core
whatever the bot remembers, also after a restart.
"""

import asyncio
import logging
import re
from datetime import datetime, timedelta
from typing import TYPE_CHECKING, Any, Self

import discord

from bot.adapters.driving.discord.ui.messages import client_of, refuse, reply, report_failure
from bot.adapters.driving.discord.ui.permissions import CHAT_CHANNELS, ChatChannel, lacks_access, missing_permissions
from bot.core.domain.errors import DomainError
from bot.core.domain.game import (
    LEADERBOARD_EVERY,
    LEADERBOARD_SIZE,
    MAX_UNANSWERED_IN_A_ROW,
    EndReason,
    GameStatus,
    shows_leaderboard_after,
)
from bot.core.domain.question import Choice
from bot.core.ports.driving.commands.game import (
    AnswerQuestionRequest,
    AskNextQuestionRequest,
    CloseRoundRequest,
    EndInterruptedGameRequest,
    StartGameRequest,
    StopGameRequest,
)
from bot.core.ports.driving.queries.game import (
    AnswerResult,
    GameSummary,
    GetAnswerRequest,
    GetGameRequest,
    GetLeaderboardRequest,
    GetRoundRequest,
    ListRunningGamesRequest,
    PlayerScore,
    RoundCard,
)

if TYPE_CHECKING:
    from bot.adapters.driving.discord.client import TriviaClient

log = logging.getLogger(__name__)

BREAK_SECONDS = 5.0
"""The pause after the start and after each question, so that players can read the answer."""

CHOICE_EMOJI = {
    Choice.A: "\N{REGIONAL INDICATOR SYMBOL LETTER A}",
    Choice.B: "\N{REGIONAL INDICATOR SYMBOL LETTER B}",
    Choice.C: "\N{REGIONAL INDICATOR SYMBOL LETTER C}",
    Choice.D: "\N{REGIONAL INDICATOR SYMBOL LETTER D}",
}
CORRECT_EMOJI = "\N{WHITE HEAVY CHECK MARK}"
WRONG_EMOJI = "\N{CROSS MARK}"
HINT_EMOJI = "\N{ELECTRIC LIGHT BULB}"
TIMER_EMOJI = "\N{HOURGLASS WITH FLOWING SAND}"
TROPHY_EMOJI = "\N{TROPHY}"
MEDALS = ["\N{FIRST PLACE MEDAL}", "\N{SECOND PLACE MEDAL}", "\N{THIRD PLACE MEDAL}"]
NO_PINGS = discord.AllowedMentions.none()


# --- /trivia start and /trivia stop --------------------------------------------


async def start_game(interaction: discord.Interaction) -> None:
    """Start a game in the channel, and its runner."""
    client = client_of(interaction)
    channel = client.get_channel(interaction.channel_id or 0)
    # Check the bot can post the questions before starting a game it can't play.
    if isinstance(channel, CHAT_CHANNELS) and channel.id in client.topic_channels:
        missing = missing_permissions(channel)
        if missing:
            log.warning("Can't start a game: %s.", lacks_access(channel, missing))
            await reply(interaction, cannot_post_message(missing))
            return
    # The core asks Discord about the member, which can take longer than the
    # 3 seconds Discord allows for a reply.
    await interaction.response.defer(ephemeral=True, thinking=True)
    try:
        game_id = await client.use_cases.start_game.execute(
            StartGameRequest(actor_id=interaction.user.id, channel_id=interaction.channel_id or 0)
        )
    except DomainError as error:
        await refuse(interaction, error)
        return
    # StartGame checked it is a text or voice channel the bot can see.
    assert isinstance(channel, CHAT_CHANNELS)
    client.games.start(GameRunner(client, game_id=game_id, channel=channel))
    await interaction.followup.send("Game on! The first question is coming up.", ephemeral=True)


async def stop_game(interaction: discord.Interaction) -> None:
    """Stop the channel's game. Its runner then posts the final scores."""
    client = client_of(interaction)
    await interaction.response.defer(ephemeral=True, thinking=True)
    try:
        await client.use_cases.stop_game.execute(
            StopGameRequest(actor_id=interaction.user.id, channel_id=interaction.channel_id or 0)
        )
    except DomainError as error:
        await refuse(interaction, error)
        return
    client.games.game_stopped(interaction.channel_id or 0)
    await interaction.followup.send("You stopped the game. The final scores are on their way.", ephemeral=True)


def cannot_post_message(missing: list[str]) -> str:
    return (
        f"I can't post questions in this channel: I need {', '.join(missing)} here. "
        "Ask an admin to allow them for me (Edit Channel > Permissions)."
    )


# --- The answer buttons ----------------------------------------------------------


class AnswerButton(
    discord.ui.DynamicItem[discord.ui.Button],
    template=r"trivia:answer:(?P<round_id>[0-9]+):(?P<choice>[ABCD])",
):
    """One of a question's four choices. Its custom ID carries the round and the choice."""

    def __init__(self, round_id: int, choice: Choice) -> None:
        super().__init__(
            discord.ui.Button(
                label=choice.value,
                style=discord.ButtonStyle.primary,
                custom_id=f"trivia:answer:{round_id}:{choice.value}",
            )
        )
        self.round_id = round_id
        self.choice = choice

    @classmethod
    async def from_custom_id(
        cls, interaction: discord.Interaction, item: discord.ui.Item[Any], match: re.Match[str], /
    ) -> Self:
        return cls(int(match["round_id"]), Choice(match["choice"]))

    async def callback(self, interaction: discord.Interaction) -> None:
        # discord.py only logs a DynamicItem's errors, so tell the member here.
        try:
            await answer(interaction, self.round_id, self.choice)
        except Exception as error:
            await report_failure(interaction, error)


async def answer(interaction: discord.Interaction, round_id: int, choice: Choice) -> None:
    """Record the member's answer, tell them alone how it went, and end the question if they won it."""
    client = client_of(interaction)
    await interaction.response.defer(ephemeral=True, thinking=True)
    try:
        await client.use_cases.answer_question.execute(
            AnswerQuestionRequest(user_id=interaction.user.id, round_id=round_id, choice=choice)
        )
        result = await client.use_cases.get_answer.execute(
            GetAnswerRequest(user_id=interaction.user.id, round_id=round_id)
        )
    except DomainError as error:
        await refuse(interaction, error)
        return
    if result.won:
        # The question is over: the runner reveals it now, not when time is up.
        client.games.round_won(interaction.channel_id or 0, round_id)
    await interaction.followup.send(answer_message(result), ephemeral=True)


def answer_message(result: AnswerResult) -> str:
    """What the member alone is told: the others are still playing, so the answer stays hidden."""
    if result.won:
        return f"{CORRECT_EMOJI} Correct! You win the point."
    if result.correct and result.winner_id is not None:
        return f"{CORRECT_EMOJI} Correct, but <@{result.winner_id}> was faster."
    if result.correct:
        return f"{CORRECT_EMOJI} Correct, but time was up."
    return f"{WRONG_EMOJI} Sorry, that's not it. You can't answer this question again."


# --- The cards -----------------------------------------------------------------------


def start_embed(game: GameSummary, question_seconds: float) -> discord.Embed:
    return discord.Embed(
        title=f"{game.topic} trivia",
        description=(
            f"<@{game.started_by}> started a game! Each question stays open for "
            f"**{question_seconds:g} seconds**, with a hint halfway through. Everyone gets one try per "
            f"question, and the first correct answer wins the point. The top {LEADERBOARD_SIZE} are "
            f"shown after every {LEADERBOARD_EVERY} questions.\n\nThe first question is coming up..."
        ),
        colour=discord.Colour.blurple(),
    ).set_footer(text="Use /trivia stop to end the game.")


def choice_lines(card: RoundCard, *, reveal: bool = False) -> str:
    lines = []
    for choice, text in zip(Choice, card.choices, strict=True):
        if reveal and choice is card.answer:
            lines.append(f"{CORRECT_EMOJI} **{text}**")
        else:
            lines.append(f"{CHOICE_EMOJI[choice]} {text}")
    return "\n".join(lines)


def question_embed(card: RoundCard, closes_at: datetime, *, hint: bool = False) -> discord.Embed:
    """The open question: its text, its four choices, a countdown and, halfway through, its hint."""
    embed = discord.Embed(
        title=f"Question {card.number} · {card.topic}",
        description=(
            f"{card.text}\n\n{choice_lines(card)}\n\n"
            f"{TIMER_EMOJI} Time's up {discord.utils.format_dt(closes_at, 'R')}"
        ),
        colour=discord.Colour.blurple(),
    )
    if hint:
        embed.add_field(name=f"{HINT_EMOJI} Hint", value=card.hint, inline=False)
    embed.set_footer(text="One try each. The first correct answer wins the point.")
    return embed


def question_view(card: RoundCard) -> discord.ui.View:
    view = discord.ui.View(timeout=None)
    for choice in Choice:
        view.add_item(AnswerButton(card.round_id, choice))
    return view


def result_embed(card: RoundCard) -> discord.Embed:
    """The closed question: the correct choice, and who won the point."""
    if card.winner_id is not None:
        outcome, colour = f"{TROPHY_EMOJI} <@{card.winner_id}> got it first and wins the point!", discord.Colour.green()
    else:
        outcome, colour = f"{TIMER_EMOJI} Nobody got it this time.", discord.Colour.light_grey()
    embed = discord.Embed(
        title=f"Question {card.number} · {card.topic}",
        description=f"{card.text}\n\n{choice_lines(card, reveal=True)}\n\n{outcome}",
        colour=colour,
    )
    embed.add_field(name="Answer", value=f"{card.answer.value}. {card.choices[card.answer.index]}")
    embed.add_field(name="Contributed by", value=f"<@{card.submitted_by}>")
    embed.set_footer(text=f"{plural(card.answers, 'answer')}.")
    return embed


def score_lines(scores: list[PlayerScore]) -> str:
    if not scores:
        return "Nobody has scored yet."
    lines = []
    for rank, score in enumerate(scores, start=1):
        place = MEDALS[rank - 1] if rank <= len(MEDALS) else f"**{rank}.**"
        lines.append(f"{place} <@{score.user_id}> · {plural(score.points, 'point')}")
    return "\n".join(lines)


def leaderboard_embed(scores: list[PlayerScore], questions_asked: int) -> discord.Embed:
    return discord.Embed(
        title=f"{TROPHY_EMOJI} Top {LEADERBOARD_SIZE} after {questions_asked} questions",
        description=score_lines(scores),
        colour=discord.Colour.gold(),
    )


def end_reason_text(game: GameSummary) -> str:
    match game.end_reason:
        case EndReason.STOPPED:
            return f"<@{game.ended_by}> stopped the game."
        case EndReason.UNANSWERED:
            return f"Nobody answered {MAX_UNANSWERED_IN_A_ROW} questions in a row, so the game stopped."
        case EndReason.NO_QUESTIONS:
            return f"There are no {game.topic} questions left to ask."
        case EndReason.INTERRUPTED:
            return "The game was interrupted: the bot restarted, or could no longer post here."
        case _:
            return "The game is over."


def end_embed(game: GameSummary, scores: list[PlayerScore]) -> discord.Embed:
    return discord.Embed(
        title=f"Game over · {game.topic}",
        description=(
            f"{end_reason_text(game)}\n\n**Final scores after {plural(game.questions_asked, 'question')}**\n"
            f"{score_lines(scores)}\n\nUse `/trivia start` to play again."
        ),
        colour=discord.Colour.dark_gold(),
    )


def plural(count: int, noun: str) -> str:
    return f"{count} {noun}" if count == 1 else f"{count} {noun}s"


# --- The game runner --------------------------------------------------------------


class GameRunner:
    """Plays one game in its channel: asks each question, keeps its time, and shows the hint, the answer and the scores."""

    def __init__(
        self,
        client: "TriviaClient",
        *,
        game_id: int,
        channel: ChatChannel,
        break_seconds: float | None = None,
    ) -> None:
        self.client = client
        self.game_id = game_id
        self.channel = channel
        self.question_seconds = client.question_seconds
        self.break_seconds = BREAK_SECONDS if break_seconds is None else break_seconds
        self.round_id: int | None = None
        """The question open now, if any: a win on it wakes the runner."""
        self.task: asyncio.Task[None] | None = None
        self._wake = asyncio.Event()

    def wake(self) -> None:
        """Stop waiting: the question was won, or the game stopped. The core says which."""
        self._wake.set()

    async def run(self) -> None:
        use_cases = self.client.use_cases
        try:
            game = await use_cases.get_game.execute(GetGameRequest(game_id=self.game_id))
            await self.channel.send(embed=start_embed(game, self.question_seconds), allowed_mentions=NO_PINGS)
            await self._wait(self.break_seconds)
            while True:
                round_id = await use_cases.ask_next_question.execute(AskNextQuestionRequest(game_id=self.game_id))
                if round_id is None:
                    break  # The game ended: stopped, or its topic has no question.
                await self._play(round_id)
                game = await use_cases.get_game.execute(GetGameRequest(game_id=self.game_id))
                if game.status is not GameStatus.RUNNING:
                    break
                if shows_leaderboard_after(game.questions_asked):
                    scores = await use_cases.get_leaderboard.execute(GetLeaderboardRequest(game_id=self.game_id))
                    await self.channel.send(
                        embed=leaderboard_embed(scores, game.questions_asked), allowed_mentions=NO_PINGS
                    )
                await self._wait(self.break_seconds)
            await post_final_scores(self.client, self.channel, self.game_id)
        except asyncio.CancelledError:
            raise  # The bot is shutting down: the next start-up ends the game.
        except Exception:
            log.exception("Game %s in channel %s failed; ending it", self.game_id, self.channel.id)
            await self._interrupt()

    async def _play(self, round_id: int) -> None:
        """Show one question until it is won, its time is up, or the game stops; then show its answer."""
        use_cases = self.client.use_cases
        self.round_id = round_id
        try:
            card = await use_cases.get_round.execute(GetRoundRequest(round_id=round_id))
            if card.closed:
                return  # The game stopped just as it was asked: don't show it.
            closes_at = discord.utils.utcnow() + timedelta(seconds=self.question_seconds)
            message = await self.channel.send(
                embed=question_embed(card, closes_at), view=question_view(card), allowed_mentions=NO_PINGS
            )
            half = self.question_seconds / 2
            if not await self._wait(half):
                card = await use_cases.get_round.execute(GetRoundRequest(round_id=round_id))
                if not card.closed:
                    # Nobody has got it by now: give them the hint.
                    await message.edit(embed=question_embed(card, closes_at, hint=True))
                    await self._wait(self.question_seconds - half)
            await use_cases.close_round.execute(CloseRoundRequest(round_id=round_id))
            card = await use_cases.get_round.execute(GetRoundRequest(round_id=round_id))
            await message.edit(embed=result_embed(card), view=None)
        finally:
            # A stop that comes after this is still seen: the runner asks the
            # core whether the game runs before it waits again.
            self.round_id = None
            self._wake.clear()

    async def _wait(self, seconds: float) -> bool:
        """Wait for the time given. Return True if woken earlier: a win, or a stop."""
        try:
            await asyncio.wait_for(self._wake.wait(), timeout=seconds)
        except TimeoutError:
            return False
        return True

    async def _interrupt(self) -> None:
        """End a game the runner can't go on with, and say so if the channel still takes messages."""
        try:
            await self.client.use_cases.end_interrupted_game.execute(EndInterruptedGameRequest(game_id=self.game_id))
            await post_final_scores(self.client, self.channel, self.game_id)
        except Exception:
            log.warning("Could not end game %s properly", self.game_id, exc_info=True)


async def post_final_scores(client: "TriviaClient", channel: ChatChannel, game_id: int) -> None:
    """Post why the game ended, and its final scores."""
    game = await client.use_cases.get_game.execute(GetGameRequest(game_id=game_id))
    scores = await client.use_cases.get_leaderboard.execute(GetLeaderboardRequest(game_id=game_id))
    await channel.send(embed=end_embed(game, scores), allowed_mentions=NO_PINGS)


class GameRunners:
    """The runners of the games running now, one per channel."""

    def __init__(self) -> None:
        self._runners: dict[int, GameRunner] = {}  # channel ID -> its runner

    def start(self, runner: GameRunner) -> None:
        self._runners[runner.channel.id] = runner
        runner.task = asyncio.create_task(runner.run(), name=f"trivia-game-{runner.game_id}")
        runner.task.add_done_callback(lambda _: self._forget(runner))

    def get(self, channel_id: int) -> GameRunner | None:
        return self._runners.get(channel_id)

    def round_won(self, channel_id: int, round_id: int) -> None:
        """Somebody won the question: its runner reveals it now."""
        runner = self._runners.get(channel_id)
        if runner is not None and runner.round_id == round_id:
            runner.wake()

    def game_stopped(self, channel_id: int) -> None:
        """The channel's game was stopped: its runner closes the question and posts the final scores."""
        runner = self._runners.get(channel_id)
        if runner is not None:
            runner.wake()

    async def close(self) -> None:
        """Stop every runner, when the bot shuts down. Their games are ended at the next start-up."""
        tasks = [runner.task for runner in self._runners.values() if runner.task is not None]
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)

    def _forget(self, runner: GameRunner) -> None:
        # A new game may have started in the channel while this one posted its scores.
        if self._runners.get(runner.channel.id) is runner:
            del self._runners[runner.channel.id]


# --- After a restart ---------------------------------------------------------------


async def end_interrupted_games(client: "TriviaClient") -> list[int]:
    """End the games that were running when the bot stopped, and return their IDs.

    setup_hook runs it before the bot connects, so before any member can start
    a game: every game still running then has lost its runner.
    """
    games = await client.use_cases.list_running_games.execute(ListRunningGamesRequest())
    for game in games:
        await client.use_cases.end_interrupted_game.execute(EndInterruptedGameRequest(game_id=game.game_id))
        log.info("Ended game %s in channel %s: the bot restarted", game.game_id, game.channel_id)
    return [game.game_id for game in games]


async def announce_interrupted(client: "TriviaClient", game_ids: list[int]) -> None:
    """Tell each channel whose game a restart interrupted, with its final scores. on_ready runs it."""
    for game_id in game_ids:
        try:
            game = await client.use_cases.get_game.execute(GetGameRequest(game_id=game_id))
            channel = client.get_channel(game.channel_id)
            if isinstance(channel, CHAT_CHANNELS) and not missing_permissions(channel):
                await post_final_scores(client, channel, game_id)
        except Exception:
            log.warning("Could not announce the end of interrupted game %s", game_id, exc_info=True)
