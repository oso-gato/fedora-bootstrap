FROM quay.io/fedora/fedora-toolbox:44@sha256:303f988db9b313c75e51c5440e812f93dc7e9ebe08bfd76d5641080e52bc248b
LABEL io.codex-box.managed=true
# Resolve the source and install into a fresh image, never a running box.
RUN --mount=type=bind,source=install-codex.sh,target=/tmp/install-codex.sh \
    /usr/bin/bash /tmp/install-codex.sh
COPY --chmod=0755 build-tree /usr/local/bin/build-tree
COPY --chmod=0755 sessions.py /usr/local/bin/codex-box-sessions
