"""SSH sessions using Netmiko, the lab key and verified host keys."""

import logging
import re
from contextlib import contextmanager
from dataclasses import dataclass

import paramiko
from netmiko import ConnectHandler
from netmiko.exceptions import (
    NetmikoAuthenticationException,
    NetmikoBaseException,
    NetmikoTimeoutException,
)

from nettoolkit import KNOWN_HOSTS_FILE, PRIVATE_KEY_FILE
from nettoolkit.errors import CommandError, DeviceConnectionError
from nettoolkit.safety import check_device

logger = logging.getLogger(__name__)

EXIT_CODE_PATTERN = re.compile(r"__EXIT_CODE:(\d+)\s*$")


@dataclass(frozen=True)
class CommandResult:
    output: str
    exit_code: int


def connection_settings(device, private_key):
    return {
        "device_type": device.device_type,
        "host": device.host,
        "port": device.port,
        "username": device.username,
        # Passing the loaded key and use_keys=False stops Paramiko from
        # searching ~/.ssh if the login fails.
        "pkey": private_key,
        "use_keys": False,
        "allow_agent": False,
        # Accept only host keys saved by lab/lab.sh.
        "ssh_strict": True,
        "system_host_keys": False,
        "alt_host_keys": True,
        "alt_key_file": str(KNOWN_HOSTS_FILE),
        "conn_timeout": 5,
    }


@contextmanager
def open_session(device):
    """Open a session to an approved lab device and always close it."""
    check_device(device)
    if not PRIVATE_KEY_FILE.is_file() or not KNOWN_HOSTS_FILE.is_file():
        raise DeviceConnectionError(
            "The lab SSH files are missing. Run: lab/lab.sh build, then lab/lab.sh up"
        )

    logger.info("Opening SSH session to %s", device.name)
    try:
        private_key = paramiko.Ed25519Key.from_private_key_file(str(PRIVATE_KEY_FILE))
        connection = ConnectHandler(**connection_settings(device, private_key))
    except NetmikoAuthenticationException:
        raise DeviceConnectionError(f"{device.name}: SSH authentication failed.") from None
    except NetmikoTimeoutException as error:
        # Netmiko also uses this error for wrong and unknown host keys.
        if "Host key for server" in str(error):
            message = "the SSH host key does not match the saved key. Do not continue."
        elif "known_hosts" in str(error):
            message = "the SSH host key is not trusted. Run lab/lab.sh up again."
        else:
            message = "the SSH connection timed out or was refused."
        raise DeviceConnectionError(f"{device.name}: {message}") from None
    except (NetmikoBaseException, paramiko.SSHException, OSError, ValueError) as error:
        logger.debug("SSH error on %s: %s", device.name, error)
        raise DeviceConnectionError(
            f"{device.name}: SSH connection failed ({type(error).__name__})."
        ) from error

    try:
        yield connection
    finally:
        connection.disconnect()
        logger.info("Closed SSH session to %s", device.name)


def run_command(connection, command, check=True):
    """Run a fixed command and read its real exit code."""
    logger.debug("Running command: %s", command)
    try:
        raw_output = connection.send_command(
            f'{command}; echo "__EXIT_CODE:$?"', read_timeout=20
        )
    except (NetmikoBaseException, paramiko.SSHException, OSError) as error:
        raise CommandError(f"'{command}' failed ({type(error).__name__}).") from error

    match = EXIT_CODE_PATTERN.search(raw_output)
    if match is None:
        raise CommandError(f"'{command}' returned an incomplete response.")

    result = CommandResult(raw_output[: match.start()].strip(), int(match.group(1)))
    if check and result.exit_code != 0:
        raise CommandError(f"'{command}' failed with exit code {result.exit_code}.")
    return result
