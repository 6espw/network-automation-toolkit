# Usage

Run these commands from the project folder. This shortcut lasts until you close
the terminal:

```bash
alias nt='.venv/bin/python -m nettoolkit'
```

## Commands

| Command | Purpose |
|---|---|
| `nt validate` | Validate the inventory without using the network |
| `nt check` | Check each SSH port; this does not log in |
| `nt collect` | Show device information and interfaces |
| `nt diagnose` | Run step-by-step diagnostics |
| `nt backup` | Back up the configuration files |
| `nt compare` | Compare the two latest backups |
| `nt compare --live` | Compare the latest backup with the device |
| `nt configure --change-id LAB-001` | Preview the baseline |
| `nt configure --change-id LAB-001 --apply` | Apply the baseline |
| `nt verify --change-id LAB-001` | Check the baseline without changing it |
| `nt report` | Create reports from real device data |
| `nt report --simulated` | Create reports from example data |
| `nt report --language el` | Create the HTML report with Greek labels |

Put general options **before** the command:

```bash
nt -d core-r1 -d dist-r2 collect                       # selected devices
nt -i inventory/lab-with-offline-node.yml diagnose     # another inventory
nt -w 3 -v check                                       # 3 workers, detailed log
```

Inventory and output paths must be inside the project folder.

## Report names and language

Devices can have an optional `display_name` and `description` in the inventory.
These appear only in reports. Commands still use the internal name, such as
`core-r1`.

English is the default report language. `--language el` translates the HTML
labels, but not device data or error messages. The JSON field names and data
source label stay in English. Descriptions appear as written in the inventory,
so the lab descriptions are in Greek in every report.

## Example: make a controlled change

```bash
nt backup
nt configure --change-id LAB-002            # review the preview
nt configure --change-id LAB-002 --apply
nt compare --live                           # exit code 3 means it changed
nt verify --change-id LAB-002
nt backup
```

Running the same `--apply` command again should report `changed=0`.

To run the full demo, use `scripts/run_demo.sh LAB-003`. **It applies the
baseline to all three nodes.**

## Exit codes

| Code | Meaning |
|---|---|
| 0 | Success |
| 1 | At least one device or playbook failed |
| 2 | Invalid input, a safety stop or another error |
| 3 | `compare` found a change |

`report --simulated` returns 0 even though its sample data includes a failed
device.

## Troubleshooting

| Message | What to do |
|---|---|
| The lab network is not available | Run `lab/lab.sh up` |
| The lab SSH files are missing | For a new lab, run `lab/lab.sh build`, then `lab/lab.sh up`. If nodes already exist, a new key will not work with them |
| Timed out or refused | Run `lab/lab.sh status` and `lab/lab.sh logs` |
| Host key is not trusted | Run `lab/lab.sh up` to save the current host keys |
| Host key does not match | Stop and find out why. Run `lab/lab.sh up` only if you recreated the node yourself |
| SSH authentication failed | The nodes may have a different lab key. Rebuilding the image does not update existing nodes, and the script never replaces them. Check `lab/lab.sh logs` before deciding what to do |
| Only part of the lab exists | Nothing was changed. Use `docker ps -a` and `docker network ls` to find what is missing |
| Subnet overlaps | Do not start the lab. Its subnet is already in use |

More details are in `logs/nettoolkit.log`. Add `-v` before the command for a
more detailed log.
