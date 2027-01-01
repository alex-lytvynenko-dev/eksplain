"""Reaching a cluster on the host from inside the container."""

from __future__ import annotations

import pytest
from kubernetes import client

from eksplain.collectors import host_access


def _configure(
    monkeypatch: pytest.MonkeyPatch, server: str, reachable: set[str], in_container: bool = True
) -> client.Configuration:
    if in_container:
        monkeypatch.setenv("EKSPLAIN_IN_CONTAINER", "1")
    else:
        monkeypatch.delenv("EKSPLAIN_IN_CONTAINER", raising=False)
    monkeypatch.setattr(host_access, "_connects", lambda host, port: host in reachable)
    configuration = client.Configuration()
    configuration.host = server
    host_access.reach_host_cluster(configuration)
    return configuration


@pytest.mark.parametrize(
    ("server", "verified_as"),
    [("https://127.0.0.1:6443", "127.0.0.1"), ("https://0.0.0.0:6443", "localhost")],
)
def test_loopback_goes_to_the_host(
    monkeypatch: pytest.MonkeyPatch, server: str, verified_as: str
) -> None:
    configuration = _configure(monkeypatch, server, {"host.docker.internal"})
    assert configuration.host == "https://host.docker.internal:6443"
    assert configuration.tls_server_name == verified_as


@pytest.mark.parametrize(
    ("server", "reachable", "in_container"),
    [
        ("https://127.0.0.1:6443", {"127.0.0.1", "host.docker.internal"}, True),
        ("https://127.0.0.1:6443", set(), True),
        ("https://10.0.0.5:6443", {"host.docker.internal"}, True),
        ("https://127.0.0.1:6443", {"host.docker.internal"}, False),
    ],
)
def test_other_addresses_stay(
    monkeypatch: pytest.MonkeyPatch, server: str, reachable: set[str], in_container: bool
) -> None:
    configuration = _configure(monkeypatch, server, reachable, in_container)
    assert configuration.host == server
