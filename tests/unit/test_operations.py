"""Unit tests for device operations. All SSH responses here are mocked."""

import json
import logging
import subprocess
import sys
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import Mock

import pytest

from nettoolkit import ansible_runner, backup, collector, diagnostics, reachability, ssh_client
from nettoolkit.errors import (
    AnsibleError,
    BackupError,
    CommandError,
    DeviceConnectionError,
    SafetyError,
)

IP_JSON = """[{"ifname": "eth0", "operstate": "UP", "address": "02:00:00:00:00:01",
"mtu": 1500, "addr_info": [{"local": "172.30.99.2", "prefixlen": 28}]}]"""


# Reachability

def test_reachability_success_and_failure(monkeypatch, device):
    monkeypatch.setattr(reachability, "check_device", lambda device: None)
    connection = Mock(__enter__=Mock(), __exit__=Mock(return_value=False))
    monkeypatch.setattr(
        reachability.socket, "create_connection", lambda *args, **kwargs: connection
    )
    assert reachability.check_reachability(device)["reachable"] is True

    monkeypatch.setattr(
        reachability.socket, "create_connection", Mock(side_effect=TimeoutError())
    )
    result = reachability.check_reachability(device)
    assert result["reachable"] is False
    assert result["error"] == "timed out"


def test_safety_check_runs_before_any_connection(monkeypatch, device):
    connect = Mock()
    monkeypatch.setattr(reachability.socket, "create_connection", connect)
    monkeypatch.setattr(reachability, "check_device", Mock(side_effect=SafetyError("blocked")))
    with pytest.raises(SafetyError):
        reachability.check_reachability(device)
    connect.assert_not_called()


def test_concurrent_results_keep_inventory_order(devices):
    names = reachability.run_concurrently(lambda device: device.name, devices)
    assert names == ["core-r1", "dist-r2", "access-r3"]


# SSH

def test_ssh_settings_never_use_personal_keys(device):
    key = object()
    settings = ssh_client.connection_settings(device, key)
    assert settings["pkey"] is key
    assert settings["use_keys"] is False
    assert settings["allow_agent"] is False
    assert settings["system_host_keys"] is False
    assert settings["ssh_strict"] is True
    assert "password" not in settings
    assert "ssh_config_file" not in settings


def test_ssh_stops_before_loading_the_key_if_unsafe(monkeypatch, device):
    connect = Mock()
    monkeypatch.setattr(ssh_client, "ConnectHandler", connect)
    monkeypatch.setattr(ssh_client, "check_device", Mock(side_effect=SafetyError("blocked")))
    with pytest.raises(SafetyError):
        with ssh_client.open_session(device):
            pass
    connect.assert_not_called()


def test_command_exit_code_is_checked():
    connection = Mock()
    connection.send_command.return_value = "some text\n__EXIT_CODE:0"
    assert ssh_client.run_command(connection, "hostname").output == "some text"

    connection.send_command.return_value = "No such file\n__EXIT_CODE:1"
    with pytest.raises(CommandError, match="exit code 1"):
        ssh_client.run_command(connection, "cat missing")
    assert ssh_client.run_command(connection, "cat missing", check=False).exit_code == 1

    connection.send_command.return_value = "cut off"
    with pytest.raises(CommandError, match="incomplete"):
        ssh_client.run_command(connection, "hostname")


# Collection

def test_parse_interfaces():
    assert collector.parse_interfaces(IP_JSON) == [
        {
            "name": "eth0",
            "state": "UP",
            "mac": "02:00:00:00:00:01",
            "mtu": 1500,
            "addresses": ["172.30.99.2/28"],
        }
    ]
    for bad_output in ("not json", '[{"mtu": 1}]', '["text"]'):
        with pytest.raises(CommandError):
            collector.parse_interfaces(bad_output)


def test_collection_error_becomes_a_failed_result(monkeypatch, device):
    @contextmanager
    def failing_session(device):
        raise DeviceConnectionError("SSH authentication failed")
        yield

    monkeypatch.setattr(collector, "open_session", failing_session)
    result = collector.collect_device(device)
    assert result["success"] is False
    assert result["error"] == "SSH authentication failed"


# Backups

def test_backup_is_timestamped_private_and_never_overwritten(tmp_path):
    now = datetime(2026, 1, 2, 3, 4, 5, 6, tzinfo=timezone.utc)
    path = backup.save_backup("core-r1", "first\n", tmp_path, now)
    assert path.name == "20260102T030405.000006Z.cfg"
    assert path.stat().st_mode & 0o777 == 0o600
    with pytest.raises(BackupError):
        backup.save_backup("core-r1", "second\n", tmp_path, now)
    assert path.read_text() == "first\n"


def test_compare_detects_changes(tmp_path, device):
    for second, text in ((1, "a=1\n"), (2, "a=1\n"), (3, "a=2\n")):
        now = datetime(2026, 1, 1, 0, 0, second, tzinfo=timezone.utc)
        backup.save_backup(device.name, text, tmp_path, now)
        if second == 2:
            assert backup.compare_device(device, tmp_path)["changed"] is False

    result = backup.compare_device(device, tmp_path)
    assert result["changed"] is True
    assert "-a=1" in result["diff"] and "+a=2" in result["diff"]


def test_compare_can_use_the_live_configuration(monkeypatch, tmp_path, device):
    backup.save_backup(device.name, "a=1\n", tmp_path)
    monkeypatch.setattr(backup, "read_configuration", lambda device: "a=2\n")
    assert backup.compare_device(device, tmp_path, live=True)["changed"] is True


def test_compare_needs_enough_backups(tmp_path, device):
    with pytest.raises(BackupError, match="needs 2"):
        backup.compare_device(device, tmp_path)


# Diagnostics

def test_diagnostics_stop_when_the_port_is_unreachable(monkeypatch, device):
    failed = {"reachable": False, "error": "timed out", "latency_ms": None}
    monkeypatch.setattr(diagnostics, "check_reachability", lambda device: failed)
    open_session = Mock()
    monkeypatch.setattr(diagnostics, "open_session", open_session)

    result = diagnostics.diagnose_device(device, [device])
    assert result["healthy"] is False
    assert [check["status"] for check in result["checks"]] == ["FAIL"]
    assert result["checks"][0]["hint"]
    open_session.assert_not_called()


@pytest.mark.parametrize("state, status", [("UP", "PASS"), ("DOWN", "FAIL")])
def test_interface_check(monkeypatch, state, status):
    interfaces = [{"name": "lo", "state": "UNKNOWN"}, {"name": "eth0", "state": state}]
    monkeypatch.setattr(diagnostics, "read_interfaces", lambda connection: interfaces)
    assert diagnostics.check_interfaces(Mock())["status"] == status


# Ansible

def test_ansible_inventory_ignores_personal_ssh_settings(devices):
    group = ansible_runner.build_ansible_inventory(devices)["lab_nodes"]
    assert group["hosts"]["core-r1"]["ansible_host"] == "172.30.99.2"
    ssh_args = group["vars"]["ansible_ssh_args"]
    for option in ("-F /dev/null", "IdentityAgent=none", "StrictHostKeyChecking=yes",
                   "BindAddress=172.30.99.1", "ServerAliveInterval=10"):
        assert option in ssh_args
    assert "password" not in str(group)


def test_ansible_environment_ignores_outside_settings(monkeypatch):
    monkeypatch.setenv("ANSIBLE_HOST_KEY_CHECKING", "False")
    environment = ansible_runner.ansible_environment()
    assert "ANSIBLE_HOST_KEY_CHECKING" not in environment
    assert environment["ANSIBLE_HOME"].endswith(".runtime/ansible")


@pytest.mark.parametrize("apply", [False, True])
def test_ansible_changes_devices_only_with_apply(monkeypatch, tmp_path, devices, apply):
    run = Mock(return_value=subprocess.CompletedProcess([], 0, "", ""))
    monkeypatch.setattr(ansible_runner, "check_device", lambda device: None)
    monkeypatch.setattr(ansible_runner, "RUNTIME_DIR", tmp_path)
    monkeypatch.setattr(ansible_runner, "run_ansible", run)
    ansible_runner.run_playbook("baseline", devices, "LAB-001", apply)
    assert ("--check" in run.call_args.args[0]) is not apply


def test_ctrl_c_waits_for_ansible_without_killing_it(monkeypatch):
    process = Mock()
    process.communicate.side_effect = [KeyboardInterrupt, ("", "")]
    monkeypatch.setattr(ansible_runner.subprocess, "Popen", Mock(return_value=process))
    with pytest.raises(KeyboardInterrupt):
        ansible_runner.run_ansible(["ansible-playbook"])
    assert process.communicate.call_count == 2
    for call in process.communicate.call_args_list:
        assert "timeout" not in call.kwargs
    process.kill.assert_not_called()
    process.terminate.assert_not_called()


@pytest.mark.parametrize("playbook", ["baseline", "verify"])
@pytest.mark.parametrize(
    "host, port, change_id",
    [("192.0.2.1", 2222, "LAB-1"), ("172.30.99.2", 22, "LAB-1"), ("172.30.99.2", 2222, "bad")],
)
def test_playbooks_reject_unapproved_values(tmp_path, playbook, host, port, change_id):
    """Run real Ansible locally in check mode. It cannot contact a device."""
    variables = {
        "ansible_connection": "local", "ansible_host": host, "ansible_port": port,
        "ansible_python_interpreter": sys.executable,
        "device_role": "x", "device_location": "x", "change_id": change_id,
    }
    inventory = tmp_path / "inventory.json"
    inventory.write_text(json.dumps({"lab_nodes": {"hosts": {"test": variables}}}))
    program = Path(sys.executable).parent / "ansible-playbook"
    result = ansible_runner.run_ansible(
        [str(program), "-i", str(inventory), "--check", str(ansible_runner.PLAYBOOKS[playbook])]
    )
    assert result.returncode != 0
    assert "The target or change ID is not approved." in result.stdout
    assert "Deploy" not in result.stdout and "Read the" not in result.stdout


@pytest.mark.parametrize("change_id", ["", "lab-1", "LAB-1\n", "LAB-1; reboot", "{{ x }}"])
def test_ansible_rejects_bad_change_ids(devices, change_id):
    with pytest.raises(AnsibleError, match="change ID"):
        ansible_runner.run_playbook("baseline", devices, change_id)


def test_verify_can_never_apply_changes(devices):
    with pytest.raises(AnsibleError, match="Only the baseline"):
        ansible_runner.run_playbook("verify", devices, "LAB-001", apply=True)


def test_session_logs_do_not_contain_the_key(monkeypatch, tmp_path, caplog, device):
    key_file = tmp_path / "key"
    key_file.write_text("PRIVATE-KEY-CONTENT")
    monkeypatch.setattr(ssh_client, "PRIVATE_KEY_FILE", key_file)
    monkeypatch.setattr(ssh_client, "KNOWN_HOSTS_FILE", key_file)
    monkeypatch.setattr(ssh_client, "check_device", lambda device: None)
    monkeypatch.setattr(
        ssh_client.paramiko.Ed25519Key, "from_private_key_file", lambda path: object()
    )
    monkeypatch.setattr(ssh_client, "ConnectHandler", lambda **settings: Mock())
    with caplog.at_level(logging.DEBUG, logger="nettoolkit"):
        with ssh_client.open_session(device):
            pass
    assert "Opening SSH session to core-r1" in caplog.text
    assert "PRIVATE-KEY-CONTENT" not in caplog.text
