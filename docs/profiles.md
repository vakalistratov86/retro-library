# RetroArch profiles for Apple TV

## XMB themes

Open **Конфигурации → Каталог тем**. Search by name, filter by style or click the star to save a favorite on the NAS. Select a card and use **Предпросмотр** to inspect the design. XMB controls the actual menu layout on the TV. Choose **Выбрать тему → Применить тему** to confirm.

The NAS checks [catalog.json](https://github.com/vakalistratov86/retroarch-themes/blob/main/catalog.json) over HTTPS on startup, every 15 minutes and on **Обновить каталог**. The last valid list and verified PNGs stay available during GitHub outages. New entries following the [catalog format](https://github.com/vakalistratov86/retroarch-themes) require no app rebuild. Refreshing the list leaves the selected theme unchanged.

The six [XMB packs](https://github.com/vakalistratov86/retroarch-themes) each contain a font, 232 icons (including 107 playlist badges), menu and playlist backgrounds and five media templates. The NAS verifies each ZIP against the catalog SHA-256, checks its contents and caches it under `theme-packs/<sha256>.zip` in the state directory. Uncached releases and previews require GitHub access. The NAS never uploads game content to GitHub.

**After Credits** includes a companion ZIP with six backgrounds. Since 1.8.0, Retro Library fetches and checks both files before a transfer or a queued install. Refresh the catalog and choose **Проверить файлы** once for existing installations. Restart RetroArch after the transfer. [XMB](https://docs.libretro.com/guides/xmb/#dynamic-backgrounds) loads the matching PNG when you switch playlists. The names follow the full playlist filenames without `.lpl`. Game Boy is an extra scene for an existing playlist. Supported systems without a scene use the shared playlist background. The main menu keeps its own image.

For each selected game, the NAS uses box art, then title art, then a screenshot or a text label. NES, SNES and Mega Drive use different cartridges. PlayStation has a jewel case in After Credits and a disc-inspired cartridge in other themes. DOS uses a floppy disk. A sync updates cartridges when their selection or local artwork changes.

The standard NES shell adapts its label width to portrait covers. SNES and Mega Drive artwork is centered. Portrait DOS covers with enough room for a printed spine get an MS-DOS strip in the theme's accent color. The renderer preserves aspect ratios when fitting the label and reads images locally. No game covers are distributed with the application or theme packs.

In After Credits, Retro Library turns each case and its fitted artwork together by 25°. The near right edge appears larger than the far left. Version 1.8.2 extends this view to the DOS floppy and PlayStation jewel case. Their side panels scale to the physical thickness of each case. The title and gameplay frames remain straight in all three views.

After an upgrade from 1.8.1, the next sync refreshes only the selected DOS and PlayStation games in After Credits. Choose **Проверить файлы** to run the check immediately.

With both local sources available, an overview shows the cartridge, title screen and gameplay frame. In [XMB](https://github.com/libretro/RetroArch/blob/v1.22.2/menu/drivers/xmb.c#L5769-L5866) press Start to open the full-screen preview, then Search (RetroPad X) to cycle the overview, gameplay and title views manually. Without either frame the cartridge remains available. Each view is a static PNG. On the TV copy only, the standard playlist slot pair (4, 2) becomes (0, 1) so the primary slot follows XMB and the secondary slot stays off. Other custom pairs remain untouched. Reapply the active theme after an upgrade to populate all three views, then wait for sync and restart RetroArch.

The switch targets the default tvOS asset directory and uses the XMB Custom icon slot. Retro Library checks for conflicting files before replacing the shared icons. The first upgrade recognizes the original Night Air icons by their hashes. Private thumbnails for selected games use the playlists' right-hand box art slot. Automatic thumbnail downloads are disabled while the private directory is selected. Use **Проверить файлы** to upgrade an older installation or repair a cleared tvOS cache. If a configuration snapshot changes the theme, reapply the matching pack to refresh the shared icon slot.

RetroArch can rewrite the configuration from memory on exit. Save existing changes before switching. If the previous configuration reappears, temporarily turn off "Save Configuration on Quit" in RetroArch before applying the theme. When upgrading the original Night Air installation the service reuses its known asset paths. The old directory name can therefore contain the new font, backgrounds and cartridge art. A reverted configuration may still affect text colors or the default wallpaper.

If offline, **При подключении** queues one attempt using the last saved appearance. Cancel before the transfer starts with **Отменить установку**. Close any running game and keep RetroArch open in the main menu. Check **Журнал**, then restart RetroArch. If the device or appearance changed, refresh and apply again manually.

**Вернуть исходную** next to the gallery button restores only the affected keys from the protected rollback snapshot. It leaves artwork on disk for reuse.

Open **Конфигурации** with RetroArch running in the foreground. Close the game and save any in-memory changes in RetroArch first. The web server can only read settings that RetroArch has written to disk.

## Save, compare and send

- **Сохранить с Apple TV** creates a named NAS snapshot. Save one before experimenting. Edit the name or description with the pencil button. Deleting a profile on the NAS leaves the device unchanged.
- Choose a profile and use **Обновить** for a fresh comparison. **Отличия от Apple TV** shows changed settings, with unrecognized keys summarized by count to avoid displaying sensitive values. **Состав профиля** lists files. The device label reflects a file comparison and cannot tell which settings are loaded in memory.
- **Отправить на Apple TV** previews the affected paths. Confirm only after closing the game. The server rechecks the source profile and target files, saves the previous configuration, uploads via WebDAV and verifies the result. Restart RetroArch, load the game again and check the active core.
- **Вернуть предыдущие настройки** opens a new comparison and confirmation. A network failure can leave some files changed. Reconnect, refresh and select the snapshot named **До замены** to recover. Changes are verified per file, with no atomic multi-file transaction.

Snapshots include supported settings in `config/`, `remaps/`, `autoconfig/` and exposed root `retroarch*` configuration files. Limits are 4,000 files, 8 MiB each and 32 MiB total. Sending a snapshot removes extra core/game overrides ending in `.cfg`, `.opt` or `.rmp` under `config/` and `remaps/` when marked **убрать**. It preserves the main configuration file and additional controller drivers. Changing profiles leaves ROMs, BIOS and saves untouched.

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
