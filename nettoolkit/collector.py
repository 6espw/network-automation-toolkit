"""Collect device information and interface status."""

import json
import logging

from nettoolkit.errors import CommandError, ToolkitError
from nettoolkit.ssh_client import open_session, run_command

logger = logging.getLogger(__name__)


def parse_os_name(text):
    for line in text.splitlines():
        if line.startswith("PRETTY_NAME="):
            return line.split("=", 1)[1].strip().strip('"')
    return "unknown"


def parse_interfaces(text):
    """Convert the JSON output of 'ip -j address show'."""
    try:
        data = json.loads(text)
        return [
            {
                "name": item["ifname"],
                "state": item.get("operstate", "UNKNOWN"),
                "mac": item.get("address", ""),
                "mtu": item.get("mtu"),
                "addresses": [
                    f"{address['local']}/{address['prefixlen']}"
                    for address in item.get("addr_info", [])
                ],
            }
            for item in data
        ]
    except (json.JSONDecodeError, KeyError, TypeError, AttributeError) as error:
        raise CommandError("The interface data could not be read.") from error


def read_interfaces(connection):
    return parse_interfaces(run_command(connection, "ip -j address show").output)


def collect_device(device):
    """Collect from one device. An error is returned as part of the result."""
    result = {
        "device": device.name,
        "display_name": device.display_name,
        "description": device.description,
        "host": device.host,
        "role": device.role,
        "location": device.location,
        "success": False,
        "error": None,
        "info": {},
        "interfaces": [],
    }
    try:
        with open_session(device) as connection:
            uptime = run_command(connection, "cat /proc/uptime").output
            result["info"] = {
                "hostname": run_command(connection, "hostname").output,
                "os": parse_os_name(run_command(connection, "cat /etc/os-release").output),
                "kernel": run_command(connection, "uname -sr").output,
                # Containers share the host's kernel, so this is the host's uptime.
                "kernel_uptime_seconds": int(float(uptime.split()[0])),
            }
            result["interfaces"] = read_interfaces(connection)
            result["success"] = True
    except ToolkitError as error:
        logger.error("Collection failed for %s: %s", device.name, error)
        result["error"] = str(error)
    except (IndexError, ValueError):
        logger.error("Collection failed for %s: unexpected uptime output", device.name)
        result["error"] = "The device returned unexpected uptime data."
    return result
