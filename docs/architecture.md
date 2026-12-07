# Architecture

## Overview

```mermaid
flowchart LR
    User --> CLI[cli.py]
    CLI --> Inventory[inventory.py]
    CLI --> Features[Device features]
    CLI --> Ansible[ansible_runner.py]
    CLI --> Reports[reports.py]
    Inventory --> Safety[safety.py]
    Features --> Safety
    Ansible --> Safety
    Safety -->|approved target and lab route| Lab
    subgraph Lab[Internal Docker network: 172.30.99.0/28]
        R1[core-r1 .2]
        R2[dist-r2 .3]
        R3[access-r3 .4]
    end
```

"Device features" are reachability, collection, backups and diagnostics.

| Module | Purpose |
|---|---|
| `cli.py` | Commands, output and exit codes |
| `inventory.py` | Loads and validates devices |
| `safety.py` | Checks targets and the lab route |
| `reachability.py` | TCP checks and the shared thread pool |
| `ssh_client.py` | Netmiko sessions and command exit codes |
| `collector.py` | Device information and interface data |
| `backup.py` | Backups and comparisons |
| `diagnostics.py` | Step-by-step checks and hints |
| `ansible_runner.py` | Runs playbooks with isolated settings |
| `reports.py` | HTML and JSON reports |
| `logging_setup.py` | Log file and redaction |
| `errors.py` | Errors shown as short messages |

## Main design decisions

### Two network safety checks

The inventory accepts only approved addresses, but that is not enough. If the
Docker network is missing, the computer could send traffic for a lab address to
its normal gateway. `check_lab_route` therefore asks the operating system which
local address it would use. Connecting a UDP socket does this without sending a
packet. The toolkit continues only if that address is in the lab subnet.

For Netmiko and TCP checks, there is a very small gap between this check and
the connection. Do not remove the Docker network while a command is running.

An Ansible run can make many connections after this check. Each one must
therefore use `172.30.99.1`, the host's address on the lab network
(`BindAddress`). If that address is missing, SSH fails before it sends
anything. The playbooks also check the address and port. Always run them through
the toolkit, because it adds the SSH settings.

### SSH without personal files

With `use_keys=True`, a failed Netmiko login can make Paramiko try keys in
`~/.ssh`. The toolkit instead loads the lab key itself, sets `use_keys=False`
and turns off the SSH agent. Ansible's SSH connection ignores the user's SSH
settings and agent too.

`lab.sh` reads each node's public host key with `docker exec`, not over the
network. SSH can then detect a node with the wrong identity.

### Real command results

SSH returns text even when a command fails. Each command therefore also prints
its exit code. Without this check, a "No such file" message could be saved as a
backup. Remote commands are fixed in the code, and configuration file paths
must match a strict pattern.

### Controlled changes

1. The validated YAML inventory is used to create the Ansible inventory, so
   there is no second device list to maintain.
2. `configure` uses Ansible's `--check --diff` mode unless `--apply` is given.
3. Every run needs a change ID, such as `LAB-001`.
4. Nodes are changed one at a time, and the run stops at the first failure.
   Nodes that have already been changed are not rolled back.
5. `verify` checks the result without changing anything.

The toolkit does not set a time limit on Ansible, because force-stopping it
could leave a change half finished. Python's `subprocess.run()` kills the
program after a timeout or `Ctrl+C`, so `run_ansible` uses `Popen` and waits.
SSH closes a connection that stops responding for about 30 seconds.

### Concurrency and errors

Most of the work is waiting for the network, so a small thread pool is enough.
Results stay in inventory order. Each device has its own session, and a normal
device failure does not stop the others.

### Lab security

SSH runs as the ordinary `netops` user on port 2222. Because it does not need
root, every Linux capability can be removed. Only the public lab key is copied
into the image; `.dockerignore` limits which files Docker receives.

An internal Docker network blocks outside access, but the host can still reach
the nodes. This lets the toolkit connect without published ports.

Docker Compose can replace changed containers and networks. If the complete lab
exists, `lab.sh up` therefore uses `docker start` instead. If only part of the
lab exists, it stops without changing anything. `lab.sh stop` waits for a normal
shutdown without a time limit.

### Dashboard

The dashboard is one HTML file with no JavaScript. Its Content Security Policy
blocks scripts and external content. Online or offline shows only whether SSH
collection worked. A network line is solid only if SSH data shows an active
interface with the device's lab address.

## Test strategy

- **Unit tests** block Python network connections and use mocks for device
  responses. They also run Ansible's safety checks locally and test a copy of
  `lab.sh` with a fake `docker` command. They never contact a device.
- **Integration tests** use no mocks. Some use a wrong key, an unknown host key
  or an unused address to cause real errors.
- **Simulated data** is used for the sample report and to test report output.
  Temporary reports made by unit tests are not evidence.

The integration tests found a useful bug: a wrong host key was rejected but
reported as a timeout. The message was corrected, and the test now checks for
the exact cause.
