"""In-process, synchronous event bus implementing the `EventPublisher` port.

Handlers are isolated from each other: if one raises, the error is logged and the rest
still run, so a buggy subscriber cannot break the publisher. For a single process this
is all that is needed; the `EventPublisher` port lets it be swapped for a real message
broker (Redis streams, SNS/SQS, Kafka) if the service ever ran as several instances.
"""

import logging
from collections import defaultdict
from collections.abc import Callable
from typing import Any, TypeVar

logger = logging.getLogger(__name__)

E = TypeVar("E")
Handler = Callable[[Any], None]


class InMemoryEventBus:
    def __init__(self) -> None:
        self._handlers: dict[type, list[Handler]] = defaultdict(list)

    def subscribe(self, event_type: type[E], handler: Callable[[E], None]) -> None:
        self._handlers[event_type].append(handler)

    def publish(self, event: object) -> None:
        for handler in list(self._handlers.get(type(event), ())):
            try:
                handler(event)
            except Exception:
                logger.exception(
                    "event handler failed",
                    extra={"event": type(event).__name__, "handler": _describe(handler)},
                )


def _describe(handler: Handler) -> str:
    return getattr(handler, "__qualname__", None) or repr(handler)
