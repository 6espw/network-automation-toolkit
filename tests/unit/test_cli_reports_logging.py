import json
import logging
from datetime import datetime, timezone

import pytest

from nettoolkit import PROJECT_DIR, cli
from nettoolkit.errors import ToolkitError
from nettoolkit.logging_setup import redact, setup_logging
from nettoolkit.reports import (
    DATA_SOURCES,
    LABELS_FILE,
    LANGUAGES,
    build_report,
    build_topology,
    format_duration,
    format_timestamp,
    load_simulated_devices,
    write_reports,
)


@pytest.fixture(autouse=True)
def separate_log(monkeypatch, tmp_path):
    """Do not mix test messages with the real log."""
    monkeypatch.setattr(
        cli, "setup_logging", lambda path, verbose: setup_logging(tmp_path / "test.log", verbose)
    )
    yield
    logger = logging.getLogger("nettoolkit")
    for handler in list(logger.handlers):
        logger.removeHandler(handler)
        handler.close()
    logger.propagate = True


# Logging

@pytest.mark.parametrize(
    "text",
    [
        "password=hunter2",
        "Password: hunter2",
        "{'password': 'hunter2'}",
        '{"token": "hunter2"}',
        'secret="hunter2 with spaces"',
        "-----BEGIN OPENSSH PRIVATE KEY-----\nhunter2\n-----END OPENSSH PRIVATE KEY-----",
    ],
)
def test_secrets_are_redacted(text):
    assert "hunter2" not in redact(text)
    assert "REDACTED" in redact(text)


def test_normal_text_is_not_redacted():
    assert redact("core-r1 is reachable") == "core-r1 is reachable"


def test_log_file_redacts_messages_and_tracebacks(tmp_path):
    log_file = tmp_path / "toolkit.log"
    setup_logging(log_file)
    logger = logging.getLogger("nettoolkit.test")
    logger.info("login with %s", "password=hunter2")
    try:
        raise ValueError("token=hunter2")
    except ValueError:
        logger.exception("problem")
    content = log_file.read_text()
    # The message, the traceback's source line and the exception text.
    assert content.count("[REDACTED]") == 3
    assert "hunter2" not in content


# Reports

@pytest.mark.parametrize(
    "source, label", [("live-ssh", "REAL DATA"), ("simulated", "SIMULATED DATA")]
)
def test_reports_show_their_data_source(tmp_path, source, label):
    devices = load_simulated_devices(PROJECT_DIR / "examples" / "simulated_devices.json")
    json_path, html_path = write_reports(build_report(devices, source), tmp_path)

    report = json.loads(json_path.read_text())
    assert report["data_source"] == source
    assert report["summary"] == {"total": 2, "successful": 1, "failed": 1}
    assert label in html_path.read_text()
    assert source in json_path.name and source in html_path.name


def test_report_languages_have_the_same_labels():
    labels = json.loads(LABELS_FILE.read_text(encoding="utf-8"))
    assert set(labels) == set(LANGUAGES)
    assert labels["en"].keys() == labels["el"].keys()
    for language in LANGUAGES:
        assert labels[language]["data_sources"].keys() == DATA_SOURCES.keys()
    assert labels["en"]["data_sources"] == DATA_SOURCES


@pytest.mark.parametrize("source", ["live-ssh", "simulated"])
def test_greek_report_keeps_names_and_data_source(tmp_path, devices, source):
    device = devices[0]
    result = {
        "device": device.name, "display_name": device.display_name,
        "description": device.description, "host": device.host,
        "success": False, "error": "offline",
    }
    json_path, html_path = write_reports(build_report([result], source), tmp_path, "el")
    html = html_path.read_text(encoding="utf-8")
    labels = json.loads(LABELS_FILE.read_text(encoding="utf-8"))["el"]
    assert '<html lang="el">' in html
    assert labels["data_sources"][source] in html
    for text in ("ATHINA-CORE", "core-r1", "172.30.99.2", device.description):
        assert text in html
    assert device.description in json_path.read_text(encoding="utf-8")


def test_readable_times_in_both_languages():
    labels = json.loads(LABELS_FILE.read_text(encoding="utf-8"))
    assert all(len(labels[language]["months"]) == 12 for language in LANGUAGES)
    assert labels["en"]["units"].keys() == labels["el"]["units"].keys()
    time = "2026-11-29T21:05:09.123456+02:00"
    assert format_timestamp(time, labels["en"]["months"]) == "29 November 2026, 19:05:09 UTC"
    assert format_timestamp(time, labels["el"]["months"]) == "29 Νοεμβρίου 2026, 19:05:09 UTC"
    units = labels["en"]["units"]
    assert format_duration(93900, units) == "1 d 2 h 5 min"
    assert format_duration(42, units) == "42 s"


@pytest.mark.parametrize(
    "success, state, address, interface",
    [
        (True, "UP", "172.30.99.2/28", "eth0"),
        (True, "DOWN", "172.30.99.2/28", None),
        (True, "UP", "172.30.99.3/28", None),
        (False, "UP", "172.30.99.2/28", None),
    ],
)
def test_topology_needs_collected_evidence(success, state, address, interface):
    device = {
        "host": "172.30.99.2", "success": success,
        "interfaces": [{"name": "eth0", "state": state, "addresses": [address]}],
    }
    topology = build_topology(build_report([device], "live-ssh"))
    assert topology["subnet"] == "172.30.99.0/28"
    assert topology["nodes"][0]["interface"] == interface
    assert build_topology(build_report([device], "simulated")) is None


def test_dashboard_status_and_simulated_warning(tmp_path):
    devices = load_simulated_devices(PROJECT_DIR / "examples" / "simulated_devices.json")
    _, html_path = write_reports(build_report(devices, "simulated"), tmp_path)
    html = html_path.read_text(encoding="utf-8")
    assert html.count('class="pill good"') == 1
    assert html.count('class="pill bad"') == 1
    assert html.count('class="pill sample"') == 2
    assert "nat-lab-net" not in html
    assert "Simulated connection timeout" in html


def test_dashboard_works_offline_without_scripts(tmp_path):
    _, html_path = write_reports(build_report([], "live-ssh"), tmp_path)
    html = html_path.read_text(encoding="utf-8")
    assert "default-src 'none'" in html
    for text in ("<script", "http://", "https://", "url(", "@import", "<link", "src="):
        assert text not in html


def test_dashboard_does_not_change_the_json(tmp_path):
    devices = load_simulated_devices(PROJECT_DIR / "examples" / "simulated_devices.json")
    now = datetime(2026, 1, 2, tzinfo=timezone.utc)
    json_path, _ = write_reports(build_report(devices, "live-ssh", now), tmp_path, "el")
    assert json.loads(json_path.read_text(encoding="utf-8")) == {
        "generated_at": "2026-01-02T00:00:00+00:00",
        "data_source": "live-ssh",
        "data_source_label": DATA_SOURCES["live-ssh"],
        "summary": {"total": 2, "successful": 1, "failed": 1},
        "devices": devices,
    }


def test_report_needs_a_known_source():
    with pytest.raises(ValueError):
        build_report([], "unknown")


def test_html_report_escapes_device_output(tmp_path):
    device = {
        "device": "r1", "host": "x", "role": "x", "location": "x",
        "success": False, "error": "<script>alert(1)</script>",
    }
    _, html_path = write_reports(build_report([device], "simulated"), tmp_path)
    assert "<script>" not in html_path.read_text()
    assert "&lt;script&gt;" in html_path.read_text()


# CLI

def test_validate_command(capsys):
    assert cli.main(["validate"]) == cli.EXIT_OK
    assert "3 device(s)" in capsys.readouterr().out


def test_unknown_device_is_a_short_error(capsys):
    assert cli.main(["-d", "missing", "validate"]) == cli.EXIT_ERROR
    assert capsys.readouterr().err == "Error: Unknown device: missing\n"


@pytest.mark.parametrize(
    "arguments",
    [
        ["-i", "/etc/hosts", "validate"],
        ["-i", "../other/inventory.yml", "validate"],
        ["backup", "--backup-dir", "/tmp"],
        ["-w", "0", "check"],
        ["-w", "99", "check"],
        ["configure"],
        ["report", "--language", "fr"],
        [],
    ],
)
def test_bad_arguments_are_rejected(arguments):
    with pytest.raises(SystemExit) as error:
        cli.main(arguments)
    assert error.value.code == 2


def test_unexpected_error_hides_the_traceback(monkeypatch, capsys):
    def crash(args, devices):
        raise RuntimeError("internal details")

    monkeypatch.setitem(cli.COMMANDS, "validate", crash)
    assert cli.main(["validate"]) == cli.EXIT_ERROR
    assert "internal details" not in capsys.readouterr().err


def test_one_failed_device_does_not_stop_the_rest(devices, capsys):
    def operation(device):
        if device.name == "core-r1":
            raise ToolkitError("offline")
        return "done"

    successes, failed = cli.run_on_each_device(operation, devices, 3)
    assert failed is True
    assert [device.name for device, _ in successes] == ["dist-r2", "access-r3"]
    assert "core-r1: offline" in capsys.readouterr().err


@pytest.mark.parametrize("changed, code", [(True, cli.EXIT_CHANGED), (False, cli.EXIT_OK)])
def test_compare_exit_code(monkeypatch, changed, code):
    result = {"changed": changed, "diff": "+a=2"}
    monkeypatch.setattr(cli, "compare_device", lambda *args: result)
    assert cli.main(["compare"]) == code
