# Changelog

## Unreleased

- Show the Apple TV sync summary on Home with counts for games, playlists, files and saves. Keep the last completed check for the configured device across service restarts and label it when RetroArch is offline.
- Align Home sections, group game status and actions on each card, load complete artwork before showing it and load more games on scroll in grid and list views.
- Switch interface language in the header. Keep the game description language independent.
- Keep cartridge size and position stable across the six game tabs. Put the full description and sources in Overview, editing in Game settings and cover changes in Artwork. Correct the NES entry for RoboCop 3.
- Explain recovery after tvOS clears RetroArch’s cache in the English and Russian guides. Refresh screenshots with a simulated Apple TV.

## 2.0.0-rc.1

First 2.0 release candidate for isolated testing. Version 1.9.0 remains the stable release. Back up both data directories before testing an upgrade.

- Check the current game files before exchanging new save data. Stop automatic recovery of ambiguous save paths when the device is reset after a folder change.
- Show a placeholder when a theme preview is missing from an offline catalog.
- Index artwork by playlist revision and reuse the validated inventory to reduce repeated disk scans on large libraries.
- Add English and Russian to the web interface, notifications, activity and recovery tools. Choose the interface and game description languages independently in each browser.
- Keep localized game descriptions, genres and source credits together. Reuse existing information when a translation is missing. Language changes leave playlists, manual edits and Apple TV settings intact.
- Redesign the web UI with a home page, grid and list views, favorites, bulk selection, six game tabs and a management section for sync, files, profiles, themes, archives, logs and settings.
- Show 3D game media on a shared background for each platform on the home page. Remove per-game background uploads. Keep custom covers, title screens, screenshots and metadata editing. Bundle Lucide and Feather icons and local Golos Text and Manrope fonts.
- Sync supported saves and RetroArch states for selected games in both directions. Import device progress, restore missing slots, compare conflicts and recover earlier versions. See the [save guide](docs/saves.ru.md).
- Store versions by SHA-256 without automatic expiry. Import matching slots from an earlier capture and include the save index, objects and game favorites in portable backups.
- Configure automatic passes, interval, initial upload selection, independent save directions and provider preferences. Manual synchronization stays available when automatic checks are off.
- Add isolated tests for device resets, interruptions, conflicts, archive recovery and settings, plus new interface assets in the container smoke test.

## 1.9.1-rc.1

- Publish an exact-version Linux AMD64 container and offline archives for each GitHub release after automated checks. The prerelease leaves the stable channel unchanged.

- Preserve later games during web restore. Preview playlist merges, recover manual metadata and theme favorites, and roll back interrupted local replacements.
- Check nested disc sets and ECWolf data dependencies. Separate synchronization, file presence, playlist status and core compatibility.
- Add read-only SHA-256 verification for one selected game or the full sync plan, with visible evidence and conflict tracking.
- Compare playlist changes, confirm the reviewed versions, and keep the previous device file before replacing a playlist.
- Preserve the 1.9.0 data directories and profile format.

## 1.9.0 — 2026-12-26

- Read verified XMB card layouts, printed strips and perspective layers without any theme-specific models in the service. Existing base and wallpaper ZIPs stay valid.
- Support an offline theme store, optional prebuilt thumbnails and cache-only mode via `THEME_CATALOG_ONLINE=false`. A theme failure no longer changes the result of syncing the game library.
- Keep installed and queued archives pinned by digest. Use the [2.3.0 catalog](docs/profiles.md#choosing-a-source) for the full design.

## 1.8.2 — 2026-12-25

- Turn the After Credits DOS floppy and PlayStation jewel case by 25° with the fitted artwork. Scale each rim to the thickness of the original media.
- On upgrade from 1.8.1, the next sync refreshes the three views of selected DOS and PlayStation games. Existing cartridge previews and source images stay intact.

## 1.8.1 — 2026-12-25

- Show NES, SNES and Mega Drive cartridges in After Credits at a gentle 25° turn. The label and casing share one perspective, with the near right edge larger than the left.
- Refresh the three views of affected games on the next sync. Keep PlayStation, DOS, other themes and source artwork unchanged.

## 1.8.0 — 2026-12-25

- Install playlist wallpapers with After Credits. XMB switches scenes as you move between systems. For an existing installation, refresh the catalog and choose **Проверить файлы** once.
- Verify and cache both archives before a transfer or an offline queue request. Keep the shared playlist background for themes or supported systems without a dedicated image.

## 1.7.2 — 2026-12-20

- Reduce cover badges to 24 px high on desktop and mobile. The NES badge is now 56 × 24 px. All 107 logos scale proportionally and stay anchored to the cover.
- Keep the platform filters, original artwork and transparent XMB logos unchanged.

## 1.7.1 — 2026-12-20

- Show platform wordmarks in accessible filters and white badges over game covers. Keep the original artwork intact.
- Bundle 107 offline playlist marks. Match future systems by database name, with text fallback for unknown names.
- Support all five 2.1.0 theme packs, retain legacy ZIP support and localize the English catalog in the Russian UI.

## 1.6.4 — 2026-12-20

- Fit the label to the local cover on the standard NES shell, center art on SNES and Mega Drive, and use an MS-DOS strip beside portrait floppy labels.
- Regenerate the three XMB views on the next sync without changing the user’s selection or replacing their source images. Existing PlayStation previews need no migration.

## 1.6.3 — 2026-12-20

- Show locally available titles and gameplay frames under the cartridge. Use the native XMB preview cycle for two larger views.
- Keep playlist changes on generated Apple TV copies, with original NAS playlists retained. Rebuild previews when a screenshot or title changes.
- Stage pending images in a private temporary directory on the state volume to handle libraries larger than the container tmpfs.
- Update the fallback catalog to [Themes 2.0.1](https://github.com/vakalistratov86/retroarch-themes/releases/tag/v2.0.1), which fixes Cyrillic О and П in Night Air.

## 1.6.1 — 2026-12-20

- Install five independent [XMB packs](https://github.com/vakalistratov86/retroarch-themes/releases/tag/v2.0.0) with Cyrillic fonts, console icons and system-specific cartridge artwork. Move the original appearance action outside the gallery.
- Verify and cache versioned ZIPs from the public GitHub catalog. Check the existing Custom icons before switching and preserve personal changes.
- Render labels locally for selected games and refresh them when selection or artwork changes. Keep the original box art and the protected appearance snapshot.

## 1.5.0 — 2026-12-20

- Browse XMB themes six at a time with search, style filters, shared favorites, larger previews and a marker for the active theme.
- Read the public GitHub catalog at startup, every 15 minutes or on demand. Keep the last valid index and verify downloaded PNGs against their SHA-256 digests.
- Apply a selected wallpaper and text color with the Night Air assets. Check for catalog changes before accepting an installation and retain the confirmed choice for offline transfers.

## 1.4.0 — 2026-12-20

- Choose Night Air or restore the original appearance under Конфигурации. Store a rollback profile before writing the menu configuration.
- Verify the pinned artwork package, render private TV thumbnails on the NAS and check transferred files before enabling XMB. Custom files with conflicting content are preserved.
- Queue or cancel a one-time installation when the Apple TV is offline. The request stops if the device target or menu settings have changed.

## 1.3.0 — 2026-12-20

- Add a RetroArch configuration screen with named snapshots, file lists, setting comparisons and verified transfers. Save the previous configuration before sending and reject stale comparisons.
- Include five per-core presets and a combined profile for first-generation Apple TV 4K at 60 Hz. Applying a preset requires confirmation.
- Back up all profiles, rollback snapshots, controller configuration and game selection. Restore profiles on the NAS independently of game progress on Apple TV.
- Handle an empty library before the first sync and test interrupted transfers, offline backups and archive recovery.

## 1.2.0 — 2026-12-19

- Show separate progress bars for selected games and planned files on Apple TV. Resolve nested disc dependencies for game readiness and playlist publication.
- Display the active game, cover, filename, stage percentage, measured throughput and time estimates. Keep the four queue categories visible during transfer, verification, interruptions and completion.
- Add a lightweight read-only `/api/progress` endpoint. Report upload and SHA-256 read-back separately, suppress stale rates and keep failed files pending.
- Add integration tests for streamed WebDAV requests, failed verification, interrupted uploads and progress polling during an active transfer. Update Docker and TrueNAS examples.

## 1.1.2 — 2026-11-21

- Resolve missing facts independently of Wikipedia descriptions using exact Wikidata titles/aliases and platform evidence. Ambiguous matches remain unselected.
- Accept genre-based introductory wording and try the next Wikipedia language after a provider failure.
- Add sourced, platform-scoped corrections for known aliases, port credits and the Ultimate Challenge mission pack.
- Mark incomplete metadata explicitly and retry automatically: weekly for unavailable facts; exponential backoff from one hour to one day for errors.
- Preserve retry schedules across restarts, retain manual choices and show missing fields/next retry time in the UI.

## 1.1.1 — 2026-11-21

- Fill missing year, genre, developer and publisher from the Wikidata entity linked to the matched Wikipedia article.
- Respect platform qualifiers and preserve existing Libretro values and cached facts during provider outages.
- Automatically enrich previously processed library entries once; display source links for additional facts.
- Add regression coverage for metadata migration, matching, merging and retries.

## 1.1.0 — 2026-11-21

First public release.

- ROM/BIOS uploads, library cards and Apple TV file status.
- Missing-file recovery with staged uploads and SHA-256 verification.
- Per-game sync selection, filtered device playlists and shared-disc dependencies.
- Cached Libretro metadata/artwork lookup, conservative matching and manual candidates.
- Attributed Wikipedia descriptions when a clear match is available.
- Verified TAR backup, import, restore preview, protected restoration and archive deletion.
- Separate opt-in for restoring device saves/settings.
- Docker/TrueNAS examples, CI, security policy and contribution documentation.
