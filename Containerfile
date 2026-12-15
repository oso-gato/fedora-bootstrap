FROM registry.fedoraproject.org/fedora-toolbox:44@sha256:18b638c6e380134d8e8cd1c756776221582e374af16caf4e3d3dde199989e242
LABEL io.codex-box.managed=true
# Resolve the source and install into a fresh image, never a running box.
RUN --mount=type=bind,source=install-codex.sh,target=/tmp/install-codex.sh \
    /usr/bin/bash /tmp/install-codex.sh
COPY --chmod=0755 build-tree /usr/local/bin/build-tree
COPY --chmod=0755 sessions.py /usr/local/bin/codex-box-sessions
