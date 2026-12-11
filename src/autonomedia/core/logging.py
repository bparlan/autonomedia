"""Structured JSON logging for the Autonomedia runtime.

Operators and tooling consume one JSON object per line: every record carries
a UTC timestamp, level, logger name and message, plus whatever ``extra``
context the call site attached. :func:`log_health_metric` emits health
samples as the same shape so monitoring never has to scrape prose.
"""

import json
import logging
import sys
from datetime import UTC, datetime
from typing import Any, TextIO

_STANDARD_ATTRS = frozenset(
    logging.LogRecord("", 0, "", 0, "", None, None).__dict__
) | {"message", "asctime", "taskName"}


class JsonFormatter(logging.Formatter):
    """Render a log record as a single-line JSON object."""

    def format(self, record: logging.LogRecord) -> str:
        timestamp = datetime.fromtimestamp(record.created, UTC)
        payload: dict[str, Any] = {
            "ts": timestamp.strftime("%Y-%m-%dT%H:%M:%S.%f")[:-3] + "Z",
            "level": record.levelname,
            "logger": record.name,
            "message": record.getMessage(),
        }
        for key, value in record.__dict__.items():
            if key not in _STANDARD_ATTRS:
                payload[key] = value
        if record.exc_info:
            payload["exception"] = self.formatException(record.exc_info)
        return json.dumps(payload, default=str, ensure_ascii=False)


def configure_logging(
    level: int = logging.INFO, stream: TextIO | None = None
) -> None:
    """Install the JSON formatter on the root logger.

    Replaces any existing root handlers so repeated calls stay idempotent.
    """
    handler = logging.StreamHandler(stream if stream is not None else sys.stderr)
    handler.setFormatter(JsonFormatter())
    root = logging.getLogger()
    root.handlers[:] = [handler]
    root.setLevel(level)


def get_logger(name: str) -> logging.Logger:
    """Return a logger by name; callers use the ``autonomedia.*`` namespace."""
    return logging.getLogger(name)


def log_health_metric(
    logger: logging.Logger,
    name: str,
    value: float | int | str | bool,
    **labels: Any,
) -> None:
    """Emit one health sample as a structured event."""
    logger.info(
        "health metric",
        extra={
            "event": "health_metric",
            "metric": name,
            "value": value,
            "labels": labels,
        },
    )
