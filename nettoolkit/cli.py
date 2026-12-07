"""Command-line interface."""

import argparse
import logging
import sys
from pathlib import Path

from nettoolkit import PROJECT_DIR, __version__
from nettoolkit.ansible_runner import run_playbook
from nettoolkit.backup import backup_device, compare_device
from nettoolkit.collector import collect_device
from nettoolkit.diagnostics import diagnose_device
from nettoolkit.errors import ToolkitError
from nettoolkit.inventory import load_inventory, select_devices
from nettoolkit.logging_setup import redact, setup_logging
from nettoolkit.reachability import MAX_WORKERS, check_all, run_concurrently
from nettoolkit.reports import (
    LANGUAGES,
    build_report,
    load_simulated_devices,
    write_reports,
)

logger = logging.getLogger(__name__)

EXIT_OK = 0
EXIT_DEVICE_FAILED = 1
EXIT_ERROR = 2
EXIT_CHANGED = 3


def worker_count(text):
    if not text.isdecimal() or not 1 <= int(text) <= MAX_WORKERS:
        raise argparse.ArgumentTypeError(f"must be between 1 and {MAX_WORKERS}")
    return int(text)


def project_path(text):
    """Accept only paths inside the project, even through symbolic links."""
    path = Path(text).resolve()
    if not path.is_relative_to(PROJECT_DIR):
        raise argparse.ArgumentTypeError("must be inside the project directory")
    return path


def build_parser():
    parser = argparse.ArgumentParser(
        prog="nettoolkit",
        description="Automate and troubleshoot the isolated Docker network lab.",
        epilog="Exit codes: 0 = success, 1 = a device failed, 2 = error, "
        "3 = configuration changed (compare).",
    )
    parser.add_argument("--version", action="version", version=__version__)
    parser.add_argument(
        "-i", "--inventory", type=project_path, default=PROJECT_DIR / "inventory" / "lab.yml"
    )
    parser.add_argument(
        "-d", "--device", action="append", help="use only this device (can be repeated)"
    )
    parser.add_argument(
        "-w", "--workers", type=worker_count, default=5, help=f"1 to {MAX_WORKERS} (default: 5)"
    )
    parser.add_argument("-v", "--verbose", action="store_true", help="write a detailed log")

    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("validate", help="validate the inventory without using the network")
    commands.add_parser("check", help="check whether each SSH port is reachable")
    commands.add_parser("collect", help="show device information and interfaces")
    commands.add_parser("diagnose", help="run step-by-step diagnostics")

    backup = commands.add_parser("backup", help="save timestamped configuration backups")
    compare = commands.add_parser("compare", help="compare the two latest backups")
    compare.add_argument(
        "--live", action="store_true", help="compare the latest backup with the device"
    )
    for command in (backup, compare):
        command.add_argument(
            "--backup-dir", type=project_path, default=PROJECT_DIR / "backups"
        )

    configure = commands.add_parser("configure", help="preview the Ansible baseline")
    configure.add_argument("--change-id", required=True, help="for example LAB-001")
    configure.add_argument("--apply", action="store_true", help="apply the changes")
    verify = commands.add_parser("verify", help="check that devices match the baseline")
    verify.add_argument("--change-id", required=True, help="the expected change ID")

    report = commands.add_parser("report", help="create HTML and JSON reports")
    report.add_argument(
        "--simulated", action="store_true", help="use labelled example data, without a network"
    )
    report.add_argument(
        "--language", choices=LANGUAGES, default="en", help="HTML language (default: en)"
    )
    report.add_argument("--output-dir", type=project_path, default=PROJECT_DIR / "reports")
    return parser


def run_on_each_device(function, devices, workers):
    """Run a function on each device, so one failure does not stop the rest."""

    def run(device):
        try:
            return function(device), None
        except ToolkitError as error:
            logger.error("%s: %s", device.name, error)
            return None, str(error)

    successes = []
    failed = False
    for device, (result, error) in zip(devices, run_concurrently(run, devices, workers)):
        if error:
            failed = True
            print(f"[FAIL] {device.name}: {redact(error)}", file=sys.stderr)
        else:
            successes.append((device, result))
    return successes, failed


def command_validate(args, devices):
    print(f"Inventory is valid: {len(devices)} device(s).")
    for device in devices:
        print(f"  {device.name:<12} {device.host}:{device.port}  {device.role}")
    return EXIT_OK


def command_check(args, devices):
    results = check_all(devices, args.workers)
    for result in results:
        if result["reachable"]:
            print(f"[ OK ] {result['device']:<12} {result['latency_ms']} ms")
        else:
            print(f"[FAIL] {result['device']:<12} {result['error']}")
    reachable = sum(result["reachable"] for result in results)
    print(f"{reachable} of {len(results)} reachable")
    return EXIT_OK if reachable == len(results) else EXIT_DEVICE_FAILED


def command_collect(args, devices):
    results = run_concurrently(collect_device, devices, args.workers)
    for result in results:
        if not result["success"]:
            print(f"[FAIL] {result['device']}: {result['error']}")
            continue
        info = result["info"]
        print(f"[ OK ] {result['device']}: {info['hostname']}, {info['os']}, {info['kernel']}")
        for interface in result["interfaces"]:
            addresses = ", ".join(interface["addresses"]) or "-"
            print(f"       {interface['name']:<8} {interface['state']:<8} {addresses}")
    return EXIT_OK if all(result["success"] for result in results) else EXIT_DEVICE_FAILED


def command_diagnose(args, devices):
    all_devices = load_inventory(args.inventory)
    results = run_concurrently(
        lambda device: diagnose_device(device, all_devices), devices, args.workers
    )
    for result in results:
        print(f"{result['device']}: {'HEALTHY' if result['healthy'] else 'PROBLEM FOUND'}")
        for check in result["checks"]:
            print(f"  [{check['status']}] {check['check']}: {check['details']}")
            if check["hint"]:
                print(f"         Hint: {check['hint']}")
    return EXIT_OK if all(result["healthy"] for result in results) else EXIT_DEVICE_FAILED


def command_backup(args, devices):
    successes, failed = run_on_each_device(
        lambda device: backup_device(device, args.backup_dir), devices, args.workers
    )
    for device, path in successes:
        print(f"[ OK ] {device.name}: {path.relative_to(PROJECT_DIR)}")
    return EXIT_DEVICE_FAILED if failed else EXIT_OK


def command_compare(args, devices):
    successes, failed = run_on_each_device(
        lambda device: compare_device(device, args.backup_dir, args.live),
        devices,
        args.workers,
    )
    for device, result in successes:
        if result["changed"]:
            print(f"[CHANGED] {device.name}\n{result['diff']}")
        else:
            print(f"[NO CHANGE] {device.name}")
    if failed:
        return EXIT_DEVICE_FAILED
    changed = any(result["changed"] for _, result in successes)
    return EXIT_CHANGED if changed else EXIT_OK


def command_ansible(args, devices):
    if args.command == "verify":
        result = run_playbook("verify", devices, args.change_id)
    else:
        print("APPLYING CHANGES" if args.apply else "PREVIEW ONLY - no changes will be made")
        result = run_playbook("baseline", devices, args.change_id, args.apply)
    print(redact(result.stdout).rstrip())
    if result.returncode != 0:
        print(redact(result.stderr).rstrip(), file=sys.stderr)
        return EXIT_DEVICE_FAILED
    return EXIT_OK


def command_report(args, devices):
    if args.simulated:
        results = load_simulated_devices(PROJECT_DIR / "examples" / "simulated_devices.json")
        report = build_report(results, "simulated")
    else:
        results = run_concurrently(collect_device, devices, args.workers)
        report = build_report(results, "live-ssh")

    print(report["data_source_label"])
    for path in write_reports(report, args.output_dir, args.language):
        print(f"Saved {path.relative_to(PROJECT_DIR)}")
    # The failure in the simulated data is an example, not a real failure.
    if args.simulated or report["summary"]["failed"] == 0:
        return EXIT_OK
    return EXIT_DEVICE_FAILED


COMMANDS = {
    "validate": command_validate,
    "check": command_check,
    "collect": command_collect,
    "diagnose": command_diagnose,
    "backup": command_backup,
    "compare": command_compare,
    "configure": command_ansible,
    "verify": command_ansible,
    "report": command_report,
}


def main(arguments=None):
    args = build_parser().parse_args(arguments)
    try:
        setup_logging(PROJECT_DIR / "logs" / "nettoolkit.log", args.verbose)
        if args.command == "report" and args.simulated:
            devices = []
        else:
            devices = select_devices(load_inventory(args.inventory), args.device)
        logger.info("Running '%s' on %d device(s)", args.command, len(devices))
        return COMMANDS[args.command](args, devices)
    except ToolkitError as error:
        logger.error("%s", error)
        print(f"Error: {redact(str(error))}", file=sys.stderr)
    except KeyboardInterrupt:
        print("Cancelled.", file=sys.stderr)
    except Exception:
        logger.exception("Unexpected error")
        print("Unexpected error. See logs/nettoolkit.log for details.", file=sys.stderr)
    return EXIT_ERROR
