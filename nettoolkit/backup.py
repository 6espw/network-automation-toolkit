"""Create, find and compare timestamped configuration backups."""

import difflib
import logging
import os
from datetime import datetime, timezone
from pathlib import Path

from nettoolkit.errors import BackupError
from nettoolkit.ssh_client import open_session, run_command

logger = logging.getLogger(__name__)


def read_configuration(device):
    """Read every configuration file listed for a device over SSH."""
    sections = []
    with open_session(device) as connection:
        for file in device.config_files:
            content = run_command(connection, f"cat {file}").output
            sections.append(f"### {file}\n{content}\n")
    return "\n".join(sections)


def save_backup(device_name, configuration, backup_dir, now=None):
    """Save a private backup file and never overwrite an existing one."""
    now = now or datetime.now(timezone.utc)
    device_dir = Path(backup_dir) / device_name
    path = device_dir / f"{now.strftime('%Y%m%dT%H%M%S.%fZ')}.cfg"
    try:
        device_dir.mkdir(parents=True, exist_ok=True)
        # O_EXCL makes this fail if the file already exists.
        descriptor = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(descriptor, "w", encoding="utf-8") as file:
            file.write(configuration)
    except OSError as error:
        raise BackupError(f"Cannot save the backup for {device_name}: {error}") from error
    logger.info("Saved backup %s", path)
    return path


def backup_device(device, backup_dir):
    return save_backup(device.name, read_configuration(device), backup_dir)


def list_backups(device_name, backup_dir):
    """Return backups from oldest to newest. Timestamps sort by name."""
    return sorted((Path(backup_dir) / device_name).glob("*.cfg"))


def read_backup(path):
    try:
        return path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError) as error:
        raise BackupError(f"Cannot read backup {path}: {error}") from error


def diff_text(old, new, old_name, new_name):
    """Return a unified diff, or an empty string if nothing changed."""
    return "\n".join(
        difflib.unified_diff(
            old.splitlines(), new.splitlines(), old_name, new_name, lineterm=""
        )
    )


def compare_device(device, backup_dir, live=False):
    """Compare the last two backups, or the latest backup with the device."""
    backups = list_backups(device.name, backup_dir)
    needed = 1 if live else 2
    if len(backups) < needed:
        raise BackupError(
            f"{device.name}: found {len(backups)} backup(s), but this needs {needed}."
        )

    if live:
        old_path, new_name = backups[-1], "live configuration"
        new = read_configuration(device)
    else:
        old_path, new_path = backups[-2:]
        new_name, new = new_path.name, read_backup(new_path)

    diff = diff_text(read_backup(old_path), new, old_path.name, new_name)
    return {
        "device": device.name,
        "old": old_path.name,
        "new": new_name,
        "changed": bool(diff),
        "diff": diff,
    }
