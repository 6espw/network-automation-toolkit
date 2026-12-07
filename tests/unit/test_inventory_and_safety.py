import pytest
import yaml

from nettoolkit import safety
from nettoolkit.errors import InventoryError, SafetyError
from nettoolkit.inventory import load_inventory, select_devices

VALID_DEVICE = {
    "name": "core-r1",
    "host": "172.30.99.2",
    "device_type": "linux",
    "port": 2222,
    "username": "netops",
    "config_files": ["/etc/netnode/node.conf"],
}


def write_inventory(tmp_path, *devices):
    path = tmp_path / "inventory.yml"
    path.write_text(yaml.safe_dump({"devices": list(devices)}))
    return path


def test_project_inventory_is_valid(devices):
    assert [device.name for device in devices] == ["core-r1", "dist-r2", "access-r3"]
    assert devices[0].port == 2222
    assert [device.display_name for device in devices] == [
        "ATHINA-CORE", "THESSALONIKI-DIST", "PATRA-ACCESS"
    ]
    assert all(device.description for device in devices)


@pytest.mark.parametrize(
    "field, value, message",
    [
        ("host", "192.168.1.1", "not an approved lab address"),
        ("host", "172.30.99.5", "not an approved lab address"),
        ("host", "localhost", "not an approved lab address"),
        ("host", ["172.30.99.2"], "host must be text"),
        ("port", 22, "Port 22 is not allowed"),
        ("port", True, "port must be a whole number"),
        ("name", "../../escape", "name must use"),
        ("name", "core-r1\n", "name must use"),
        ("device_type", "cisco_ios", "device_type must be"),
        ("device_type", ["linux"], "device_type must be"),
        ("username", "-oProxyCommand=x", "username must use"),
        ("location", "{{ lookup('env', 'HOME') }}", "location must use"),
        ("display_name", "<b>ATHINA</b>", "display_name must use"),
        ("description", "two\nlines", "description must be one line"),
        ("description", 5, "description must be one line"),
        ("config_files", ["/etc/passwd"], "config_files may only"),
        ("config_files", ["/etc/netnode/../passwd"], "config_files may only"),
        ("config_files", ["/etc/netnode/a; reboot"], "config_files may only"),
        ("config_files", [], "config_files must be a list"),
        ("colour", "blue", "unknown fields: colour"),
    ],
)
def test_invalid_values_are_rejected(tmp_path, field, value, message):
    path = write_inventory(tmp_path, {**VALID_DEVICE, field: value})
    with pytest.raises(InventoryError, match=message):
        load_inventory(path)


def test_missing_field_is_reported(tmp_path):
    incomplete = {key: value for key, value in VALID_DEVICE.items() if key != "host"}
    with pytest.raises(InventoryError, match="missing fields: host"):
        load_inventory(write_inventory(tmp_path, incomplete))


def test_credentials_are_rejected_without_showing_them(tmp_path):
    path = write_inventory(tmp_path, {**VALID_DEVICE, "password": "my-secret-value"})
    with pytest.raises(InventoryError, match="credentials are not allowed") as error:
        load_inventory(path)
    assert "my-secret-value" not in str(error.value)


def test_duplicate_names_and_hosts_are_rejected(tmp_path):
    with pytest.raises(InventoryError) as error:
        load_inventory(write_inventory(tmp_path, VALID_DEVICE, VALID_DEVICE))
    assert "duplicate name: core-r1" in str(error.value)
    assert "duplicate host: 172.30.99.2" in str(error.value)


@pytest.mark.parametrize("text", ["", "devices: []", "devices: text", "- item", "a: [1"])
def test_bad_inventory_structure_is_rejected(tmp_path, text):
    path = tmp_path / "inventory.yml"
    path.write_text(text)
    with pytest.raises(InventoryError):
        load_inventory(path)


def test_missing_inventory_file(tmp_path):
    with pytest.raises(InventoryError, match="not found"):
        load_inventory(tmp_path / "missing.yml")


def test_select_devices(devices):
    assert select_devices(devices, None) == devices
    assert select_devices(devices, ["dist-r2"]) == [devices[1]]
    with pytest.raises(InventoryError, match="Unknown device: other"):
        select_devices(devices, ["other"])


@pytest.mark.parametrize("source, allowed", [("172.30.99.1", True), ("192.168.1.50", False)])
def test_route_must_use_the_lab_network(monkeypatch, source, allowed):
    class FakeSocket:
        def __init__(self, *args): pass
        def __enter__(self): return self
        def __exit__(self, *args): return False
        def connect(self, address): pass
        def getsockname(self): return (source, 50000)

    monkeypatch.setattr(safety.socket, "socket", FakeSocket)
    if allowed:
        safety.check_lab_route("172.30.99.2", 2222)
    else:
        with pytest.raises(SafetyError, match="no connection was attempted"):
            safety.check_lab_route("172.30.99.2", 2222)
