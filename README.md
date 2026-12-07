# Network Automation Toolkit

A Python command-line tool that checks, documents, backs up and configures
network nodes over SSH. It comes with an isolated Docker lab of three Linux
nodes, so every feature can be tested on real SSH connections without touching
a real network.

This is an independent portfolio project for a final-year Informatics degree.

## Features

| Feature | How it works |
|---|---|
| Inventory | YAML file; all problems found are reported together |
| Reachability | Concurrent TCP checks on the SSH port |
| Information and interfaces | Netmiko over SSH, with exit codes checked |
| Backups | Timestamped, readable only by the owner and never overwritten |
| Change detection | Compares two backups, or a backup with the live device |
| Configuration | Ansible; previews by default and needs `--apply` to make changes |
| Diagnostics | TCP, then SSH, interfaces and pings, with troubleshooting hints |
| Reports | HTML and JSON, labelled as real or simulated; dashboard in English or Greek, with light, dark and print styles |
| Logging | Passwords, tokens and private keys are redacted |

## Quick start

You need Linux, Python 3.12 or later, OpenSSH, `iproute2`, and Docker with
Compose. Your user must be able to run Docker without `sudo`.

```bash
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements-lock.txt

lab/lab.sh build        # create a lab-only SSH key and build the image
lab/lab.sh up           # create the lab, or start the existing nodes

.venv/bin/python -m nettoolkit check
.venv/bin/python -m nettoolkit diagnose

lab/lab.sh stop         # stop the nodes without deleting anything
```

To try it without Docker, run
`.venv/bin/python -m nettoolkit report --simulated`.

`requirements.txt` lists the main packages. `requirements-lock.txt` lists the
exact version of every installed package.

See [usage examples](docs/usage.md) for every command and
[architecture](docs/architecture.md) for the design and safety decisions.

## Tests

```bash
.venv/bin/python -m pytest tests/unit          # no lab needed
.venv/bin/python -m pytest tests/integration   # the lab must be running
```

| Type | What it uses | Last recorded result |
|---|---|---|
| **Mocked / local** | Mocks, temporary files, local Ansible checks and a fake `docker` command; no device is contacted | [109 passed](docs/evidence/unit-tests-mocked.txt) |
| **Real integration** | Real SSH, Netmiko and Ansible on the Docker nodes | [9 passed](docs/evidence/integration-tests-real.txt) |
| **Simulated** | Example values, used only for the sample report | [Sample report](docs/evidence/report-simulated.html); not a test |

If the lab is not running, the integration tests fail. They are never skipped,
so a missing lab cannot look like a pass. The workflow test changes the
configuration of `core-r1` and leaves a `TEST-...` change ID on it.

The [evidence folder](docs/evidence/README.md) contains the full demo output
and explains how each file was made.

## Safety

- Only four exact IP addresses and port 2222 are allowed. Three are lab nodes.
  The fourth is unused and tests how the toolkit handles an offline device.
- Before each connection or Ansible run, the toolkit checks that traffic would
  use the lab network. If not, it stops before sending anything. Ansible's SSH
  connections must also start from the lab's own address on the host.
- `lab.sh up` creates the lab only if no part of it exists. Otherwise, it
  starts the existing containers or stops with an error. It never replaces
  them. The toolkit never force-stops Ansible, and `lab.sh stop` never
  force-stops a node.
- The toolkit does not use personal SSH keys, the SSH agent or SSH settings.
  It accepts only host keys that were read from the containers through Docker.
- The Docker network is internal. The nodes run as an ordinary user with no
  capabilities, mounts or published ports.

Docker adds its own isolation rules to the host firewall when it creates the
network. The project makes no other firewall changes. The image build uses
Docker's normal network to download packages; the running nodes do not use it.

## Limitations

- The nodes are Linux containers, not routers or switches. They do not run
  routing protocols, and only Linux devices are supported.
- `node.conf` is an example settings file. Its values are deployed and checked,
  but no service uses them. The SSH banner is a working setting.
- All nodes share one network, so routing between networks is not tested.
- The containers share the host's kernel, so the kernel version and uptime
  belong to the host.
- Ansible has no overall time limit. SSH closes connections that stop
  responding, but a task that is stuck on a working connection could wait
  indefinitely. `Ctrl+C` asks Ansible to stop, then waits for it.
- The Alpine base image and Python packages are pinned, but Alpine's own
  packages are not. A later build may install newer versions of them.
- The dashboard shows a single point in time. It is not live monitoring.
- Backups are not encrypted, and there is no automatic restore command.
- The address checks are deliberately fixed to this lab. Using the toolkit on
  other networks would need a new safety review.

## Project structure

```text
nettoolkit/     Python package and HTML report template
ansible/        Playbooks, templates and a second safety check
inventory/      Lab inventories
lab/            Docker lab files and management script
tests/          Separate unit and integration tests
examples/       Simulated data for the sample report
scripts/        Demo script
docs/           Architecture, usage and evidence
```

Generated files are stored in `.runtime/`, `backups/`, `reports/` and `logs/`.
Git ignores these folders. **Never share `.runtime/`, because it contains the
lab's private key.**

## License

The original material in this project is released under the [MIT License](LICENSE).
Third-party packages and the Alpine base image are not included in this
repository; they are downloaded during setup and keep their own licenses.
