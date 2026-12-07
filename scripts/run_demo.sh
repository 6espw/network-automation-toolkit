#!/bin/bash
# Run the real demonstration on the Docker lab and print each exit code.
# This applies the baseline to the three lab nodes.
set -uo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")/.."

change_id="${1:-LAB-001}"

run() {
    echo
    echo "\$ python -m nettoolkit $*"
    .venv/bin/python -m nettoolkit "$@" 2>&1
    echo "[exit code: $?]"
}

echo "REAL INTEGRATION DEMO - $(date -u +%Y-%m-%dT%H:%M:%SZ)"
run validate
run check
run collect
run diagnose
run backup
run -d core-r1 configure --change-id "$change_id"
run configure --change-id "$change_id" --apply
run compare --live
run backup
run compare
run verify --change-id "$change_id"
run configure --change-id "$change_id" --apply
run -i inventory/lab-with-offline-node.yml check
run report
