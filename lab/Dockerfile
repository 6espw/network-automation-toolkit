# A small Linux "network node": OpenSSH, iproute2, ping and Python (for Ansible).
FROM alpine:3.22@sha256:49340b346798875b5592e5d420241f2f9cfba5f47e62ebb1446a1b34734e898f

RUN apk add --no-cache bash openssh-server openssh-sftp-server iproute2 iputils-ping python3 \
    && adduser -D -s /bin/bash netops \
    # "*" means "no valid password" but, unlike "!", does not lock key logins.
    && echo 'netops:*' | chpasswd -e \
    && mkdir -p /etc/netnode /home/netops/.ssh /home/netops/sshd

COPY sshd_config /etc/netnode-sshd_config
COPY entrypoint.sh /usr/local/bin/entrypoint.sh
COPY authorized_keys /home/netops/.ssh/authorized_keys

RUN chmod 755 /usr/local/bin/entrypoint.sh \
    && chown -R netops:netops /etc/netnode /home/netops \
    && chmod 700 /home/netops/.ssh /home/netops/sshd \
    && chmod 600 /home/netops/.ssh/authorized_keys

# sshd runs as this ordinary user, so the container needs no capabilities.
USER netops
EXPOSE 2222
ENTRYPOINT ["/usr/local/bin/entrypoint.sh"]
