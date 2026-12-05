# Beer version history

Historical release records for Beer, kept verbatim as they were published at the
time. These are documentation snapshots, not build inputs — the authoritative
version markers remain `VERSION` and `beer.json` at the repository root.

| Version | Date | Record |
|---|---|---|
| 0.1.0-dev.1 | 2026-10-28 | [`0.1.0-dev.1.md`](0.1.0-dev.1.md), [`0.1.0-dev.1.json`](0.1.0-dev.1.json) |

## About 0.1.0-dev.1

The first named Beer development snapshot. It established the canonical package
manifest, the `beer.py` checkout entry point (`setup`, `--version`, `doctor`,
`triangle`), Linux install layout, and status reporting that separated staged
from installed firmware. The Metal translator was not implemented at that point;
`beer triangle` exited with an explicit unavailable message.

Later snapshots (0.1.0-dev.2, 0.1.0-dev.3) are described in the root
[`CHANGELOG.md`](../../CHANGELOG.md).
