#!/bin/sh
# Create per-node files on first start, then run sshd in the foreground.
set -eu

host_key=/home/netops/sshd/ssh_host_ed25519_key
if [ ! -f "$host_key" ]; then
    ssh-keygen -q -t ed25519 -N '' -C "$(hostname)" -f "$host_key"
fi

if [ ! -f /etc/netnode/node.conf ]; then
    cat > /etc/netnode/node.conf <<EOF
hostname=$(hostname)
role=unassigned
location=unassigned
change_id=none
EOF
fi

if [ ! -f /etc/netnode/banner ]; then
    echo "Lab node $(hostname) - initial configuration" > /etc/netnode/banner
fi

exec /usr/sbin/sshd -D -e -f /etc/netnode-sshd_config
