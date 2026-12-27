# Saves in Retro Library 2.0

[Русский](saves.ru.md) · [Retro Library](../README.md) · [Backups](backup-recovery.md)

**Release candidate 2.0.0-rc.1.** Use a separate library and simulated device for testing.

Open **Saves** on a game page. The upper table, **RetroArch save states**, shows emulator snapshots. The lower table, **In-game saves**, shows data written by the game. Each row shows the NAS and Apple TV copies, size and result of the last comparison. The date tells you when the service received that version. It cannot tell you which copy has more progress.

## Regular sync

1. In **Library**, open the **…** menu next to a game and click **Select for Apple TV**. With automatic checks on, the service starts comparing files when the RetroArch file server is reachable. In manual mode use **Sync now**.
2. The service checks or transfers game files, fills missing compatible save slots from the NAS and updates the playlist. Wait for the check to finish before launching the game.
3. After playing, save, close the content and leave RetroArch open at the menu. If the current NAS version still matches the last shared copy, new progress from Apple TV becomes the current version. The previous version moves into history.
4. Before closing RetroArch, check that the slot shows **Match**. The file server can only access data after RetroArch writes it to disk. If automatic checks are disabled, start a manual check.

Deselecting a game removes it from the generated playlist and stops syncing its slots. Files already on Apple TV stay there. Reselecting the game allows missing slots to be restored. A file deleted on Apple TV may return during the next check.

If a save has moved between folders and both paths disappear after a reset, check the game and its core before choosing a version. The service keeps the history and pauses automatic transfer for ambiguous paths. A fresh game file check before a transfer can take time for large disc images.

## Choose a version

If the first comparison finds different copies or both sides have changed, automatic sync pauses for that slot. Other slots continue syncing.

1. Close the game. Keep RetroArch open and leave the content closed until replacement finishes.
2. In **Saves → Compare**, check the filename, size and short checksum. Click **Select NAS** or **Select Apple TV**, then **Confirm replacement**. To postpone the decision, click **Decide later**.
3. The service checks the game, selection and slot contents again. If anything changed, run another check and compare the copies again. To recover earlier progress, use **Version history → Restore**.

For a game selected for Apple TV, restoring from history updates both copies. For a deselected game, only the NAS copy changes. If a file disappears from Apple TV after a conflict, use **Send current NAS copy** in the history. Automatic transfer stays blocked for the disputed slot until you make a choice.

The service uploads a temporary file, verifies its SHA-256, checks the existing version before replacement and checks the result afterward. It uses WebDAV overwrite protection to fill an empty slot. For a confirmed replacement there is a small gap between the last check and the move. Keep the game closed throughout that operation.

## Settings and limits

In **Manage → Settings**, receiving progress from Apple TV, sending saves to Apple TV and running automatic checks can each be disabled separately. The interval is 15 to 3,600 seconds. Changes take effect on the next pass. **Deep check** only compares SHA-256 hashes. The separate full device capture in **Backups** remains available in manual mode.

| Data | Support |
| --- | --- |
| In-game saves in `saves/` | `.srm`, `.srmN`, `.sav`, `.rtc`, `.mcr`, `.dsv`, `.save.zip` |
| Save states in `states/` | `.state`, `.stateN`, `.state.auto` |
| `N` | A slot number with one or more digits |
| Size per synchronized file | 1 byte to 256 MiB |
| Matching | Original game filename without extension, platform, game path and hashes of the game and its dependencies |
| Additional checks for states | Known playlist core and the configured `RETROARCH_BUILD` value |

Renaming a game card preserves the original file binding. Automatic matching stops for ambiguous names, changed game files, a mismatched core folder or a known incompatibility. Hashing a large disc can take time. Custom save directories, arbitrary mod files and slot screenshots fall outside automatic matching. A separate full capture keeps the exposed contents of `saves` and `states`.

The file server cannot report the exact version of the active core. A state may become incompatible after a core update even if filenames match. With `RETROARCH_BUILD=unknown` the service cannot detect a change of build. It cannot install cores or convert saves between emulators.

## Upgrading and backing up

At first startup, the service reads the last successful 1.9.x device capture. Recognized files appear on game pages even when the device is offline. The original capture stays intact.

The index is in `/state/save-v2/index.json` and versions are stored under `/state/save-v2/objects/`. Identical contents share a single copy. History has no automatic expiry. Reserve space for states and make regular [backups](backup-recovery.md) on another drive. Preserve both `/library` and `/state`.

When importing a TAR, the current NAS versions stay in place and different versions go into history. For slots restored to the NAS only, automatic sending stays paused until you explicitly select the game. If already selected, deselect and reselect it. Restoring a complete device snapshot to Apple TV also restores configuration files. For one slot, use the version history on the game page.
