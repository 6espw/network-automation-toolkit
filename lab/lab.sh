#!/bin/bash
# Manage only the nat-lab resources. This script never deletes or replaces
# lab containers or networks.
set -euo pipefail

project_dir="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd -P)"
runtime_dir="$project_dir/.runtime"
private_key="$runtime_dir/ssh/lab_key"
known_hosts="$runtime_dir/ssh/known_hosts"

# Keep Docker client files in the project instead of ~/.docker.
export DOCKER_CONFIG="$runtime_dir/docker"
mkdir -p "$DOCKER_CONFIG" "$runtime_dir/ssh"
chmod 700 "$runtime_dir" "$runtime_dir/ssh"

compose() {
    docker compose -p nat-lab -f "$project_dir/lab/compose.yml" "$@"
}

containers=(nat-lab-core-r1 nat-lab-dist-r2 nat-lab-access-r3)

start_lab() {
    local names container_count=0 network_count=0 name
    names="$(docker ps -a --format '{{.Names}}')"
    for name in "${containers[@]}"; do
        if grep -qxF "$name" <<< "$names"; then
            container_count=$((container_count + 1))
        fi
    done
    names="$(docker network ls --format '{{.Name}}')"
    if grep -qxF nat-lab-net <<< "$names"; then
        network_count=1
    fi

    if [ "$container_count" -eq 3 ] && [ "$network_count" -eq 1 ]; then
        # Compose could replace changed containers, so start these directly.
        docker start "${containers[@]}"
    elif [ "$container_count" -eq 0 ] && [ "$network_count" -eq 0 ]; then
        python3 -I "$project_dir/lab/check_subnet.py"
        compose up -d --no-build --no-recreate
    else
        echo "ERROR: Only part of the lab exists. Nothing was changed; check it manually." >&2
        return 1
    fi
}

create_keys() {
    if [ ! -f "$private_key" ]; then
        ssh-keygen -q -t ed25519 -N '' -C nat-lab -f "$private_key"
        echo "Created a lab-only SSH key."
    fi
    cp "$private_key.pub" "$project_dir/lab/authorized_keys"
}

save_host_keys() {
    # Host keys come through Docker, not the network, so SSH can verify them.
    local entry name address public_key
    : > "$known_hosts.new"
    for entry in core-r1=172.30.99.2 dist-r2=172.30.99.3 access-r3=172.30.99.4; do
        name="${entry%%=*}"
        address="${entry##*=}"
        public_key="$(docker exec "nat-lab-$name" cat /home/netops/sshd/ssh_host_ed25519_key.pub)"
        echo "[$address]:2222 $(echo "$public_key" | cut -d' ' -f1,2)" >> "$known_hosts.new"
    done
    mv "$known_hosts.new" "$known_hosts"
    echo "Saved the host keys of 3 lab nodes."
}

case "${1:-}" in
    build)
        create_keys
        compose build core-r1
        ;;
    up)
        start_lab
        sleep 2
        save_host_keys
        ;;
    status) compose ps -a ;;
    logs)   compose logs --tail 30 ;;
    stop)
        # -1 waits for a normal shutdown, so Docker never force-kills a node.
        docker stop --timeout -1 "${containers[@]}"
        ;;
    *)
        echo "Usage: lab/lab.sh {build|up|status|logs|stop}" >&2
        exit 2
        ;;
esac
