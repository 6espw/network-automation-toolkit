"""Safety checks that keep every connection inside the Docker lab."""

import ipaddress
import socket

from nettoolkit.errors import SafetyError

LAB_NETWORK = ipaddress.ip_network("172.30.99.0/28")
LAB_SSH_PORT = 2222

# The first three are lab nodes. The last is unused, for offline-device tests.
APPROVED_HOSTS = frozenset({"172.30.99.2", "172.30.99.3", "172.30.99.4", "172.30.99.14"})


def check_target(host, port):
    """Allow only exact, approved IP addresses on the lab SSH port."""
    if host not in APPROVED_HOSTS:
        raise SafetyError(f"Target '{host}' is not an approved lab address.")
    if port != LAB_SSH_PORT:
        raise SafetyError(f"Port {port} is not allowed. Use lab port {LAB_SSH_PORT}.")


def check_lab_route(host, port):
    """Refuse to connect if traffic would not leave through the lab network.

    If the Docker network is missing, the default gateway could receive the
    traffic. Connecting a UDP socket sends no packets: it only asks the
    operating system which local address it would use.
    """
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as probe:
            probe.connect((host, port))
            source_address = probe.getsockname()[0]
    except OSError as error:
        raise SafetyError(f"There is no route to the lab: {error}") from error

    if ipaddress.ip_address(source_address) not in LAB_NETWORK:
        raise SafetyError(
            "The lab network is not available, so no connection was attempted. "
            "Start it with: lab/lab.sh up"
        )


def check_device(device):
    """Run both checks. Call this immediately before any network access."""
    check_target(device.host, device.port)
    check_lab_route(device.host, device.port)
