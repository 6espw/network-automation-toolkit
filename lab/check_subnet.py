"""Check (read-only) that the lab subnet is free before Docker creates it."""

import ipaddress
import json
import subprocess
import sys

LAB_SUBNET = ipaddress.ip_network("172.30.99.0/28")


def run(*command):
    return subprocess.run(command, capture_output=True, text=True, check=True).stdout


def used_subnets():
    for route in json.loads(run("ip", "-j", "-4", "route", "show", "table", "all")):
        destination = route.get("dst", "default")
        if destination != "default":
            yield "host route", destination

    network_ids = run("docker", "network", "ls", "-q").split()
    if not network_ids:
        return
    for network in json.loads(run("docker", "network", "inspect", *network_ids)):
        for config in (network.get("IPAM") or {}).get("Config") or []:
            subnet = config.get("Subnet", "")
            if subnet and ":" not in subnet:
                yield "Docker network", subnet


def main():
    checked = 0
    for source, subnet in used_subnets():
        checked += 1
        if ipaddress.ip_network(subnet, strict=False).overlaps(LAB_SUBNET):
            print(f"ERROR: {LAB_SUBNET} overlaps an existing {source} ({subnet}).")
            return 1
    print(f"OK: {LAB_SUBNET} overlaps none of {checked} routes and Docker subnets.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
