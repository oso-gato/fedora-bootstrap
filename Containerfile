# Fedora Toolbox 44, pinned by multi-architecture digest.
FROM registry.fedoraproject.org/fedora-toolbox@sha256:d86c2780f71697df03c8e0ebeca1b2e119fbe2e3748042ec1af1fb94bf0a234b
LABEL io.codex-box.managed=true
# The nested rootless builder cannot bind-mount a file from Dev's read-only
# system tree. Copy into the build instead and remove it before committing.
COPY --chmod=0444 install-codex.sh /tmp/install-codex.sh
RUN /usr/bin/bash /tmp/install-codex.sh && rm -f /tmp/install-codex.sh
COPY --chmod=0755 build-tree /usr/local/bin/build-tree
COPY --chmod=0755 sessions.py /usr/local/bin/codex-box-sessions
