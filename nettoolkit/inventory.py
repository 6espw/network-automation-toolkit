"""Load and validate the YAML device inventory."""

import re
from dataclasses import dataclass
from pathlib import Path

import yaml

from nettoolkit.errors import InventoryError, SafetyError
from nettoolkit.safety import check_target

SUPPORTED_DEVICE_TYPES = {"linux"}
REQUIRED_FIELDS = {"name", "host", "device_type", "port", "username", "config_files"}
OPTIONAL_FIELDS = {"role", "location", "display_name", "description"}
ALLOWED_FIELDS = REQUIRED_FIELDS | OPTIONAL_FIELDS
CREDENTIAL_FIELDS = {"password", "passphrase", "secret", "token", "private_key"}

# Names are used in file names and Ansible, so only simple values are allowed.
NAME_PATTERN = re.compile(r"[a-z0-9][a-z0-9-]{0,62}")
TEXT_PATTERN = re.compile(r"[A-Za-z0-9][A-Za-z0-9_-]{0,62}")
DISPLAY_NAME_PATTERN = re.compile(r"[A-Z0-9][A-Z0-9-]{0,62}")
CONFIG_FILE_PATTERN = re.compile(r"/etc/netnode/[A-Za-z0-9_-][A-Za-z0-9._-]*")


@dataclass(frozen=True)
class Device:
    name: str
    host: str
    device_type: str
    port: int
    username: str
    config_files: tuple
    role: str = "unassigned"
    location: str = "unassigned"
    # Used only in reports, never for connections, file names or Ansible.
    display_name: str = ""
    description: str = ""


def load_inventory(path):
    """Return the devices, or raise one error that lists every problem."""
    path = Path(path)
    try:
        data = yaml.safe_load(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        raise InventoryError(f"Inventory file not found: {path}") from None
    except (OSError, UnicodeDecodeError) as error:
        raise InventoryError(f"Cannot read inventory {path}: {error}") from error
    except yaml.YAMLError as error:
        # The full YAML error can quote file contents, so show only the line.
        mark = getattr(error, "problem_mark", None)
        where = f" near line {mark.line + 1}" if mark else ""
        raise InventoryError(f"Invalid YAML in {path}{where}.") from None

    if not isinstance(data, dict):
        raise InventoryError("The inventory must contain a 'devices' list.")

    defaults = data.get("defaults") or {}
    entries = data.get("devices")
    if not isinstance(defaults, dict):
        raise InventoryError("'defaults' must be a set of fields.")
    if not isinstance(entries, list) or not entries:
        raise InventoryError("'devices' must be a list with at least one device.")

    problems = []
    devices = []
    for number, entry in enumerate(entries, start=1):
        if not isinstance(entry, dict):
            problems.append(f"device {number}: must be a set of fields")
            continue
        values = {**defaults, **entry}
        label = f"device {number} ({values.get('name', 'unnamed')})"
        device_problems = validate_device(values)
        if device_problems:
            problems.extend(f"{label}: {problem}" for problem in device_problems)
        else:
            values["config_files"] = tuple(values["config_files"])
            devices.append(Device(**values))

    for field in ("name", "host"):
        values = [getattr(device, field) for device in devices]
        for value in sorted({value for value in values if values.count(value) > 1}):
            problems.append(f"duplicate {field}: {value}")

    if problems:
        raise InventoryError("Invalid inventory:\n  - " + "\n  - ".join(problems))
    return devices


def validate_device(values):
    """Return a list of problems. Field values are never echoed for credentials."""
    fields = {str(field) for field in values}
    if fields & CREDENTIAL_FIELDS:
        return ["credentials are not allowed in the inventory; use the lab SSH key"]

    problems = []
    missing = REQUIRED_FIELDS - fields
    unknown = fields - ALLOWED_FIELDS
    if missing:
        problems.append("missing fields: " + ", ".join(sorted(missing)))
    if unknown:
        problems.append("unknown fields: " + ", ".join(sorted(unknown)))
    if missing or unknown:
        return problems

    if not is_match(NAME_PATTERN, values["name"]):
        problems.append("name must use lowercase letters, digits and hyphens")
    if values["device_type"] not in sorted(SUPPORTED_DEVICE_TYPES):
        problems.append("device_type must be: " + ", ".join(sorted(SUPPORTED_DEVICE_TYPES)))
    for field in ("username", "role", "location"):
        if field in values and not is_match(TEXT_PATTERN, values[field]):
            problems.append(f"{field} must use letters, digits, '_' and '-'")

    if "display_name" in values and not is_match(DISPLAY_NAME_PATTERN, values["display_name"]):
        problems.append("display_name must use capital letters, digits and hyphens")
    description = values.get("description", "")
    if not isinstance(description, str) or len(description) > 200 or not description.isprintable():
        problems.append("description must be one line of up to 200 characters")

    if not isinstance(values["host"], str) or type(values["port"]) is not int:
        problems.append("host must be text and port must be a whole number")
    else:
        try:
            check_target(values["host"], values["port"])
        except SafetyError as error:
            problems.append(str(error))

    files = values["config_files"]
    if not isinstance(files, list) or not files:
        problems.append("config_files must be a list with at least one file")
    elif not all(is_match(CONFIG_FILE_PATTERN, file) for file in files):
        problems.append("config_files may only contain files directly in /etc/netnode/")
    elif len(set(files)) != len(files):
        problems.append("config_files contains duplicates")
    return problems


def is_match(pattern, value):
    return isinstance(value, str) and pattern.fullmatch(value) is not None


def select_devices(devices, names):
    """Return the named devices, or all devices if no names are given."""
    if not names:
        return devices
    unknown = sorted(set(names) - {device.name for device in devices})
    if unknown:
        raise InventoryError("Unknown device: " + ", ".join(unknown))
    return [device for device in devices if device.name in names]
