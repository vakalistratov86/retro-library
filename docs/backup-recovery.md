# Backup and recovery

[Русский](backup-recovery.ru.md) · [Retro Library](../README.md) · [TrueNAS](truenas.md) · [Save sync](saves.md)

This guide covers release candidate 2.0.0-rc.1. Test recovery with disposable copies of both data directories and a simulated device. Keep your original 1.9.x installation and data separate.

Local service preferences in `/state/preferences.json` stay on the host and are excluded from the portable TAR. Backups made by version 1.9.0 omit theme favorites. Keep snapshots of both directories for an exact rollback.

## Which operation to use

| Goal | Action |
| --- | --- |
| Review progress or restore one slot | Open the game’s **Saves** tab. See the [save guide](saves.md). |
| Keep a portable copy of the collection and its progress history | Open **Manage → Backups** and choose **Create backup**. |
| Merge an archive into a test library | Import the TAR, review the preview and leave the device restore box clear. |
| Inspect an archive offline | Use `restore_backup.py` with a new directory as described below. |

Scheduled save synchronization and a complete device snapshot are independent. Turning off automatic passes or either direction of save sync leaves the explicit **Fetch current saves and settings from Apple TV** backup option available. Clear it to build the archive from NAS data without requesting a new device capture.

## Archive contents

- `library/` includes managed downloads, BIOS, complete NAS playlists and thumbnails. Backups retain legacy `Named_Banners` files. The web UI ignores them, and the service skips them during Apple TV sync.
- `state/` holds metadata, game selection, game and theme favorites and capture bookkeeping when present. Every backup includes the entire saved profile collection in `state/profiles/`, including rollback snapshots, even when the device is unavailable.
- `state/save-v2/index.json` links ROM paths and slots to current and historical versions. The matching `state/save-v2/objects/` files are stored by SHA-256, with identical data included once. The service keeps versions without automatic expiry. Monitor free space on the NAS and the backup destination.
- `apple-tv/` contains the latest successful capture of saves, states, `config/`, `remaps/`, `autoconfig/` and supported root RetroArch configuration files. Fresh capture is enabled by default. Check the timestamp, file count and warnings before relying on an archive.
- `service/` contains available application source and configuration files, translations and fonts.
- `manifest.json` records when the archive was created, the size of each file and its SHA-256 hash.

RetroArch binaries, tvOS data and paths not exposed by RetroArch's web server are not backed up. The NAS can create an archive while Apple TV is offline. Check its record for the capture timestamp or an indication that no capture exists.

The archive is read back and every file is hashed before it becomes downloadable. Backups contain private games and save data. Do not commit or attach them to public issues. Archives are not automatically deleted. Choose a filesystem supporting files larger than 4 GB for large collections.

## Restoring

Click **Restore** beside an archive, or import a TAR with **Upload TAR**. The preview verifies integrity and shows how many files would be added, replaced or left unchanged. Restoration verifies the archive again, stages its data and preserves replaced files under `state/restore-history/`.

The web restore merges managed playlists by game path and keeps entries added after the backup, including games added between preview and confirmation. Archived entries take priority for matching paths. Selection and game metadata (including manual matches) are merged by path. Game and theme favorites are combined when available. The installed theme and device-specific sync cache are local. On a clean NAS choose the theme again from a trusted catalog. Versions replaced on the NAS are copied to `state/restore-history/`. A failed local file replacement triggers rollback of earlier replacements in that stage.

### Per-game versions and full snapshots

During NAS restore the service verifies the save index and referenced files. It keeps existing local progress and adds distinct archived versions to the slot’s history. An incompatible binding for the same slot stops the merge. The service ignores archived acknowledgements from the device. Slots newly imported from the archive are held for review. Select the game again when ready to transfer eligible missing saves. Check **Saves** for conflicts before continuing. On a clean install, recheck preferences, the configured RetroArch build and both sync directions before enabling scheduled passes.

A 1.9.x backup can supply supported slots through its `apple-tv/` capture. It cannot supply any earlier save history that was absent from that capture. The archive's device restore option writes the captured files and settings together. Use the per-game version picker when you need only one slot.

Files added after the backup are kept. Service code from an archive is never executed or installed. Device ROMs/BIOS that differ are not silently overwritten by the normal sync. Explicit save restoration first captures current device data. If that fails, restoration aborts before changes. A partial transfer is reported as an error, with its recovery-history path retained.

The restore preview counts profiles and device settings separately. Restoring to the NAS merges the archived game selection and restores profiles by ID. A complete device configuration with a readable main config also becomes a reusable profile when there is no identical snapshot. To apply settings without changing game progress, leave device restoration unchecked and send the desired profile afterwards from [**Configurations**](profiles.md). The optional device restore transfers saves and settings together. Restart RetroArch afterwards. Earlier archives can only recover files they contain.

Profiles and TAR files can contain credentials. Restrict access to the state directory, web interface and backup media. The archive is unencrypted. Only restore trusted archives.

## Offline inspection

Use a trusted checkout with the dependencies in `requirements.txt` installed. Run the following command from its root directory.

```sh
python restore_backup.py archive.tar NEW-DIRECTORY
```

The destination must not exist. This helper extracts files into the new directory. It does not merge them into a running service or contact Apple TV. All checksums are verified before extraction, and unsafe paths/non-regular archive entries are rejected.

## Deleting an archive

**Delete** opens a confirmation dialog naming the archive. Only registered backup files can be deleted. Arbitrary server paths are rejected. Deletion is blocked while a backup, import, integrity check or restoration is active. It does not remove the live library or device saves and cannot be undone through the UI.

## Direct NAS drive destinations

Browser download is available immediately and can be saved to an external drive attached to the browser computer. For a drive mounted on the NAS, an administrator must add its specific backup directory as a writable bind mount and configure it in the service. This example uses a USB drive.

```yaml
environment:
  BACKUP_DESTINATIONS: '{"usb":{"label":"External USB","path":"/backup-usb"}}'
volumes:
  - /mnt/EXTERNAL/retro-backups:/backup-usb:rw
```

Merge these entries into the existing service configuration. The application does not mount, format or change permissions on physical disks. Only configured, available directories appear in the destination selector.
