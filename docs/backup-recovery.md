# Backup and recovery

## Archive contents

- `library/`: managed downloads, BIOS, complete NAS playlists and thumbnails.
- `state/` holds metadata, game selection and capture bookkeeping when present. Every backup includes the entire saved profile collection in `state/profiles/`, including rollback snapshots, even when the device is unavailable.
- `apple-tv/` contains the latest successful capture of saves, states, `config/`, `remaps/`, `autoconfig/` and supported root RetroArch configuration files. Fresh capture is enabled by default. Check the timestamp, file count and warnings before relying on an archive.
- `service/`: available application source/configuration files.
- `manifest.json`: creation information and a size/SHA-256 entry for every file.

RetroArch binaries, tvOS data and paths not exposed by RetroArch's web server are not backed up. A successful archive does not imply that Apple TV was online: its record explicitly shows the capture timestamp or that no capture exists.

The archive is read back and every file is hashed before it becomes downloadable. Backups contain private games and save data; do not commit or attach them to public issues. Archives are not automatically deleted. Choose a filesystem supporting files larger than 4 GB for large collections.

## Restoring

Click **Восстановить** beside an archive, or import a TAR with **Загрузить TAR с внешнего диска**. A preflight verifies integrity and displays added/replaced/unchanged counts. Restoration verifies the archive again, stages its data and preserves replaced files under `state/restore-history/`.

The web restore merges managed playlists by game path and keeps entries added after the backup, including games added between preview and confirmation. Archived entries take priority for matching paths. Selection and game metadata (including manual matches) are merged by path. Theme favorites are combined when available. The installed theme and device-specific sync cache are local. On a clean NAS choose the theme again from a trusted catalog. Versions replaced on the NAS are copied to `state/restore-history/`. A failed local file replacement triggers rollback of earlier replacements in that stage.

Files added after the backup are kept. Service code from an archive is never executed or installed. Device ROMs/BIOS that differ are not silently overwritten by the normal sync. Explicit save restoration first captures current device data; if that fails, restoration aborts before changes. A partial transfer is reported as an error, with its recovery-history path retained.

The restore preview counts profiles and device settings separately. Restoring to the NAS merges the archived game selection and restores profiles by ID. A complete device configuration with a readable main config also becomes a reusable profile when there is no identical snapshot. To apply settings without changing game progress, leave device restoration unchecked and send the desired profile afterwards from **Конфигурации**. The optional device restore transfers saves and settings together. Restart RetroArch afterwards. Earlier archives can only recover files they contain.

Profiles and TAR files can contain credentials. Restrict access to the state directory, web interface and backup media. The archive is unencrypted. Only restore trusted archives.

For offline recovery, use a trusted checkout including `restore_backup.py`, `service.py`, `profiles.py`, `recovery.py` and their dependencies. Run the following command.

```sh
python restore_backup.py archive.tar NEW-DIRECTORY
```

The destination must not exist. All checksums are verified before extraction, and unsafe paths/non-regular archive entries are rejected.

## Deleting an archive

**Удалить** opens a confirmation dialog naming the archive. Only registered backup files can be deleted; arbitrary server paths are rejected. Deletion is blocked while a backup, import, integrity check or restoration is active. It does not remove the live library or device saves and cannot be undone through the UI.

## Direct NAS drive destinations

Browser download is available immediately and can be saved to an external drive attached to the browser computer. For a drive mounted on the NAS, an administrator must add its specific backup directory as a writable bind mount and set, for example:

```yaml
environment:
  BACKUP_DESTINATIONS: '{"usb":{"label":"External USB","path":"/backup-usb"}}'
volumes:
  - /mnt/EXTERNAL/retro-backups:/backup-usb:rw
```

Merge these entries into the existing service configuration. The application does not mount, format or change permissions on physical disks. Only configured, available directories appear in the destination selector.
