# Retro Library 2.0.0

[![CI](https://github.com/vakalistratov86/retro-library/actions/workflows/ci.yml/badge.svg)](https://github.com/vakalistratov86/retro-library/actions/workflows/ci.yml)
[![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg)](LICENSE)

A self-hosted library manager for **RetroArch on Apple TV**, designed for TrueNAS SCALE and Docker. Keep your collection on a NAS, choose what belongs in the Apple TV playlist, restore missing files, and make portable backups through a Russian-language web UI.

**Local development build.** Version 2.0.0 is unpublished. The [quick start](#quick-start) below builds this checkout and uses disposable storage. Keep it separate from production data and your Apple TV. The [TrueNAS guide](docs/truenas.md) and its image tag refer to the 1.9.x series.

**[Русская инструкция](docs/README.ru.md)** · [Save sync guide in Russian](docs/saves.ru.md) · [Backup and recovery](docs/backup-recovery.md) · [Security](SECURITY.md)

Earlier versions include [stable 1.9.0](https://github.com/vakalistratov86/retro-library/releases/tag/v1.9.0) and [candidate 1.9.1-rc.1](https://github.com/vakalistratov86/retro-library/releases/tag/v1.9.1-rc.1). See [changes](CHANGELOG.md) and [release verification](docs/releases.md).

## What's new in 2.0

- Start on **Главная** or browse **Библиотека** as a grid or a list. Search, filter, mark favorites and select games in bulk. Open a game to edit its details, view artwork, inspect files or review its history.
- Open **Управление** for transfer progress, BIOS and file checks, profiles, themes, archives, the operation log and preferences.
- On a game page, **Сохранения** lists in-game saves and RetroArch states by slot. See [how progress moves between devices](#save-synchronization).

## RetroArch themes

Selecting a theme changes RetroArch on Apple TV only. On the home page, every game appears as a 3D cartridge, floppy disk or disc case against a shared background for its platform. These templates come from `web-art/`. The catalog and the device status panel show the actual Apple TV theme.

[Standalone themes 2.3.0](https://github.com/vakalistratov86/retroarch-themes/releases/tag/v2.3.0) · [Offline catalog ZIP](https://github.com/vakalistratov86/retroarch-themes/releases/download/v2.3.0/theme-store.zip)

**Six XMB themes.** Open **Управление → Темы RetroArch** to preview a theme, filter by style and save favorites. [After Credits](https://github.com/vakalistratov86/retroarch-themes/tree/main/after-credits) installs a different background for each playlist. XMB changes the scene as you switch systems. After upgrading, refresh the catalog, select the theme and choose **Проверить файлы** to update an existing installation. Fully close and reopen RetroArch after verification.

Each pack includes a Cyrillic font, 232 icons and five media templates. The NAS can transfer finished PNGs or compose cards locally using data from the selected pack. Use **Start** for fullscreen, then **Search** (RetroPad X) to cycle the views.

The library runs independently of the theme repository. You can use the [public catalog](https://github.com/vakalistratov86/retroarch-themes), load a complete `theme-store` in the state directory or disable online theme requests with `THEME_CATALOG_ONLINE=false`. The 2.3.0 catalog supplies the card layouts and projections. Existing resource packs retain their original release numbers. See [setup, offline use and rollback](docs/profiles.md#xmb-themes).

The app bundles 107 offline platform marks matched by RetroArch database name. Uploads and cartridge templates cover the five systems below.

## Features

- Save multiple RetroArch configurations, compare settings, send a profile and return to the previous configuration. [Six Apple TV 4K presets](docs/profiles.md) cover the five supported systems individually and together.
- Upload ROMs, BIOS and custom PNG covers from a browser. Supported systems: NES, SNES, Mega Drive / Genesis, PlayStation and DOS.
- Compare a conflicting playlist with the selected NAS entries. Review added, removed and changed games before replacing it. The original playlist is kept in the state directory.
- Verify one selected game or the full sync plan with a read-only SHA-256 pass. The game card lists dependencies, the playlist core and known compatibility issues.
- Select individual games, or select/deselect the currently filtered list. Device playlists are generated separately; the NAS keeps the complete collection.
- Recover missing files when RetroArch is reachable. Uploads are staged, downloaded for SHA-256 verification and then moved to their final destination.
- Track selected games and device files separately. The recovery panel shows the current game, cover, file, stage, transfer rate and estimated time remaining, with the full queue breakdown always visible.
- Automatically look up game information and box art after upload, with screenshots and title screens when available. Libretro CRC32 matching takes priority over exact normalized titles; fuzzy matches require a manual choice.
- View year, genre, developer, publisher, source links and an attributed Wikipedia description when a sufficiently clear match exists. Canonical names are applied to cards and playlists together with matching artwork; language/variant markers remain distinguishable. Existing custom covers are preserved.
- Create SHA-256-verified TAR backups, download them to an external drive, import them, preview restoration, restore data and delete individual archives.
- Restore an archived device snapshot of saves and settings to Apple TV with separate confirmation. The service captures current versions first.

**No ROMs, BIOS, saves, game covers or personal library data are distributed in this repository.** Supply your own files and respect their licenses.

## Requirements and limits

- Docker with Compose, or a TrueNAS SCALE release supporting custom Docker Compose applications. The 2.0 build targets an isolated development environment.
- RetroArch running in the foreground on Apple TV, exposing its HTTP uploader on port 80 and WebDAV on port 8080. Core availability varies by build.
- Network access from the container to Apple TV. Metadata lookup additionally uses GitHub/Libretro, Wikipedia and Wikidata over HTTPS. No metadata API key is required.
- A trusted LAN. The UI has no login; it uses same-origin POST checks and CSRF tokens. The example binds to localhost. Do not expose it directly to the Internet.

**Deselecting a game does not delete files already stored on Apple TV.** It removes that entry from the generated device playlist and stops future recovery of its exclusive ROM/artwork files. Shared disc tracks remain eligible while a selected game needs them. BIOS remain shared system files. Manual edits to device playlists are protected as conflicts rather than silently overwritten.

## Quick start

From the local 2.0.0 checkout, build the image and run the isolated smoke test. Docker needs the base image and Python dependencies for the build. The test starts the container with networking disabled and temporary library and state directories, checks the health endpoint and UI assets, then removes the container.

```sh
docker build -t retro-library:2.0.0-dev .
bash scripts/check_image.sh retro-library:2.0.0-dev
```

For a temporary browser preview on a development computer, run the following command and open [the local UI](http://127.0.0.1:30808). The device address points back into the container. The theme and metadata providers are disabled. Files disappear when the container stops.

```sh
docker run --rm --read-only -p 127.0.0.1:30808:8080 \
  --tmpfs /tmp:mode=1777,size=64m \
  --tmpfs /library:uid=1000,gid=1000,mode=0700 \
  --tmpfs /state:uid=1000,gid=1000,mode=0700 \
  -e APPLE_TV_HOST=127.0.0.1 -e METADATA_ENABLED=false -e THEME_CATALOG_ONLINE=false \
  retro-library:2.0.0-dev
```

Use **Библиотека → Добавить игру** to upload test data. The device will appear offline. For a persistent test, use separate copies of the directories and a disposable RetroArch test endpoint. Compose reads `.env` and mounts `LIBRARY_PATH` at `/library` and `STATE_PATH` at `/state`. Set `PUID` and `PGID` to match their owner.

For PlayStation, select BIN and CUE together: the uploader sends tracks first and checks CUE references. CHD, ISO, PBP and M3U are also supported. RAR/7z must be extracted before uploading. DOS uses `.dosz` or `.zip`. Known `scph5500/5501/5502.bin` images are checked against their expected MD5 values.

## Save synchronization

With automatic checks enabled, Retro Library periodically checks selected games on the configured device. A game’s **На Apple TV** switch controls playlist membership and recovery. Closing a game back to the RetroArch menu lets the core finish writing its files. The service needs the RetroArch file server to remain available.

- **Apple TV → NAS** imports supported saves and states with a clear match to a selected game. When progress advances on the device, the NAS keeps previous versions.
- **NAS → Apple TV** restores missing, compatible slots for selected games alongside the game files. A conflict requires an explicit choice under **Сохранения → Сравнить**. Save states also depend on the core and the configured RetroArch build.
- In **Управление → Настройки**, control each direction separately with `pull_saves` and `push_saves`. Turn off **Автоматическая проверка** (`auto=false`) to stop scheduled passes. **Синхронизировать** still starts a manual pass. This setting leaves manual actions and provider preferences independent.

The first startup can import matching slots from the latest pre-2.0 capture. Versions in `/state/save-v2/` have no automatic expiry. Plan for storage growth and keep verified backups. See the [save guide](docs/saves.ru.md) for matching rules, conflicts and recovery, and [backup and recovery](docs/backup-recovery.md) for restoring a complete archive.

## Reading the recovery panel

**Комплекты игр на ТВ** counts selected games whose ROM and required disc files are present. A multi-disc M3U entry counts as one game, including its CUE sheets and tracks. Missing artwork does not reduce this count. A complete file set does not guarantee an installed core or a current playlist. For existing ECWolf entries the service includes the relevant data files and shared `system/ecwolf.pk3`. Incomplete local sets hold back playlist publication. The browser uploader still accepts DOS archives only.

For a fresh comparison open **BIOS и файлы → Глубокая проверка** or use **Проверить файлы игры по SHA-256** in a selected game's card. These checks read device files without publishing any changes. A single-game check includes its system playlist, linked artwork, dependencies and eligible local save slots. A full pass covers the sync plan, including system files. Big disc images can take time. Regular scans hash playlists and check small game files and BIOS up to 8 MiB with a one-hour cache. Large files and artwork can initially show a size-only match. Local file changes trigger rechecking. A previous digest and its time document the last verification.

To resolve a conflicting managed playlist, open **BIOS и файлы → Сравнить версии**. Review the changes, then either leave the device untouched or confirm **Заменить на Apple TV**. The previous file is copied to `state/playlist-history/`. A changed playlist or incomplete game set requires a new comparison.

**Файлы на Apple TV** covers the device sync plan. It includes game files, images, BIOS, save slots and playlists. Shared files count once. The queue includes the file in progress and pending playlist updates. Conflicts are reported separately and remain protected.

The browser polls `GET /api/progress` once per second while visible. **Передача** measures upload bytes. **Проверка файла** starts a separate percentage for reading the staged file back from Apple TV. A new file counts as present only after verification and the final move. The queue estimate includes both directions and observed per-file overhead. Speed and time are estimates and disappear when progress stalls. Reopen RetroArch after a disconnect. The next scan checks the device again and retries incomplete files from the beginning.

## Configuration

| Variable | Default | Purpose |
| --- | --- | --- |
| `APPLE_TV_HOST` | Required by Compose | Apple TV IP/hostname; HTTP ports 80 and 8080 |
| `RETROARCH_BUILD` | `unknown` | Set `app-store-1.22.2` for that tvOS release to flag unsupported ECWolf entries. The service does not probe installed cores. |
| `BIND_ADDRESS` | `127.0.0.1` | Host address for the web UI |
| `WEB_PORT` | `30808` | Published UI port |
| `PUID`, `PGID` | `1000` | Container user/group; match data-directory permissions |
| `LIBRARY_PATH` | `./data/library` | Persistent ROM/BIOS/playlist/artwork storage |
| `STATE_PATH` | `./data/state` | Private profiles, metadata, selection, backups and recovery history |
| `SYNC_INTERVAL` | `60` | Initial interval in seconds. The UI accepts 15–3600 seconds. |
| `METADATA_ENABLED` | `true` | Background lookup for newly uploaded/unprocessed games |
| `THEME_CATALOG_ONLINE` | `true` | Allow GitHub requests for themes when no local catalog is present |

UI preferences persist in `/state/preferences.json`. The container can disable online metadata and theme requests even when their UI switches were previously enabled. The Python process also accepts `LIBRARY_ROOT`, `STATE_ROOT`, `PORT` and `BACKUP_DESTINATIONS`. See [direct backup destinations](docs/backup-recovery.md#direct-nas-drive-destinations).

## Metadata and privacy

Metadata lookup downloads cached Libretro catalogs, computes ROM checksums **locally**, and uses exact matches or explicit manual selection. ROM/BIOS contents are never uploaded to providers. Wikipedia receives a game-title search; GitHub receives catalog/image requests. Cache data stays in the private state directory and is not part of this repository.

Missing year, genre, developer and publisher are filled from Wikidata. Platform-qualified claims take priority, claims for other platforms are excluded, and existing Libretro values are preserved unless a reviewed correction applies. The year is the earliest available release year among eligible claims. Source links are retained. Unavailable facts remain empty. Existing library entries are enriched automatically after upgrading, without re-uploading ROMs.

When an article is unavailable, an exact Wikidata title/alias search can resolve the game independently, requiring a unique match with evidence for its platform. Wikidata therefore also receives game-title searches. A small reviewed correction file, `metadata_corrections.json`, handles documented port differences and aliases; each entry names its platform, exact titles, source and reason. These corrections override generic facts where explicitly specified. They do not match sequels or other platforms.

Incomplete cards are marked as such, list missing fields and show the next automatic attempt. Missing facts are retried after seven days (matching cache expiry); transient failures use exponential backoff from one hour to one day. The worker checks due retries every minute, persists schedules across restarts and preserves manual matches. Provider data can still be incomplete: the service reports gaps rather than inventing values.

Uncertain matches remain **Уточните игру** rather than receiving a guessed cover. Open a card to select a candidate or retry. Translations, hacks, homebrew and unusually named files may need manual matching. Provider outages/rate limits do not block ROM upload or normal recovery. Existing information and covers are retained.

Artwork follows RetroArch's `thumbnails/<playlist>/Named_Boxarts|Named_Snaps|Named_Titles/<label>.png` layout. The service decodes source images with Pillow and writes PNG. Canonical playlist labels and artwork filenames are updated together. ROM filenames and save paths stay unchanged; existing custom artwork is preserved.

Use **Оформление → Загрузить обложку PNG** to replace a game’s cover. Title screens and screenshots remain available. The UI ignores legacy files in `Named_Banners`. Backups retain them, and sync excludes them from Apple TV.

The UI bundles [Lucide and Feather icons](LICENSE-lucide.txt) under ISC and MIT, plus [Golos Text](fonts/golos-text-OFL.txt) and [Manrope](fonts/manrope-OFL.txt) under the SIL Open Font License 1.1. See [NOTICE](NOTICE) for third-party rights and attribution. Wikipedia text retains a source link and CC BY-SA 4.0 attribution in the UI; it may be shortened. The project's MIT license applies to project code, not downloaded content.

## Development and checks

Python 3.12+ and Node.js are used for the checks. Node is not required at runtime.

```sh
python -m venv .venv
# Activate the environment for your shell, then:
python -m pip install -r requirements.txt
python -m unittest -v
node --check app.js
node --check library.js
node --check verification.js
node --check profiles.js
node --check gallery.js
node --check icons.js
node --check game2.js
node --check manage2.js
```

Tests use a simulated file server for two-way saves, interrupted reads, recovery after a device reset, conflicting versions and archive import. Other checks cover recovery, overwrite protection, filtered playlists, shared disc dependencies, backup integrity/restoration/deletion, archive import, CSRF/path checks, metadata matching and image conversion. Network providers are mocked in tests; no ROM collection or Apple TV is needed.

The application uses Python's standard-library HTTP server and a background worker, plus Pillow for image validation. It is intentionally a small LAN utility, not a hardened Internet-facing service. See [CONTRIBUTING.md](CONTRIBUTING.md) for contribution rules and [CHANGELOG.md](CHANGELOG.md) for releases.

## Evaluating an upgrade

Take a verified backup and snapshots of both data directories before copying a 1.9.x library into a test environment. Keep the original data, image and Compose or TrueNAS configuration together. Restore both directories together when rolling back. Older versions do not manage 2.0 save history. The web restore imports library data only and never executes archived service code.

This project is independent of Apple, TrueNAS, Libretro and Wikipedia.
