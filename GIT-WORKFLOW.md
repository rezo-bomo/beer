# Beer local version control

The repository at `/home/rezo_bomo/beer` tracks original Beer source, launchers, configuration, owned shader fixtures, research helper source and dependency-delta snapshots. Firmware, restored guest disks, toolchains, generated SDK stubs, binaries, caches, logs, private extracted shaders and SSH keys are excluded. Historical reference-evaluation scripts are preserved as source; the active Beer translator does not depend on metal2vulkan.

The baseline tag `beer-baseline-2026-10-30` identifies the state after the 23 host compiler checks and 24 guest GPU probe frames (18 compiled AIR). The boot logo/lockscreen are still unverified. This tag records source/configuration, not an image of the installed VM.

## Save a checkpoint

```sh
cd /home/rezo_bomo/beer
git status --short
git diff
git add -A
git diff --cached --stat
git commit -m "Describe the completed change"
```

Review the staged files before committing. New runtime/private directories stay ignored by default. Local commits use the repository-only identity `Beer local checkpoints <beer@localhost>` until you choose your own identity. No global identity was changed and no network remote was configured.

## Review and undo

```sh
git log --oneline --decorate
git diff beer-baseline-2026-10-30 -- src/beer-metal
git show beer-baseline-2026-10-30:src/beer-metal/air/lower.py
```

Undo a later commit while preserving history:

```sh
git revert COMMIT_HASH
```

Restore one file to the baseline (this replaces that file's current working copy):

```sh
git restore --source beer-baseline-2026-10-30 -- path/to/file
```

Rebuild after a source rollback. Changes to installed guest binaries/trust caches need the existing guarded installer and runtime-verification workflow; a Git revert does not modify a VM disk. Keep the clean restore and existing disk backups separate. Nested dependency repositories retain their own histories. `version-control/vendor-lock.json` pins their current revisions and points to snapshots of local source patches/untracked tests; those snapshots are not applied automatically. The existing cropped linux-restore-reference deletion state is recorded without resetting it.

## Portable history backup

A baseline Git bundle is saved on WinStorage under `Codex/metal-qemu-research/version-control-backups/`. Restore the source history into a new empty directory with:

```sh
git clone /absolute/path/to/beer-source-baseline-2026-10-30.bundle /path/to/new-source-copy
```

The clone contains source history and its tag. It does not contain the ignored installation/runtime data. Refresh the portable backup with a new filename after later checkpoints:

```sh
git bundle create /path/to/new-backup.bundle --all
git bundle verify /path/to/new-backup.bundle
```
