"""Content-free evaluation diagnostics shared by the API and standalone evaluator."""
import logging
import os
import time
import traceback
from contextlib import contextmanager
from contextvars import ContextVar
from logging.handlers import RotatingFileHandler
from pathlib import Path

from pydantic import ValidationError

session_id = ContextVar("evaluation_session", default="standalone")
logger = logging.getLogger("evaluation-api")


class SessionFilter(logging.Filter):
    def filter(self, record):
        record.session = session_id.get()
        return True


def configure_logging():
    if any(getattr(h, "evaluation_handler", False) for h in logger.handlers):
        return
    logger.setLevel(getattr(logging, os.getenv("EVAL_LOG_LEVEL", "INFO").upper(), logging.INFO))
    handlers = [logging.StreamHandler()]
    path = Path(os.getenv("EVAL_LOG_FILE", "data/evaluation.log"))
    if not path.is_absolute():
        path = Path(__file__).resolve().parent.parent / path
    file_error = None
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        handlers.append(RotatingFileHandler(path, maxBytes=2_000_000, backupCount=3, encoding="utf-8"))
    except OSError as exc:
        file_error = type(exc).__name__
    for handler in handlers:
        handler.evaluation_handler = True
        handler.addFilter(SessionFilter())
        handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s [Evaluation] session=%(session)s %(message)s"))
        logger.addHandler(handler)
    if file_error:
        logger.warning("stage=logging file_unavailable=%s console_logging=enabled", file_error)


def error_details(error):
    """Never stringify provider exceptions: they can contain prompts/credentials."""
    current = error
    visited = set()
    chain = []
    while current is not None and id(current) not in visited:
        visited.add(id(current))
        code = getattr(current, "status_code", None) or getattr(current, "code", None)
        suffix = f"(http_status={code})" if isinstance(code, int) and 100 <= code <= 599 else ""
        chain.append(type(current).__name__ + suffix)
        if isinstance(current, ValidationError):
            details = []
            for item in current.errors(include_input=False, include_context=False, include_url=False):
                location = ".".join(map(str, item["loc"])) or "report"
                # Built-in/custom schema messages, never input values or parser payloads.
                message = item["msg"] if item["type"] == "value_error" else item["type"]
                details.append(f"{location}: {message}")
            return "Report validation failed: " + "; ".join(details)
        current = current.__cause__ or current.__context__
    return " -> ".join(chain)


def log_failure(stage, error):
    logger.error("stage=%s status=failed reason=%s", stage, error_details(error))
    # Stack locations help debug code without exception text, source lines, or locals.
    frames = traceback.extract_tb(error.__traceback__)
    logger.debug("stage=%s frames=%s", stage,
                 " -> ".join(f"{Path(f.filename).name}:{f.lineno}:{f.name}" for f in frames))


@contextmanager
def stage(name, **counts):
    started = time.monotonic()
    logger.info("stage=%s status=start %s", name, " ".join(f"{k}={v}" for k, v in counts.items()))
    try:
        yield
    except Exception as exc:
        log_failure(name, exc)
        logger.info("stage=%s status=end outcome=failed elapsed_s=%.3f", name, time.monotonic() - started)
        raise
    else:
        logger.info("stage=%s status=end outcome=success elapsed_s=%.3f", name, time.monotonic() - started)
