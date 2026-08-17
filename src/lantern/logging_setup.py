"""Stdlib logging configuration for LANTERN (architecture overview, Section 7).

Console output goes through a rich handler on the ``"lantern"`` root logger;
an optional per-run JSON-lines file handler is attached by the runs package.
Log records are diagnostics, never evidence.
"""

import json
import logging
from datetime import UTC, datetime
from pathlib import Path

from rich.logging import RichHandler

_ROOT_LOGGER_NAME = "lantern"

_json_handler: logging.FileHandler | None = None


class JsonFormatter(logging.Formatter):
    """Format each record as one JSON object per line: ts, level, logger, message.

    An ``exc_info`` key with the formatted traceback is added when present.
    """

    def format(self, record: logging.LogRecord) -> str:
        payload: dict[str, str] = {
            "ts": datetime.fromtimestamp(record.created, tz=UTC).isoformat(),
            "level": record.levelname,
            "logger": record.name,
            "message": record.getMessage(),
        }
        if record.exc_info:
            payload["exc_info"] = self.formatException(record.exc_info)
        return json.dumps(payload, ensure_ascii=False)


def get_logger(name: str) -> logging.Logger:
    """Return a logger in the ``"lantern"`` namespace, prefixing *name* if needed."""
    if name == _ROOT_LOGGER_NAME or name.startswith(_ROOT_LOGGER_NAME + "."):
        return logging.getLogger(name)
    return logging.getLogger(f"{_ROOT_LOGGER_NAME}.{name}")


def setup_logging(level: str = "INFO", json_log_path: Path | None = None) -> None:
    """Configure the ``"lantern"`` root logger.

    Idempotent: previously attached lantern handlers are removed first.
    Attaches a rich console handler and, when *json_log_path* is given
    (``runs/<run-id>/logs/run.log.jsonl``), a JSON-lines file handler.
    """
    global _json_handler
    root = logging.getLogger(_ROOT_LOGGER_NAME)
    for handler in list(root.handlers):
        root.removeHandler(handler)
        handler.close()
    _json_handler = None

    root.setLevel(level.upper())
    root.propagate = False

    console = RichHandler(show_path=False)
    console.setFormatter(logging.Formatter("%(message)s"))
    root.addHandler(console)

    if json_log_path is not None:
        json_log_path.parent.mkdir(parents=True, exist_ok=True)
        file_handler = logging.FileHandler(json_log_path, encoding="utf-8")
        file_handler.setFormatter(JsonFormatter())
        root.addHandler(file_handler)
        _json_handler = file_handler


def teardown_run_logging() -> None:
    """Detach and close the per-run JSON file handler, if one is attached."""
    global _json_handler
    if _json_handler is not None:
        logging.getLogger(_ROOT_LOGGER_NAME).removeHandler(_json_handler)
        _json_handler.close()
        _json_handler = None
