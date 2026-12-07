"""Concurrent TCP reachability checks on the SSH port."""

import socket
import time
from concurrent.futures import ThreadPoolExecutor

from nettoolkit.safety import check_device

MAX_WORKERS = 10


def run_concurrently(function, devices, workers=5):
    """Run a function for each device and keep the inventory order."""
    with ThreadPoolExecutor(max_workers=workers) as executor:
        return list(executor.map(function, devices))


def check_reachability(device, timeout=2.0):
    """Try one TCP connection. This does not test SSH authentication."""
    check_device(device)
    result = {"device": device.name, "host": device.host, "port": device.port}
    start = time.perf_counter()
    try:
        with socket.create_connection((device.host, device.port), timeout=timeout):
            latency_ms = round((time.perf_counter() - start) * 1000, 2)
    except OSError as error:
        reason = "timed out" if isinstance(error, TimeoutError) else str(error)
        return {**result, "reachable": False, "latency_ms": None, "error": reason}
    return {**result, "reachable": True, "latency_ms": latency_ms, "error": None}


def check_all(devices, workers=5, timeout=2.0):
    return run_concurrently(
        lambda device: check_reachability(device, timeout), devices, workers
    )
