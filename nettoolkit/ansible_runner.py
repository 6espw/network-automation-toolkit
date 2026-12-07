"""Run the project's Ansible playbooks on validated lab devices."""

import json
import logging
import os
import re
import shlex
import subprocess
import sys
from pathlib import Path

from nettoolkit import KNOWN_HOSTS_FILE, PRIVATE_KEY_FILE, PROJECT_DIR, RUNTIME_DIR
from nettoolkit.errors import AnsibleError
from nettoolkit.safety import LAB_NETWORK, check_device

logger = logging.getLogger(__name__)

ANSIBLE_DIR = PROJECT_DIR / "ansible"
PLAYBOOKS = {
    "baseline": ANSIBLE_DIR / "playbooks" / "baseline.yml",
    "verify": ANSIBLE_DIR / "playbooks" / "verify.yml",
}
# Docker gives the host this address on the lab network.
LAB_HOST_ADDRESS = str(LAB_NETWORK.network_address + 1)
CHANGE_ID_PATTERN = re.compile(r"[A-Z]{2,10}-[0-9]{1,6}")


def build_ansible_inventory(devices):
    """Create the Ansible inventory from the devices that were validated."""
    ssh_options = [
        "-F", "/dev/null",  # Ignore the user's SSH configuration.
        "-o", "IdentitiesOnly=yes",
        "-o", "IdentityAgent=none",
        "-o", "StrictHostKeyChecking=yes",
        "-o", f"UserKnownHostsFile={KNOWN_HOSTS_FILE}",
        "-o", "GlobalKnownHostsFile=/dev/null",
        "-o", "ControlMaster=no",
        # Every connection must start from the lab network. If the network is
        # missing, SSH fails before it sends anything.
        "-o", f"BindAddress={LAB_HOST_ADDRESS}",
        # SSH closes a connection that stops responding for about 30 seconds.
        "-o", "ServerAliveInterval=10",
        "-o", "ServerAliveCountMax=3",
    ]
    hosts = {
        device.name: {
            "ansible_host": device.host,
            "ansible_port": device.port,
            "ansible_user": device.username,
            "device_role": device.role,
            "device_location": device.location,
        }
        for device in devices
    }
    variables = {
        "ansible_connection": "ssh",
        "ansible_ssh_private_key_file": str(PRIVATE_KEY_FILE),
        "ansible_ssh_args": shlex.join(ssh_options),
        "ansible_python_interpreter": "/usr/bin/python3",
    }
    return {"lab_nodes": {"hosts": hosts, "vars": variables}}


def ansible_environment():
    """Keep Ansible's files in the project and ignore outside settings."""
    environment = {
        name: value for name, value in os.environ.items() if not name.startswith("ANSIBLE_")
    }
    ansible_home = RUNTIME_DIR / "ansible"
    environment.update(
        ANSIBLE_CONFIG=str(ANSIBLE_DIR / "ansible.cfg"),
        ANSIBLE_HOME=str(ansible_home),
        ANSIBLE_LOCAL_TEMP=str(ansible_home / "tmp"),
    )
    return environment


def run_ansible(command):
    """Run Ansible and never force it to stop.

    subprocess.run() is not used because it kills the program after a timeout
    or Ctrl+C. Ansible also receives Ctrl+C, so wait for it to stop by itself.
    """
    process = subprocess.Popen(
        command,
        cwd=ANSIBLE_DIR,
        env=ansible_environment(),
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    )
    try:
        stdout, stderr = process.communicate()
    except KeyboardInterrupt:
        logger.warning("Interrupted. Waiting for Ansible to stop.")
        process.communicate()
        raise
    return subprocess.CompletedProcess(command, process.returncode, stdout, stderr)


def run_playbook(name, devices, change_id, apply=False):
    """Run a playbook. Nothing changes on a device unless apply is True."""
    if not CHANGE_ID_PATTERN.fullmatch(change_id):
        raise AnsibleError("The change ID must look like LAB-001.")
    if apply and name != "baseline":
        raise AnsibleError("Only the baseline playbook can apply changes.")
    for device in devices:
        check_device(device)

    program = Path(sys.executable).parent / "ansible-playbook"
    if not program.is_file():
        raise AnsibleError("ansible-playbook was not found. Use the project's .venv.")

    inventory_file = RUNTIME_DIR / "ansible" / "inventory.json"
    inventory_file.parent.mkdir(parents=True, exist_ok=True)
    inventory_file.write_text(
        json.dumps(build_ansible_inventory(devices), indent=2), encoding="utf-8"
    )

    command = [str(program), "-i", str(inventory_file), str(PLAYBOOKS[name])]
    command += ["--extra-vars", json.dumps({"change_id": change_id})]
    if not apply:
        command += ["--check", "--diff"]

    logger.info("Running playbook %s (apply=%s, change=%s)", name, apply, change_id)
    try:
        result = run_ansible(command)
    except OSError as error:
        raise AnsibleError(f"Ansible could not start: {error}") from error
    logger.info("Playbook %s finished with exit code %s", name, result.returncode)
    return result
