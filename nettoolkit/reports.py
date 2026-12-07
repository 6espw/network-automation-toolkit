"""Create JSON and HTML reports with a clearly labelled data source."""

import json
import os
from datetime import datetime, timezone
from pathlib import Path

from jinja2 import Environment, FileSystemLoader, select_autoescape

from nettoolkit.errors import ToolkitError
from nettoolkit.safety import LAB_NETWORK

DATA_SOURCES = {
    "live-ssh": "REAL DATA - collected over SSH from the Docker lab",
    "simulated": "SIMULATED DATA - example values, no device was contacted",
}
TEMPLATE_DIR = Path(__file__).parent / "templates"
LABELS_FILE = TEMPLATE_DIR / "report_labels.json"
LANGUAGES = ("en", "el")


def build_report(devices, data_source, now=None):
    if data_source not in DATA_SOURCES:
        raise ValueError(f"Unknown data source: {data_source}")
    now = now or datetime.now(timezone.utc)
    successful = sum(device["success"] for device in devices)
    return {
        "generated_at": now.isoformat(),
        "data_source": data_source,
        "data_source_label": DATA_SOURCES[data_source],
        "summary": {
            "total": len(devices),
            "successful": successful,
            "failed": len(devices) - successful,
        },
        "devices": devices,
    }


def load_simulated_devices(path):
    try:
        return json.loads(Path(path).read_text(encoding="utf-8"))["devices"]
    except (OSError, ValueError, KeyError, TypeError) as error:
        raise ToolkitError(f"Cannot read the simulated data in {path}.") from error


def format_timestamp(value, months):
    """Turn an ISO timestamp into a readable UTC time."""
    time = datetime.fromisoformat(value).astimezone(timezone.utc)
    return f"{time.day} {months[time.month - 1]} {time.year}, {time:%H:%M:%S} UTC"


def format_duration(seconds, units):
    """Turn seconds into text, for example '1 d 2 h 5 min'."""
    minutes, seconds = divmod(seconds, 60)
    hours, minutes = divmod(minutes, 60)
    days, hours = divmod(hours, 24)
    values = {"days": days, "hours": hours, "minutes": minutes}
    parts = [f"{value} {units[name]}" for name, value in values.items() if value]
    return " ".join(parts) or f"{seconds} {units['seconds']}"


def build_topology(report):
    """Describe the shared lab network using only collected evidence.

    A connection is confirmed only if the device reported an active interface
    with its lab address. Simulated devices are never shown in the real lab.
    """
    if report["data_source"] != "live-ssh":
        return None
    nodes = []
    for device in report["devices"]:
        lab_address = f"{device['host']}/{LAB_NETWORK.prefixlen}"
        interface = next(
            (
                item["name"]
                for item in device.get("interfaces", [])
                if device["success"]
                and item["state"] == "UP"
                and lab_address in item["addresses"]
            ),
            None,
        )
        nodes.append({"device": device, "interface": interface})
    return {"subnet": str(LAB_NETWORK), "nodes": nodes}


def write_reports(report, output_dir, language="en"):
    """Write both formats. The language changes only the HTML labels."""
    labels = json.loads(LABELS_FILE.read_text(encoding="utf-8"))[language]
    environment = Environment(
        loader=FileSystemLoader(TEMPLATE_DIR),
        autoescape=select_autoescape(["html", "j2"]),
    )
    environment.filters["duration"] = format_duration
    html = environment.get_template("report.html.j2").render(
        report=report,
        labels=labels,
        language=language,
        generated_at=format_timestamp(report["generated_at"], labels["months"]),
        topology=build_topology(report),
    )
    contents = {"json": json.dumps(report, indent=2, ensure_ascii=False) + "\n", "html": html}

    timestamp = datetime.fromisoformat(report["generated_at"]).strftime("%Y%m%dT%H%M%S.%fZ")
    output_dir = Path(output_dir)
    paths = []
    try:
        output_dir.mkdir(parents=True, exist_ok=True)
        for extension, content in contents.items():
            path = output_dir / f"report-{report['data_source']}-{timestamp}.{extension}"
            descriptor = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
            with os.fdopen(descriptor, "w", encoding="utf-8") as file:
                file.write(content)
            paths.append(path)
    except OSError as error:
        raise ToolkitError(f"Cannot save the report: {error}") from error
    return paths
