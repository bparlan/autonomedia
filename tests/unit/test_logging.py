"""Contract tests for the structured logging module (INC-08).

Every runtime line must be a single JSON object carrying the fields an
operator needs (timestamp, level, logger, message) plus whatever `extra`
context the call site attached. Health metrics are emitted as one such
event so they can be scanned without parsing prose.
"""

import io
import json
import logging
from logging.handlers import RotatingFileHandler

import pytest

from autonomedia.core.config import settings
from autonomedia.core.logging import (
    JsonFormatter,
    configure_logging,
    get_logger,
    log_health_metric,
    runtime_logging,
)


@pytest.fixture
def captured():
    """Configure logging to an in-memory stream and restore root state."""
    stream = io.StringIO()
    root = logging.getLogger()
    saved_handlers = root.handlers[:]
    saved_level = root.level
    configure_logging(stream=stream)
    yield stream
    root.handlers[:] = saved_handlers
    root.setLevel(saved_level)


def read_payload(stream):
    lines = [line for line in stream.getvalue().splitlines() if line.strip()]
    assert len(lines) == 1, lines
    return json.loads(lines[0])


def test_records_are_single_json_objects(captured):
    get_logger("autonomedia.test").info("idea processed")

    payload = read_payload(captured)
    assert payload["level"] == "INFO"
    assert payload["logger"] == "autonomedia.test"
    assert payload["message"] == "idea processed"
    assert payload["ts"].endswith("Z")


def test_extra_context_is_merged_into_payload(captured):
    get_logger("autonomedia.test").warning(
        "post failed", extra={"idea_id": "idea-1", "platform": "mastodon"}
    )

    payload = read_payload(captured)
    assert payload["idea_id"] == "idea-1"
    assert payload["platform"] == "mastodon"


def test_exception_is_serialized(captured):
    logger = get_logger("autonomedia.test")
    try:
        raise ValueError("boom")
    except ValueError:
        logger.exception("handler crashed")

    payload = read_payload(captured)
    assert "ValueError: boom" in payload["exception"]


def test_configure_is_idempotent(captured):
    stream = io.StringIO()
    configure_logging(stream=stream)
    configure_logging(stream=stream)

    handlers = logging.getLogger().handlers
    assert len(handlers) == 1
    get_logger("autonomedia.test").info("once")
    assert len(stream.getvalue().splitlines()) == 1


def test_health_metric_is_a_structured_event(captured):
    log_health_metric(
        get_logger("autonomedia.health"), "db_latency_ms", 12.5, platform="mastodon"
    )

    payload = read_payload(captured)
    assert payload["event"] == "health_metric"
    assert payload["metric"] == "db_latency_ms"
    assert payload["value"] == 12.5
    assert payload["labels"] == {"platform": "mastodon"}


def test_non_serializable_extra_does_not_break_logging(captured):
    get_logger("autonomedia.test").info("weird", extra={"obj": object()})

    payload = read_payload(captured)
    assert payload["message"] == "weird"
    assert isinstance(payload["obj"], str)


def test_formatter_is_reusable_across_loggers(captured):
    formatter = JsonFormatter()
    record = logging.LogRecord(
        "autonomedia.other", logging.ERROR, __file__, 1, "bare", None, None
    )
    payload = json.loads(formatter.format(record))
    assert payload["level"] == "ERROR"
    assert payload["logger"] == "autonomedia.other"


# --- P1.2: the rotating JSONL file -----------------------------------------------
@pytest.fixture
def restore_root():
    """Put the root logger back and close any handler a test installed."""
    root = logging.getLogger()
    saved_handlers = root.handlers[:]
    saved_level = root.level
    yield root
    for handler in root.handlers:
        if handler not in saved_handlers:
            handler.close()
    root.handlers[:] = saved_handlers
    root.setLevel(saved_level)


def _file_lines(path):
    return [json.loads(line) for line in path.read_text().splitlines() if line]


def test_records_go_to_the_file_and_the_stream(restore_root, tmp_path):
    log_file = tmp_path / "logs" / "autonomedia.jsonl"
    stream = io.StringIO()
    configure_logging(stream=stream, log_file=log_file)

    get_logger("autonomedia.test").info("hello", extra={"platform": "x"})

    (line,) = _file_lines(log_file)
    assert line["message"] == "hello"
    assert line["platform"] == "x"
    assert json.loads(stream.getvalue())["message"] == "hello"


def test_the_file_rotates_by_size_and_keeps_a_bounded_number(restore_root, tmp_path):
    log_file = tmp_path / "autonomedia.jsonl"
    configure_logging(
        stream=io.StringIO(), log_file=log_file, max_bytes=2_000, backups=2
    )
    logger = get_logger("autonomedia.test")
    for index in range(200):
        logger.info("line %s", index, extra={"pad": "x" * 40})

    files = sorted(path.name for path in tmp_path.iterdir())
    assert files == ["autonomedia.jsonl", "autonomedia.jsonl.1", "autonomedia.jsonl.2"]
    assert log_file.stat().st_size <= 2_000
    assert _file_lines(log_file)[-1]["message"] == "line 199"


def test_reconfiguring_closes_the_previous_file(restore_root, tmp_path):
    log_file = tmp_path / "autonomedia.jsonl"
    configure_logging(stream=io.StringIO(), log_file=log_file)
    first = [h for h in restore_root.handlers if isinstance(h, RotatingFileHandler)]
    configure_logging(stream=io.StringIO(), log_file=log_file)

    files = [h for h in restore_root.handlers if isinstance(h, RotatingFileHandler)]
    assert len(files) == 1
    assert first[0].stream is None  # closed, not leaked


def test_runtime_logging_writes_the_configured_file(
    restore_root, tmp_path, monkeypatch
):
    log_file = tmp_path / "runtime.jsonl"
    monkeypatch.setenv("AUTONOMEDIA_LOG_FILE", str(log_file))
    monkeypatch.setenv("AUTONOMEDIA_LOG_MAX_MB", "3")
    monkeypatch.setenv("AUTONOMEDIA_LOG_BACKUPS", "4")
    monkeypatch.delenv("AUTONOMEDIA_LAUNCHED_BY", raising=False)

    runtime_logging()

    (handler,) = [
        h for h in restore_root.handlers if isinstance(h, RotatingFileHandler)
    ]
    assert handler.baseFilename == str(log_file)
    assert handler.maxBytes == 3 * 1024 * 1024
    assert handler.backupCount == 4
    stream = next(h for h in restore_root.handlers if h is not handler)
    assert stream.level == logging.NOTSET  # by hand: the terminal sees everything


def test_under_launchd_stderr_carries_only_warnings(
    restore_root, tmp_path, monkeypatch
):
    """launchd's own stderr file never rotates; the JSONL file has the rest."""
    monkeypatch.setenv("AUTONOMEDIA_LOG_FILE", str(tmp_path / "runtime.jsonl"))
    monkeypatch.setenv("AUTONOMEDIA_LAUNCHED_BY", "launchd")

    runtime_logging()

    stream = next(
        h for h in restore_root.handlers if not isinstance(h, RotatingFileHandler)
    )
    assert stream.level == logging.WARNING


def test_the_file_can_be_turned_off(restore_root, monkeypatch):
    monkeypatch.setenv("AUTONOMEDIA_LOG_FILE", "off")

    runtime_logging()

    assert not any(isinstance(h, RotatingFileHandler) for h in restore_root.handlers)


@pytest.mark.parametrize("raw", ["", "zero", "-1", "0"])
def test_bad_size_settings_fall_back_to_the_defaults(monkeypatch, raw):
    monkeypatch.setenv("AUTONOMEDIA_LOG_MAX_MB", raw)
    monkeypatch.setenv("AUTONOMEDIA_LOG_BACKUPS", raw)
    assert settings.log_max_bytes == 10 * 1024 * 1024
    assert settings.log_backups == 5
