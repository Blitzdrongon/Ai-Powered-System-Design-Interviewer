"""Custom exceptions for the Vision Agent."""


class VisionAgentError(Exception):
    """Base exception for all Vision Agent errors."""


class InvalidImageError(VisionAgentError):
    """Raised when the input image is unreadable, wrong format, or over the size limit."""


class VisionAgentAPIError(VisionAgentError):
    """Raised when the Gemini API key is missing or an unrecoverable API error occurs."""


class MaxRetriesExceededError(VisionAgentError):
    """Raised when all retry attempts (API errors + validation failures) are exhausted."""

    def __init__(self, message: str, last_error: Exception | None = None, attempts: int = 0):
        super().__init__(message)
        self.last_error = last_error
        self.attempts = attempts
