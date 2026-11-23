"""Test harness: every test runs with the network blocked."""

from __future__ import annotations

import socket

import pytest

_BLOCKED = "network blocked in tests"


def _is_unix(sock: socket.socket) -> bool:
    af_unix = getattr(socket, "AF_UNIX", None)
    return af_unix is not None and sock.family == af_unix


@pytest.fixture(autouse=True)
def _block_network(monkeypatch: pytest.MonkeyPatch) -> None:
    real_connect = socket.socket.connect
    real_connect_ex = socket.socket.connect_ex

    def guarded_connect(self: socket.socket, address, *args, **kwargs):
        if _is_unix(self):
            return real_connect(self, address, *args, **kwargs)
        raise RuntimeError(_BLOCKED)

    def guarded_connect_ex(self: socket.socket, address, *args, **kwargs):
        if _is_unix(self):
            return real_connect_ex(self, address, *args, **kwargs)
        raise RuntimeError(_BLOCKED)

    def guarded_create_connection(*args, **kwargs):
        # create_connection only ever builds AF_INET / AF_INET6 sockets.
        raise RuntimeError(_BLOCKED)

    monkeypatch.setattr(socket.socket, "connect", guarded_connect)
    monkeypatch.setattr(socket.socket, "connect_ex", guarded_connect_ex)
    monkeypatch.setattr(socket, "create_connection", guarded_create_connection)
