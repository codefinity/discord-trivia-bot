"""The use cases the Discord adapter calls, each typed by its driving port.

main.py builds the implementations and hands them to the client. Commands
change something; queries only read.
"""

from dataclasses import dataclass

from bot.core.ports.driving.commands.curation import ReviewQuestionUseCase, SubmitQuestionUseCase
from bot.core.ports.driving.commands.game import (
    AnswerQuestionUseCase,
    AskNextQuestionUseCase,
    CloseRoundUseCase,
    EndInterruptedGameUseCase,
    StartGameUseCase,
    StopGameUseCase,
)
from bot.core.ports.driving.queries.curation import GetReviewCardUseCase
from bot.core.ports.driving.queries.game import (
    GetAnswerUseCase,
    GetGameUseCase,
    GetLeaderboardUseCase,
    GetRoundUseCase,
    ListRunningGamesUseCase,
)


@dataclass(frozen=True)
class DiscordUseCases:
    # --- Commands ---
    start_game: StartGameUseCase  # /trivia start
    stop_game: StopGameUseCase  # /trivia stop
    ask_next_question: AskNextQuestionUseCase  # the game runner, for each question
    answer_question: AnswerQuestionUseCase  # the A, B, C and D buttons
    close_round: CloseRoundUseCase  # the game runner, when a question's time is up
    end_interrupted_game: EndInterruptedGameUseCase  # at start-up, and when the runner can't post
    submit_question: SubmitQuestionUseCase  # /trivia contribute's card (main.py adds the review card)
    review_question: ReviewQuestionUseCase  # the review card's Approve and Reject buttons

    # --- Queries ---
    get_round: GetRoundUseCase  # what a question card shows, open and closed
    get_answer: GetAnswerUseCase  # what a member is told after answering
    get_game: GetGameUseCase  # whether a game still runs, and how it ended
    get_leaderboard: GetLeaderboardUseCase  # the top five, every ten questions and at the end
    list_running_games: ListRunningGamesUseCase  # the games a restart interrupted
    get_review_card: GetReviewCardUseCase  # what a review card shows, and where it goes
