"""Step-by-step diagnostics with troubleshooting hints."""

import logging

from nettoolkit.collector import read_interfaces
from nettoolkit.errors import ToolkitError
from nettoolkit.reachability import check_reachability
from nettoolkit.safety import check_target
from nettoolkit.ssh_client import open_session, run_command

logger = logging.getLogger(__name__)


def make_check(name, passed, details, hint=""):
    return {
        "check": name,
        "status": "PASS" if passed else "FAIL",
        "details": details,
        "hint": "" if passed else hint,
    }


def check_interfaces(connection):
    """Every interface except loopback should be up."""
    interfaces = [item for item in read_interfaces(connection) if item["name"] != "lo"]
    down = [item["name"] for item in interfaces if item["state"] != "UP"]
    if not interfaces:
        details = "no network interfaces found"
    elif down:
        details = "not up: " + ", ".join(down)
    else:
        details = f"{len(interfaces)} up"
    return make_check(
        "Interfaces",
        bool(interfaces) and not down,
        details,
        "Check the node's network settings with: lab/lab.sh status",
    )


def check_peer(connection, peer):
    """Ping one approved lab device from inside another."""
    check_target(peer.host, peer.port)
    result = run_command(connection, f"ping -c 2 -W 1 {peer.host}", check=False)
    return make_check(
        f"Ping {peer.name}",
        result.exit_code == 0,
        "reply received" if result.exit_code == 0 else f"exit code {result.exit_code}",
        f"Check that {peer.name} is running and connected to nat-lab-net.",
    )


def diagnose_device(device, all_devices):
    """Stop at the first failed layer, because later checks depend on it."""
    tcp = check_reachability(device)
    checks = [
        make_check(
            "TCP port",
            tcp["reachable"],
            f"{tcp['latency_ms']} ms" if tcp["reachable"] else tcp["error"],
            "Check that the node is running with: lab/lab.sh status",
        )
    ]
    if tcp["reachable"]:
        step = "SSH login"
        try:
            with open_session(device) as connection:
                checks.append(make_check(step, True, "key and host key accepted"))
                step = "Interfaces"
                checks.append(check_interfaces(connection))
                step = "Ping peers"
                for peer in all_devices:
                    if peer.name != device.name:
                        checks.append(check_peer(connection, peer))
        except ToolkitError as error:
            logger.error("Diagnostics failed for %s: %s", device.name, error)
            hint = "Check the node's messages with: lab/lab.sh logs"
            checks.append(make_check(step, False, str(error), hint))

    healthy = all(check["status"] == "PASS" for check in checks)
    return {"device": device.name, "healthy": healthy, "checks": checks}
