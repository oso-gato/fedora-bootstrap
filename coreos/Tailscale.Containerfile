# Fedora 45, pinned by multi-architecture digest.
FROM registry.fedoraproject.org/fedora@sha256:0005c3654f184a2d37d45c1e9d9ab9e036b810af02b02d689aef0949bcf73b4a
LABEL io.codex-box.vpn="1"
RUN --mount=type=bind,source=install-vpn.sh,target=/tmp/install-vpn.sh \
    /usr/bin/bash /tmp/install-vpn.sh && \
    install -d -m0700 -o root -g root /var/lib/tailscale
ENTRYPOINT ["/usr/bin/tailscaled", "--tun=tailscale0", "--state=/var/lib/tailscale/tailscaled.state", "--socket=/run/tailscale/tailscaled.sock"]
