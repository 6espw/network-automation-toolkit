import os

import pytest

from nettoolkit import PROJECT_DIR, RUNTIME_DIR
from nettoolkit.inventory import load_inventory

# Keep pytest's temporary files inside the project.
RUNTIME_DIR.mkdir(exist_ok=True)
os.environ["PYTEST_DEBUG_TEMPROOT"] = str(RUNTIME_DIR)


@pytest.fixture
def devices():
    return load_inventory(PROJECT_DIR / "inventory" / "lab.yml")


@pytest.fixture
def device(devices):
    return devices[0]
