"""Test a copy of lab.sh with a fake docker command. Real Docker is never used."""

import os
import shutil
import subprocess

import pytest

from nettoolkit import PROJECT_DIR

FAKE_DOCKER = """#!/bin/bash
echo "$*" >> "$FAKE_LOG"
case "$1 $2" in
    "ps -a") printf '%b' "$FAKE_CONTAINERS" ;;
    "network ls") printf '%b' "$FAKE_NETWORKS" ;;
    exec*) echo "ssh-ed25519 FAKEKEY" ;;
esac
"""

ALL_CONTAINERS = "nat-lab-core-r1\\nnat-lab-dist-r2\\nnat-lab-access-r3\\n"
NETWORK = "nat-lab-net\\n"


@pytest.mark.parametrize(
    "containers, networks, expected",
    [
        (ALL_CONTAINERS, NETWORK, "start"),
        ("", "", "create"),
        ("other-project\\n", "other-network\\n", "create"),
        ("nat-lab-core-r1\\n", NETWORK, "refuse"),
        (ALL_CONTAINERS, "", "refuse"),
        ("", NETWORK, "refuse"),
    ],
)
def test_up_never_replaces_the_lab(tmp_path, containers, networks, expected):
    (tmp_path / "lab").mkdir()
    (tmp_path / "bin").mkdir()
    shutil.copy(PROJECT_DIR / "lab" / "lab.sh", tmp_path / "lab")
    (tmp_path / "lab" / "check_subnet.py").write_text("print('fake subnet check')\n")
    docker = tmp_path / "bin" / "docker"
    docker.write_text(FAKE_DOCKER)
    docker.chmod(0o755)
    log = tmp_path / "docker.log"
    environment = {
        "PATH": f"{tmp_path / 'bin'}:{os.environ['PATH']}",
        "FAKE_LOG": str(log),
        "FAKE_CONTAINERS": containers,
        "FAKE_NETWORKS": networks,
    }
    result = subprocess.run(
        ["bash", str(tmp_path / "lab" / "lab.sh"), "up"],
        env=environment, capture_output=True, text=True,
    )

    calls = log.read_text().splitlines()
    started = [call for call in calls if call.startswith("start ")]
    composed = [call for call in calls if call.startswith("compose ")]
    assert (result.returncode == 0) is (expected != "refuse"), result.stderr
    assert bool(started) is (expected == "start")
    assert bool(composed) is (expected == "create")
    assert ("fake subnet check" in result.stdout) is (expected == "create")
    if composed:
        assert composed[0].endswith("up -d --no-build --no-recreate")
    if expected == "refuse":
        assert "Nothing was changed" in result.stderr
    assert not any(word in calls_text for calls_text in calls for word in (" rm", "down", "kill"))
