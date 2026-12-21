import json
import logging
import sys

import pytest

from app.logging_config import JsonFormatter, configure_logging, request_id_var


def make_record(message: str = "hello", exc_info=None, **extra) -> logging.LogRecord:
    record = logging.LogRecord("test.logger", logging.INFO, __file__, 1, message, None, exc_info)
    for key, value in extra.items():
        setattr(record, key, value)
    return record


@pytest.fixture
def restore_root_logger():
    root = logging.getLogger()
    handlers, level = root.handlers[:], root.level
    yield
    root.handlers, root.level = handlers, level


def test_output_is_a_single_json_object_with_core_fields():
    line = JsonFormatter().format(make_record("refresh done"))

    payload = json.loads(line)
    assert payload["message"] == "refresh done"
    assert payload["level"] == "INFO"
    assert payload["logger"] == "test.logger"
    assert payload["timestamp"].endswith("+00:00")
    assert "\n" not in line


def test_request_id_is_taken_from_context():
    token = request_id_var.set("req-123")
    try:
        payload = json.loads(JsonFormatter().format(make_record()))
    finally:
        request_id_var.reset(token)

    assert payload["request_id"] == "req-123"


def test_request_id_is_null_outside_a_request():
    payload = json.loads(JsonFormatter().format(make_record()))

    assert payload["request_id"] is None


def test_extra_fields_are_included():
    payload = json.loads(JsonFormatter().format(make_record(status=200, latency_ms=12.5)))

    assert payload["status"] == 200
    assert payload["latency_ms"] == 12.5


def test_exceptions_are_serialised():
    try:
        raise ValueError("boom")
    except ValueError:
        record = make_record("failed", exc_info=sys.exc_info())

    payload = json.loads(JsonFormatter().format(record))

    assert "ValueError: boom" in payload["exception"]


@pytest.mark.usefixtures("restore_root_logger")
def test_configure_logging_installs_one_json_handler():
    configure_logging("WARNING")

    root = logging.getLogger()
    assert len(root.handlers) == 1
    assert isinstance(root.handlers[0].formatter, JsonFormatter)
    assert root.level == logging.WARNING
