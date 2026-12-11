"""Contract tests for the structured logging module (INC-08).

Every runtime line must be a single JSON object carrying the fields an
operator needs (timestamp, level, logger, message) plus whatever `extra`
context the call site attached. Health metrics are emitted as one such
event so they can be scanned without parsing prose.
"""

import io
import json
import logging

import pytest

from src.autonomedia.core.logging import (
    JsonFormatter,
    configure_logging,
    get_logger,
    log_health_metric,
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
