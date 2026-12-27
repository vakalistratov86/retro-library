# RetroArch profiles for Apple TV

[Русский](profiles.ru.md) · [Retro Library](../README.md) · [Save sync](saves.md) · [Backups](backup-recovery.md)

**Version 2.0 is in development.** Test with copies of both data directories and a simulated device. The device actions below describe what happens when connected to RetroArch.

## XMB themes

Open **Manage → RetroArch themes** or **Configurations → Theme catalog**. Search by name, filter by style or click the star to save a favorite on the NAS. Select a card and use **Preview** to inspect the design. XMB controls the actual menu layout on the TV. Choose **Select theme → Apply theme** to confirm.

Theme installation is optional. Selecting a theme changes RetroArch on Apple TV. Retro Library uses its own bundled templates for the web interface. Uploads, game selection, backups and recovery work without a theme checkout, theme process or connection to the public catalog. If an artwork update fails, its error goes to the event log while game sync keeps its own result.

### Choosing a source

- **Online** is the default. The NAS checks the [catalog](https://github.com/vakalistratov86/retroarch-themes/blob/main/catalog.json) on startup, every 15 minutes and on **Refresh catalog**. New compatible themes require no app rebuild. The last valid list and cached assets remain available during outages.
- **Local mirror** works from the data-only [theme-store.zip](https://github.com/vakalistratov86/retroarch-themes/releases/download/v2.3.0/theme-store.zip). Unpack it in a staging directory and place the complete `theme-store/` folder under the state directory, e.g. `/state/theme-store/catalog.json` in Docker. Back up any previous store first. Refresh the catalog. While that marker exists, missing files never fall back to GitHub. The standalone generator kits are for manual use on a computer.
- **Cache only** is available with `THEME_CATALOG_ONLINE=false` and no local mirror. This setting also prevents theme requests if a mirror is temporarily unmounted. Local mirrors and cached packages still work. External game metadata uses a separate setting, `METADATA_ENABLED`.

### Package and card compatibility

Schema 2 keeps its original theme rows. The optional `wallpapers` and `cards` maps bind the SHA-256 of a base ZIP to the digest of each companion ZIP. The base and wallpaper archives use the versioned release filenames. Card data comes from `catalog/cards/<sha256>.zip`. A confirmed selection and an offline queue entry pin the digests. The NAS checks the declared files and SHA-256 before transfer, caching each archive under `theme-packs/<sha256>.zip` in state. Only the local, reviewed `card_engine.py` processes the PNG layers and JSON settings. No scripts from themes run on the NAS.

Retro Library has supported the 2.3.0 public catalog and its offline equivalent since 1.9.0. A fresh install with a legacy catalog lacking `cards` has only flat templates. On migration the service associates the installed ZIP with matching card data by its exact digest. It keeps existing decorated thumbnails in place if the data is unavailable. Subsequent changes to a pinned design require confirming **Verify files**. The first sync can recalculate old entries, and files already matching on the device are skipped.

For an existing theme, refresh the catalog and choose **Verify files**. Restart RetroArch after the transfer. When a wallpaper archive is present, [XMB](https://docs.libretro.com/guides/xmb/#dynamic-backgrounds) uses the matching full playlist name with `.png` replacing `.lpl`. Other supported playlists use the shared background. After Credits includes a bonus background for an existing Game Boy playlist.

For each selected title the reader uses the cover, title screen, gameplay image or finally the title. Colours, placements, shadows and projected surfaces come from the theme. The front and label share a projection and the gameplay and title screens stay upright. No personal artwork is uploaded to GitHub.

To supply **finished cards**, place a generator's `thumbnails/` tree under `/state/theme-ready/<cards-sha256>/`. Use the card digest for that pack from the catalog, or the base digest for a legacy flat pack. Supply all three static PNGs for each included game. The files take priority and are transferred byte for byte. Games with no supplied set use the local reader. A partial set blocks the artwork update to prevent mixing two designs.

With both local sources available, an overview shows the cartridge, title screen and gameplay frame. In [XMB](https://github.com/libretro/RetroArch/blob/v1.22.2/menu/drivers/xmb.c#L5769-L5866) press Start to open the full-screen preview, then Search (RetroPad X) to cycle the overview, gameplay and title views manually. Without either frame the cartridge remains available. Each view is a static PNG. On the TV copy only, the standard playlist slot pair (4, 2) becomes (0, 1) so the primary slot follows XMB and the secondary slot stays off. Other custom pairs remain untouched. Reapply the active theme after an upgrade to populate all three views, then wait for sync and restart RetroArch.

The switch targets the default tvOS asset directory and uses the XMB Custom icon slot. Retro Library checks for conflicting files before replacing the shared icons. The first upgrade recognizes the original Night Air icons by their hashes. Private thumbnails for selected games use the playlists' right-hand box art slot. Automatic thumbnail downloads are disabled while the private directory is selected. Use **Verify files** to upgrade an older installation or repair a cleared tvOS cache. If a configuration snapshot changes the theme, reapply the matching pack to refresh the shared icon slot.

RetroArch can rewrite the configuration from memory on exit. Save existing changes before switching. If the previous configuration reappears, temporarily turn off "Save Configuration on Quit" in RetroArch before applying the theme. When upgrading the original Night Air installation the service reuses its known asset paths. The old directory name can therefore contain the new font, backgrounds and cartridge art. A reverted configuration may still affect text colors or the default wallpaper.

If offline, **When connected → Add to queue** queues one attempt using the last saved appearance. Cancel before the transfer starts with **Cancel installation**. Close any running game and keep RetroArch open in the main menu. Check **Activity**, then restart RetroArch. If the device or appearance changed, refresh and apply again manually.

**Restore original** restores only the affected keys from the protected rollback snapshot. It leaves artwork on disk for reuse.

## Save, compare and send

Open **Manage → Configurations** with RetroArch running in the foreground. Close the game and save any in-memory changes in RetroArch first. The web server can only read settings that RetroArch has written to disk.

- **Save from Apple TV** creates a named NAS snapshot. Save one before experimenting. Edit the name or description with the pencil button. Deleting a profile on the NAS leaves the device unchanged.
- Choose a profile and use **Refresh** for a fresh comparison. **Differences from Apple TV** shows changed settings, with unrecognized keys summarized by count to avoid displaying sensitive values. **Profile contents** lists files. The device label reflects a file comparison and cannot tell which settings are loaded in memory.
- **Send to Apple TV** previews the affected paths. Confirm only after closing the game. The server rechecks the source profile and target files, saves the previous configuration, uploads via WebDAV and verifies the result. Restart RetroArch, load the game again and check the active core.
- **Restore previous settings** opens a new comparison and confirmation. A network failure can leave some files changed. Reconnect, refresh and select the snapshot named **Before replacement** to recover. Changes are verified per file, with no atomic multi-file transaction.

Snapshots include supported settings in `config/`, `remaps/`, `autoconfig/` and exposed root `retroarch*` configuration files. Limits are 4,000 files, 8 MiB each and 32 MiB total. Sending a snapshot removes extra core/game overrides ending in `.cfg`, `.opt` or `.rmp` under `config/` and `remaps/` when marked **remove**. It preserves the main configuration file and additional controller drivers. Changing profiles leaves ROMs, BIOS and saves untouched.

## First-generation Apple TV 4K

These starting points target the [A10X Fusion model](https://support.apple.com/en-us/111929) with a 59.94/60 Hz display. They are tuning choices, with no guaranteed frame rate or latency. The combined profile applies the five rows below in one operation. Presets are installed on the NAS on first startup and require explicit confirmation to send.

| System and core | Preset choices | Audio buffer request |
| --- | --- | --- |
| [NES · Nestopia](https://docs.libretro.com/library/nestopia/) | Mono audio, sinc resampling, rate control delta 0.01, stock clock, automatic region, NTSC filter off | 128 ms |
| [SNES · Snes9x](https://docs.libretro.com/library/snes9x/) | Automatic region, Gaussian interpolation, stock clock, NTSC filter off | 80 ms |
| [Mega Drive · Genesis Plus GX](https://docs.libretro.com/library/genesis_plus_gx/) | Automatic region, MAME YM2612 synthesis, NTSC filter off | 80 ms |
| [PlayStation · PCSX ReARMed](https://docs.libretro.com/library/pcsx_rearmed/) | Native resolution, dithering and reverb on, threaded SPU and frameskip off | 96 ms |
| [DOS · DOSBox Pure](https://docs.libretro.com/library/dosbox_pure/) | Normal CPU core, automatic cycles, 48 kHz audio, 60 Hz output. A separate Future Wars override tries 1,320 cycles for older timing-sensitive software | 96 ms |

The presets request [VSync and synchronized audio](https://docs.libretro.com/guides/optimal-vsync/) at 48 kHz. They disable shaders, frame delay, rewind, run-ahead and preemptive frames to reduce processing overhead. Larger audio buffers can reduce underruns at the cost of higher latency. The DOS output rate does not change the original animation rate. Cycle requirements vary by game. Test a representative scene, compare with the saved snapshot and revert if responsiveness gets worse.

Presets target [core overrides](https://docs.libretro.com/guides/overrides/) and core options. They also update matching keys in existing game-specific overrides for those cores. The DOS preset includes a dedicated `Future Wars.opt` even if that game is absent. Unrelated options, controller mappings and global driver choices are preserved. Other core versions can ignore settings or use different directory names. An unchanged configuration after restart can indicate that the app rewrote its files on exit.

## Privacy and recovery

Keep the UI on a trusted LAN. Treat the state directory and [backup archives](backup-recovery.md) as private. They can contain credentials. Snapshots are encoded for portability without encryption. All profiles, including rollback copies, are backed up independently of device availability. A fresh capture additionally requires RetroArch to be reachable.
