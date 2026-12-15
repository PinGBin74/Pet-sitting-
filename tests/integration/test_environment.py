"""The broker and the cache the integration tests get are real and reachable.

Checked with bare sockets on purpose: the client libraries arrive with the
adapters (ЛР 6А, steps 3-4), and the test fixtures must already work by then.
"""

import socket
from urllib.parse import urlsplit


def _exchange(url: str, payload: bytes) -> bytes:
    address = urlsplit(url)
    with socket.create_connection((address.hostname, address.port), timeout=5) as connection:
        connection.sendall(payload)
        return connection.recv(64)


def test_cache_answers_ping(cache_url: str) -> None:
    assert _exchange(cache_url, b"PING\r\n") == b"+PONG\r\n"


def test_broker_speaks_amqp(broker_url: str) -> None:
    # AMQP 0-9-1 handshake: the broker answers the protocol header with Connection.Start,
    # a method frame (type 1) on channel 0 of class 10, method 10.
    reply = _exchange(broker_url, b"AMQP\x00\x00\x09\x01")

    assert reply[0] == 1
    assert reply[7:11] == b"\x00\x0a\x00\x0a"
