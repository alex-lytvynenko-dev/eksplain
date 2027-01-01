"""Reach a cluster on the user's computer from inside a container.

kind, minikube, k3d and Docker Desktop write `https://127.0.0.1:<port>` into the
kubeconfig. Inside a container that address is the container itself. Docker Desktop
(macOS, Windows) gives the computer the name host.docker.internal, so connect there and
still verify the certificate against the address in the kubeconfig.
"""

from __future__ import annotations

import os
import socket
from urllib.parse import urlsplit

import structlog
from kubernetes import client

logger = structlog.get_logger(__name__)

HOST_NAME = "host.docker.internal"
# kubernetes.docker.internal is Docker Desktop's own cluster: it means loopback on the host.
_LOOPBACK = {"127.0.0.1", "localhost", "::1", "0.0.0.0", "kubernetes.docker.internal"}


def _connects(host: str, port: int) -> bool:
    try:
        with socket.create_connection((host, port), timeout=2):
            return True
    except OSError:
        return False


def reach_host_cluster(configuration: client.Configuration) -> None:
    """Point a loopback API server address at the host, if only the host answers."""
    # Set in the image. Outside a container, loopback already means this computer.
    if not os.environ.get("EKSPLAIN_IN_CONTAINER"):
        return
    url = urlsplit(configuration.host)
    server = url.hostname
    if server not in _LOOPBACK:
        return
    port = url.port or 443
    # With `--network host` the address works as it is.
    if _connects(server, port) or not _connects(HOST_NAME, port):
        return
    configuration.host = url._replace(netloc=f"{HOST_NAME}:{port}").geturl()
    # Certificates name 127.0.0.1 and localhost, not 0.0.0.0.
    configuration.tls_server_name = "localhost" if server == "0.0.0.0" else server
    logger.info("cluster_reached_through_host", server=server, port=port)
