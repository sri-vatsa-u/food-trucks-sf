from dataclasses import dataclass

from app.infrastructure.event_bus import InMemoryEventBus


@dataclass
class Ping:
    value: int


@dataclass
class Pong:
    value: int


def test_events_are_delivered_to_handlers_of_their_type_only():
    bus = InMemoryEventBus()
    pings, pongs = [], []
    bus.subscribe(Ping, pings.append)
    bus.subscribe(Pong, pongs.append)

    bus.publish(Ping(1))

    assert pings == [Ping(1)]
    assert pongs == []


def test_events_without_subscribers_are_ignored():
    InMemoryEventBus().publish(Ping(1))


def test_a_failing_handler_does_not_stop_the_others(caplog):
    bus = InMemoryEventBus()
    received = []

    def broken(event: Ping) -> None:
        raise RuntimeError("boom")

    bus.subscribe(Ping, broken)
    bus.subscribe(Ping, received.append)

    bus.publish(Ping(1))

    assert received == [Ping(1)]
    (record,) = [r for r in caplog.records if r.getMessage() == "event handler failed"]
    assert record.event == "Ping"
    assert "broken" in record.handler
    assert record.exc_info is not None
