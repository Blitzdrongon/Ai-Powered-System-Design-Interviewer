"""Configuration for the simple voice interview pipeline."""

import os
import sys
from dataclasses import dataclass, field


def _clamp(value: float, min_val: float, max_val: float) -> float:
    """Clamp value to range [min_val, max_val]."""
    return max(min_val, min(max_val, value))


@dataclass
class Config:
    # Opening phase
    OPENING_GRACE_S: float = field(default_factory=lambda: float(os.getenv("OPENING_GRACE_S", "10")))
    OPENING_MIN_WORDS: int = field(default_factory=lambda: int(os.getenv("OPENING_MIN_WORDS", "8")))

    # Generation
    GEN_TIMEOUT_S: float = field(default_factory=lambda: float(os.getenv("GEN_TIMEOUT_S", "20")))

    # Answer collection
    ANSWER_PAUSE_S: float = field(default_factory=lambda: float(os.getenv("ANSWER_PAUSE_S", "5")))
    ANSWER_FINAL_WAIT_S: float = field(default_factory=lambda: float(os.getenv("ANSWER_FINAL_WAIT_S", "1")))
    ANSWER_MIN_WORDS: int = field(default_factory=lambda: int(os.getenv("ANSWER_MIN_WORDS", "3")))
    NO_ANSWER_TIMEOUT_S: float = field(default_factory=lambda: float(os.getenv("NO_ANSWER_TIMEOUT_S", "20")))

    # Interview
    TOTAL_QUESTIONS: int = field(default_factory=lambda: int(os.getenv("TOTAL_QUESTIONS", "5")))

    # Database paths
    QUESTIONS_DB_PATH: str = field(default_factory=lambda: os.getenv("QUESTIONS_DB_PATH", "./data/questions.db"))
    TRANSCRIPTION_DB_PATH: str = field(default_factory=lambda: os.getenv("TRANSCRIPTION_DB_PATH", "./data/transcription.db"))

    # Candidate wait timeout
    CANDIDATE_WAIT_S: float = field(default_factory=lambda: float(os.getenv("CANDIDATE_WAIT_S", "120")))

    # Fixed strings
    GREETING: str = "Welcome to your system design interview. Please describe a system you've designed. Take your time."
    FILLER: str = "Thanks, give me a moment to prepare my questions."
    CLOSING: str = "Thank you for your time. This concludes the interview."

    # Finish phrases (whole utterance match, case-insensitive)
    FINISH_PHRASES: tuple = (
        "that's my design",
        "that's all",
        "that's it",
        "i'm done",
    )

    # Fallback questions
    FALLBACK_QUESTIONS: tuple = (
        "Walk me through your data model and storage choices.",
        "What's the scaling bottleneck in your design?",
        "How does your system handle failures and maintain consistency?",
        "Where and why would you add caching?",
        "What trade-offs did you consider and reject?",
    )

    def reload(self) -> None:
        """Reload configuration from environment variables."""
        self.OPENING_GRACE_S = float(os.getenv("OPENING_GRACE_S", "10"))
        self.OPENING_MIN_WORDS = int(os.getenv("OPENING_MIN_WORDS", "8"))
        self.GEN_TIMEOUT_S = float(os.getenv("GEN_TIMEOUT_S", "20"))
        self.ANSWER_PAUSE_S = float(os.getenv("ANSWER_PAUSE_S", "5"))
        self.ANSWER_FINAL_WAIT_S = float(os.getenv("ANSWER_FINAL_WAIT_S", "1"))
        self.ANSWER_MIN_WORDS = int(os.getenv("ANSWER_MIN_WORDS", "3"))
        self.NO_ANSWER_TIMEOUT_S = float(os.getenv("NO_ANSWER_TIMEOUT_S", "20"))
        self.TOTAL_QUESTIONS = int(os.getenv("TOTAL_QUESTIONS", "5"))
        self.QUESTIONS_DB_PATH = os.getenv("QUESTIONS_DB_PATH", "./data/questions.db")
        self.TRANSCRIPTION_DB_PATH = os.getenv("TRANSCRIPTION_DB_PATH", "./data/transcription.db")
        self.CANDIDATE_WAIT_S = float(os.getenv("CANDIDATE_WAIT_S", "120"))

    def log_startup(self) -> None:
        """Log startup configuration."""
        import logging
        logger = logging.getLogger("simple-voice-agent")
        logger.info(f"[Startup] Python: {sys.executable}")
        logger.info(f"[Startup] OPENING_GRACE_S={self.OPENING_GRACE_S} OPENING_MIN_WORDS={self.OPENING_MIN_WORDS}")
        logger.info(f"[Startup] GEN_TIMEOUT_S={self.GEN_TIMEOUT_S}")
        logger.info(f"[Startup] ANSWER_PAUSE_S={self.ANSWER_PAUSE_S} ANSWER_FINAL_WAIT_S={self.ANSWER_FINAL_WAIT_S} ANSWER_MIN_WORDS={self.ANSWER_MIN_WORDS} NO_ANSWER_TIMEOUT_S={self.NO_ANSWER_TIMEOUT_S}")
        logger.info(f"[Startup] TOTAL_QUESTIONS={self.TOTAL_QUESTIONS} CANDIDATE_WAIT_S={self.CANDIDATE_WAIT_S}")
        logger.info(f"[Startup] QUESTIONS_DB_PATH={self.QUESTIONS_DB_PATH} TRANSCRIPTION_DB_PATH={self.TRANSCRIPTION_DB_PATH}")


config = Config()
