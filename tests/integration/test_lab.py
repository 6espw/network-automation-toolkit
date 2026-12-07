"""REAL integration tests: SSH and Ansible against the running Docker lab.

Nothing here is mocked. Some tests use a wrong key or an unused address to
cause real errors. If the lab is not running, the tests fail, not skip.
"""

import json
import subprocess
import uuid
from dataclasses import replace

import paramiko
import pytest

from nettoolkit import PROJECT_DIR, ssh_client
from nettoolkit.ansible_runner import run_playbook
from nettoolkit.backup import backup_device, compare_device, read_configuration
from nettoolkit.collector import collect_device
from nettoolkit.diagnostics import diagnose_device
from nettoolkit.errors import CommandError, DeviceConnectionError
from nettoolkit.inventory import load_inventory
from nettoolkit.reachability import check_all, run_concurrently
from nettoolkit.reports import build_report, write_reports
from nettoolkit.safety import check_device

pytestmark = pytest.mark.integration


@pytest.fixture(scope="module", autouse=True)
def lab_must_be_running():
    devices = load_inventory(PROJECT_DIR / "inventory" / "lab.yml")
    for device in devices:
        check_device(device)
    offline = [result["device"] for result in check_all(devices) if not result["reachable"]]
    if offline:
        pytest.fail(f"Lab nodes are offline: {offline}. Run: lab/lab.sh up")


@pytest.fixture
def offline_device():
    path = PROJECT_DIR / "inventory" / "lab-with-offline-node.yml"
    return next(item for item in load_inventory(path) if item.name == "offline-r9")


@pytest.fixture
def wrong_key(tmp_path):
    path = tmp_path / "wrong_key"
    subprocess.run(
        ["ssh-keygen", "-q", "-t", "ed25519", "-N", "", "-f", str(path)], check=True
    )
    return path


def new_change_id():
    """Use a different ID each time, so applying it always makes a change."""
    return f"TEST-{uuid.uuid4().int % 1_000_000}"


def read_ssh_banner(device):
    """Log in with the lab key, check the host key and return the banner."""
    with paramiko.SSHClient() as client:
        client.load_host_keys(str(ssh_client.KNOWN_HOSTS_FILE))
        client.set_missing_host_key_policy(paramiko.RejectPolicy())
        client.connect(
            device.host,
            device.port,
            device.username,
            pkey=paramiko.Ed25519Key.from_private_key_file(str(ssh_client.PRIVATE_KEY_FILE)),
            look_for_keys=False,
            allow_agent=False,
            timeout=5,
        )
        return client.get_transport().get_banner().decode()


def test_collects_real_data_from_every_node(devices):
    results = run_concurrently(collect_device, devices)
    for device, result in zip(devices, results):
        assert result["success"], result["error"]
        assert result["info"]["hostname"] == device.name
        assert result["info"]["os"].startswith("Alpine Linux")
        eth0 = next(item for item in result["interfaces"] if item["name"] == "eth0")
        assert eth0["state"] == "UP"
        assert f"{device.host}/28" in eth0["addresses"]


def test_unused_address_is_unreachable(device, offline_device):
    online, offline = check_all([device, offline_device], timeout=1)
    assert online["reachable"] is True
    assert offline["reachable"] is False
    assert offline["error"]


def test_wrong_client_key_is_rejected(monkeypatch, device, wrong_key):
    monkeypatch.setattr(ssh_client, "PRIVATE_KEY_FILE", wrong_key)
    with pytest.raises(DeviceConnectionError, match="SSH authentication failed"):
        with ssh_client.open_session(device):
            pass


def test_wrong_host_key_is_rejected(monkeypatch, tmp_path, device, wrong_key):
    public_key = wrong_key.with_suffix(".pub").read_text().split()[:2]
    known_hosts = tmp_path / "known_hosts"
    known_hosts.write_text(f"[{device.host}]:{device.port} {' '.join(public_key)}\n")
    monkeypatch.setattr(ssh_client, "KNOWN_HOSTS_FILE", known_hosts)
    with pytest.raises(DeviceConnectionError, match="does not match the saved key"):
        with ssh_client.open_session(device):
            pass


def test_unknown_host_key_is_rejected(monkeypatch, tmp_path, device):
    known_hosts = tmp_path / "known_hosts"
    known_hosts.write_text("")
    monkeypatch.setattr(ssh_client, "KNOWN_HOSTS_FILE", known_hosts)
    with pytest.raises(DeviceConnectionError, match="host key is not trusted"):
        with ssh_client.open_session(device):
            pass


def test_missing_remote_file_does_not_create_a_backup(device, tmp_path):
    broken = replace(device, config_files=("/etc/netnode/missing.conf",))
    with pytest.raises(CommandError, match="exit code 1"):
        backup_device(broken, tmp_path)
    assert list(tmp_path.rglob("*.cfg")) == []


def test_diagnostics_for_healthy_and_offline_devices(devices, device, offline_device):
    healthy = diagnose_device(device, devices)
    assert healthy["healthy"], healthy["checks"]
    assert len(healthy["checks"]) == 5

    offline = diagnose_device(offline_device, devices)
    assert offline["healthy"] is False

    # From inside a real node, pinging the unused address must also fail.
    with_offline_peer = diagnose_device(device, [device, offline_device])
    assert with_offline_peer["checks"][-1]["check"] == "Ping offline-r9"
    assert with_offline_peer["checks"][-1]["status"] == "FAIL"


def test_complete_change_workflow(device, tmp_path):
    """Back up, preview, apply, verify, detect the change and apply it again."""
    change_id = new_change_id()
    before = read_configuration(device)
    backup_device(device, tmp_path)

    preview = run_playbook("baseline", [device], change_id)
    assert preview.returncode == 0, preview.stdout + preview.stderr
    assert f"+change_id={change_id}" in preview.stdout
    assert read_configuration(device) == before

    not_applied = run_playbook("verify", [device], change_id)
    assert not_applied.returncode != 0
    assert "does not match the expected baseline" in not_applied.stdout

    applied = run_playbook("baseline", [device], change_id, apply=True)
    assert applied.returncode == 0, applied.stdout + applied.stderr
    assert "changed=2" in applied.stdout

    assert compare_device(device, tmp_path, live=True)["changed"] is True
    backup_device(device, tmp_path)
    comparison = compare_device(device, tmp_path)
    assert comparison["changed"] is True
    assert f"+change_id={change_id}" in comparison["diff"]
    assert compare_device(device, tmp_path, live=True)["changed"] is False

    verified = run_playbook("verify", [device], change_id)
    assert verified.returncode == 0, verified.stdout + verified.stderr
    assert change_id in read_ssh_banner(device)

    repeated = run_playbook("baseline", [device], change_id, apply=True)
    assert repeated.returncode == 0, repeated.stdout + repeated.stderr
    assert "changed=0" in repeated.stdout


def test_live_report_contains_real_results(device, offline_device, tmp_path):
    results = run_concurrently(collect_device, [device, offline_device])
    json_path, html_path = write_reports(build_report(results, "live-ssh"), tmp_path)
    report = json.loads(json_path.read_text())
    assert report["data_source"] == "live-ssh"
    assert report["summary"] == {"total": 2, "successful": 1, "failed": 1}
    assert "REAL DATA" in html_path.read_text()
