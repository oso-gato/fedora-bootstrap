# Fedora 45, pinned by multi-architecture digest.
FROM registry.fedoraproject.org/fedora@sha256:0005c3654f184a2d37d45c1e9d9ab9e036b810af02b02d689aef0949bcf73b4a
LABEL io.codex-box.tools="1"
RUN dnf -y --repo=fedora --repo=updates --setopt='*.gpgcheck=True' \
        --setopt='*.skip_if_unavailable=False' --setopt=install_weak_deps=False \
        install distrobox host-spawn python3 tmux tar ncurses-term && \
    dnf clean all && mkdir -p /usr/local/bin && \
    for name in podman codex-box tailscale getenforce; do \
        ln -s /usr/bin/host-spawn "/usr/local/bin/$name" || exit 1; \
    done
ENV PATH=/usr/local/bin:/usr/bin
