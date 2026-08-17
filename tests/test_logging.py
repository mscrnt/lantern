"""Tests for lantern.logging_setup: logger naming, idempotent setup, JSON run logs."""

import json
import logging
from collections.abc import Iterator
from pathlib import Path

import pytest

from lantern.logging_setup import get_logger, setup_logging, teardown_run_logging


@pytest.fixture(autouse=True)
def reset_lantern_logging() -> Iterator[None]:
    """Detach all lantern handlers after each test."""
    yield
    teardown_run_logging()
    root = logging.getLogger("lantern")
    for handler in list(root.handlers):
        root.removeHandler(handler)
        handler.close()


def test_get_logger_adds_prefix() -> None:
    assert get_logger("config").name == "lantern.config"


def test_get_logger_keeps_existing_prefix() -> None:
    assert get_logger("lantern.runs").name == "lantern.runs"
    assert get_logger("lantern").name == "lantern"


def test_setup_logging_is_idempotent() -> None:
    setup_logging()
    setup_logging()
    root = logging.getLogger("lantern")
    assert len(root.handlers) == 1
    assert root.level == logging.INFO
    assert root.propagate is False


def test_setup_logging_sets_level() -> None:
    setup_logging(level="DEBUG")
    assert logging.getLogger("lantern").level == logging.DEBUG


def test_json_log_file_format(tmp_path: Path) -> None:
    log_path = tmp_path / "logs" / "run.log.jsonl"
    setup_logging(json_log_path=log_path)
    logger = get_logger("test_area")
    logger.info("hello %s", "world")
    try:
        raise ValueError("boom")
    except ValueError:
        logger.exception("failure happened")
    teardown_run_logging()

    lines = log_path.read_text(encoding="utf-8").splitlines()
    assert len(lines) == 2

    first = json.loads(lines[0])
    assert first["level"] == "INFO"
    assert first["logger"] == "lantern.test_area"
    assert first["message"] == "hello world"
    assert "ts" in first
    assert "exc_info" not in first

    second = json.loads(lines[1])
    assert second["level"] == "ERROR"
    assert second["message"] == "failure happened"
    assert "ValueError: boom" in second["exc_info"]


def test_teardown_detaches_json_handler(tmp_path: Path) -> None:
    log_path = tmp_path / "run.log.jsonl"
    setup_logging(json_log_path=log_path)
    root = logging.getLogger("lantern")
    assert len(root.handlers) == 2
    teardown_run_logging()
    assert len(root.handlers) == 1
    teardown_run_logging()  # second call is a safe no-op
    assert len(root.handlers) == 1


def test_setup_logging_replaces_json_handler(tmp_path: Path) -> None:
    setup_logging(json_log_path=tmp_path / "first.jsonl")
    setup_logging(json_log_path=tmp_path / "second.jsonl")
    root = logging.getLogger("lantern")
    assert len(root.handlers) == 2
    get_logger("swap").warning("routed to second file")
    teardown_run_logging()
    assert (tmp_path / "first.jsonl").read_text(encoding="utf-8") == ""
    entry = json.loads((tmp_path / "second.jsonl").read_text(encoding="utf-8").splitlines()[0])
    assert entry["message"] == "routed to second file"
