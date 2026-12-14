# Building in codex-box

Use the same command inside the host and dev Distroboxes. Each has its own home
and scratch budget. Keep one dedicated Git checkout for the project, with no
secrets, sockets or unrelated mounts. Keep changes, checkpoints, evidence and
accepted releases in durable storage. Cleanup never removes that checkout.

For a Python project, point `repo` at the existing checkout and run

```sh
repo="$HOME/work/desktop-42"
build-tree run desktop-42 "$repo" -- env PYTHONPYCACHEPREFIX=/build/pycache python3 -m compileall -q /src
build-tree --lane tests run desktop-42 "$repo" -- python3 -B -m unittest discover -s /src/tests
```

The current directory and home are `/build`. The command sees all checkout
files, including local edits, under read-only `/src`, with the top-level
`.git` hidden. Bubblewrap supplies a read-only toolchain, a fresh environment,
private temporary storage and no network, host home or container socket.
The runner creates a separate network namespace with loopback down before
entering Bubblewrap. This avoids a network configuration call that Codex
blocks inside its command sandbox. The build never shares the host network.
A libseccomp filter prevents builds from creating further user namespaces
without any write to a kernel setting.
If namespace setup fails, the command fails closed. Keep machine management
and Podman operations outside this build sandbox.

Choose out-of-tree builds. For tools requiring writable sources, stage only
the necessary inputs under `/build`. Apply the [package rules](PACKAGE-SOURCES.md)
when preparing dependencies. Use the same job and lane to retain outputs and
private caches, even after a failed command. Different lanes can run in
parallel. Serialize dependent steps and give each job one source checkout.
Start a new job if the toolchain, locked inputs or build purpose changes.

Export verified results from `~/.codex-box/builds/JOB/LANE` (default lane
`main`) before retirement. Stop writers, then run one of `build-tree finish JOB`,
`build-tree cancel JOB`, `build-tree supersede JOB` or `build-tree promote JOB`
in each participating box. All four remove only disposable data. Promotion
assumes the accepted artifact was published separately. Busy jobs refuse
retirement.

Every invocation checks for expired jobs. Run `build-tree gc` for cleanup
alone. Inactive jobs expire after 24 hours or seven days total age. Active
tasks hold kernel locks until exit. The runner stops tasks at the age limit. Under pressure cleanup may reclaim idle
jobs early, oldest first.

Each role defaults to 10 GiB for all lanes and caches combined. Set
`BUILD_TREE_LIMIT_MIB` consistently for workers and cleanup to tune it. The
runner reserves 10% free disk and inodes, caps individual files at the starting
budget and checks aggregate use every two seconds and at task exit. When a
check sees the limit, the runner stops that command, releases its lane and
immediately collects idle trees until space is available. A busy tree stays
protected while another lane is running. The next check can retire it when
the last lane exits. Writes between checks can briefly exceed 10 GiB.
Setup sets no filesystem quota. An absolute limit on every write would
require quota-controlled storage. Image layers and durable checkouts have
separate storage needs.
