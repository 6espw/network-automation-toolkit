"""Network Automation Toolkit."""

from pathlib import Path

__version__ = "1.0.0"

PROJECT_DIR = Path(__file__).resolve().parent.parent
RUNTIME_DIR = PROJECT_DIR / ".runtime"
PRIVATE_KEY_FILE = RUNTIME_DIR / "ssh" / "lab_key"
KNOWN_HOSTS_FILE = RUNTIME_DIR / "ssh" / "known_hosts"
