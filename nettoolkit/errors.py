"""Errors that the CLI shows as short messages instead of tracebacks."""


class ToolkitError(Exception):
    """Base class for expected errors."""


class InventoryError(ToolkitError):
    """The inventory is missing or invalid."""


class SafetyError(ToolkitError):
    """The operation would leave the approved lab."""


class DeviceConnectionError(ToolkitError):
    """An SSH connection could not be opened."""


class CommandError(ToolkitError):
    """A command failed on a device."""


class BackupError(ToolkitError):
    """A backup could not be found, read or saved."""


class AnsibleError(ToolkitError):
    """Ansible could not be started."""
